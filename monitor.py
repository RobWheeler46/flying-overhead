import argparse
import asyncio
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import aiohttp
from geometry import bounding_box


POSTCODE_ENDPOINT = "https://api.postcodes.io/postcodes/{postcode}"
OPEN_SKY_STATES_ENDPOINT = "https://opensky-network.org/api/states/all"
OPEN_SKY_METADATA_ENDPOINT = "https://opensky-network.org/api/metadata/aircraft/icao24/{icao24}"
OPEN_SKY_FLIGHTS_ENDPOINT = "https://opensky-network.org/api/flights/aircraft"


@dataclass
class AircraftState:
    icao24: str
    callsign: str
    origin_country: str
    latitude: float
    longitude: float
    barometric_altitude: Optional[float]
    velocity_mps: Optional[float]
    true_track_deg: Optional[float]


@dataclass
class AircraftDetails:
    manufacturer: Optional[str]
    model: Optional[str]
    registration: Optional[str]
    origin_airport: Optional[str]
    destination_airport: Optional[str]

    def pretty_type(self) -> str:
        parts = [p for p in [self.manufacturer, self.model] if p]
        if parts:
            return " ".join(parts)
        return "Unknown type"


async def fetch_json(session: aiohttp.ClientSession, url: str, params: Optional[Dict[str, Any]] = None) -> Any:
    async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=30)) as response:
        response.raise_for_status()
        return await response.json()


def parse_state(entry: Sequence[Any]) -> Optional[AircraftState]:
    if len(entry) < 17 or entry[5] is None or entry[6] is None:
        return None
    icao24 = str(entry[0])
    callsign = str(entry[1]).strip() if entry[1] else ""
    origin_country = str(entry[2]) if entry[2] else ""
    latitude = float(entry[6])
    longitude = float(entry[5])
    return AircraftState(
        icao24=icao24,
        callsign=callsign,
        origin_country=origin_country,
        latitude=latitude,
        longitude=longitude,
        barometric_altitude=float(entry[7]) if entry[7] is not None else None,
        velocity_mps=float(entry[9]) if entry[9] is not None else None,
        true_track_deg=float(entry[10]) if entry[10] is not None else None,
    )


async def geocode_postcode(session: aiohttp.ClientSession, postcode: str) -> Tuple[float, float]:
    data = await fetch_json(session, POSTCODE_ENDPOINT.format(postcode=postcode.replace(" ", "")))
    if data.get("status") != 200 or not data.get("result"):
        raise ValueError(f"Failed to geocode postcode {postcode}")
    result = data["result"]
    return float(result["latitude"]), float(result["longitude"])


async def fetch_states(
    session: aiohttp.ClientSession,
    bbox: Tuple[float, float, float, float],
    auth: Optional[aiohttp.BasicAuth],
) -> List[AircraftState]:
    lamin, lamax, lomin, lomax = bbox
    data = await fetch_json(
        session,
        OPEN_SKY_STATES_ENDPOINT,
        params={"lamin": lamin, "lamax": lamax, "lomin": lomin, "lomax": lomax},
    )
    states: Iterable[Sequence[Any]] = data.get("states") or []
    parsed = [s for entry in states if (s := parse_state(entry))]
    return parsed


async def fetch_aircraft_metadata(session: aiohttp.ClientSession, icao24: str) -> AircraftDetails:
    url = OPEN_SKY_METADATA_ENDPOINT.format(icao24=icao24)
    metadata = await fetch_json(session, url)
    return AircraftDetails(
        manufacturer=metadata.get("manufacturername"),
        model=metadata.get("model"),
        registration=metadata.get("registration"),
        origin_airport=None,
        destination_airport=None,
    )


async def fetch_recent_route(
    session: aiohttp.ClientSession,
    icao24: str,
    auth: Optional[aiohttp.BasicAuth],
    window_seconds: int = 6 * 3600,
) -> Tuple[Optional[str], Optional[str]]:
    end = int(time.time())
    begin = end - window_seconds
    params = {"icao24": icao24, "begin": begin, "end": end}
    flights = await fetch_json(session, OPEN_SKY_FLIGHTS_ENDPOINT, params=params)
    if not flights:
        return None, None
    latest = flights[-1]
    return latest.get("estDepartureAirport"), latest.get("estArrivalAirport")


async def enrich_aircraft(
    session: aiohttp.ClientSession,
    state: AircraftState,
    auth: Optional[aiohttp.BasicAuth],
) -> AircraftDetails:
    metadata_task = asyncio.create_task(fetch_aircraft_metadata(session, state.icao24))
    route_task = asyncio.create_task(fetch_recent_route(session, state.icao24, auth))
    metadata = await metadata_task
    origin, destination = await route_task
    return AircraftDetails(
        manufacturer=metadata.manufacturer,
        model=metadata.model,
        registration=metadata.registration,
        origin_airport=origin,
        destination_airport=destination,
    )


def format_aircraft_output(state: AircraftState, details: AircraftDetails) -> str:
    return (
        f"{state.callsign or '[no callsign]'} ({state.icao24})\n"
        f"  Type: {details.pretty_type()}" + (f" ({details.registration})" if details.registration else "") + "\n"
        f"  From: {details.origin_airport or 'unknown'} -> To: {details.destination_airport or 'unknown'}\n"
        f"  Origin country: {state.origin_country}\n"
        f"  Position: {state.latitude:.4f}, {state.longitude:.4f}; Altitude: "
        f"{state.barometric_altitude or 'unknown'} m; Heading: {state.true_track_deg or 'unknown'}°; "
        f"Speed: {state.velocity_mps or 'unknown'} m/s"
    )


async def monitor_airspace(
    postcode: str,
    radius_km: float,
    poll_interval: float,
    auth: Optional[aiohttp.BasicAuth],
) -> None:
    async with aiohttp.ClientSession(auth=auth) as session:
        lat, lon = await geocode_postcode(session, postcode)
        bbox = bounding_box(lat, lon, radius_km)
        print(
            f"Monitoring airspace over {postcode} at {lat:.4f}, {lon:.4f} with {radius_km} km radius.\n"
            f"Polling OpenSky every {poll_interval} seconds...\n"
        )
        while True:
            try:
                states = await fetch_states(session, bbox, auth)
                if not states:
                    print("No aircraft currently overhead.")
                else:
                    print(f"Found {len(states)} aircraft:")
                    details_list = await asyncio.gather(*[enrich_aircraft(session, s, auth) for s in states])
                    for state, details in zip(states, details_list):
                        print(format_aircraft_output(state, details))
                        print("-")
            except aiohttp.ClientResponseError as exc:
                print(f"OpenSky API returned an error: {exc.status} {exc.message}")
            except Exception as exc:
                print(f"Unexpected error: {exc}")

            await asyncio.sleep(poll_interval)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Monitor air traffic over a UK postcode using OpenSky data.")
    parser.add_argument("postcode", help="UK postcode to monitor, e.g. SW1A 1AA")
    parser.add_argument("--radius-km", type=float, default=10.0, help="Radius around the postcode to monitor (km).")
    parser.add_argument("--poll-interval", type=float, default=30.0, help="Seconds between API polls.")
    parser.add_argument("--opensky-user", help="Optional OpenSky username for authenticated requests.")
    parser.add_argument("--opensky-password", help="Optional OpenSky password for authenticated requests.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    auth = None
    if args.opensky_user and args.opensky_password:
        auth = aiohttp.BasicAuth(login=args.opensky_user, password=args.opensky_password)

    try:
        asyncio.run(
            monitor_airspace(
                postcode=args.postcode,
                radius_km=args.radius_km,
                poll_interval=args.poll_interval,
                auth=auth,
            )
        )
    except KeyboardInterrupt:
        print("Stopping monitor.")


if __name__ == "__main__":
    main(sys.argv[1:])
