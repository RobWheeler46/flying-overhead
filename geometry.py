import math
from typing import Tuple


def bounding_box(lat: float, lon: float, radius_km: float) -> Tuple[float, float, float, float]:
    if radius_km <= 0:
        raise ValueError("radius_km must be positive")

    lat_delta = radius_km / 110.574
    lon_delta = radius_km / (111.320 * math.cos(math.radians(lat)))

    return (
        lat - lat_delta,
        lat + lat_delta,
        lon - lon_delta,
        lon + lon_delta,
    )
