# Flying Overhead Monitor

This repository provides a small Python script for monitoring the airspace above a UK postcode. The monitor resolves the postcode to latitude/longitude, polls OpenSky Network data for aircraft in the surrounding airspace, and enriches matches with aircraft metadata and recent flight route information.

## Requirements

- Python 3.11+
- `aiohttp` for HTTP requests

Install dependencies with:

```bash
python -m pip install -r requirements.txt
```

## Usage

Run the monitor with the postcode you want to observe:

```bash
python monitor.py SW1A 1AA --radius-km 15 --poll-interval 30
```

Arguments:

- `postcode`: UK postcode to monitor.
- `--radius-km`: Radius (in kilometers) around the postcode to watch. Defaults to 10 km.
- `--poll-interval`: Seconds between OpenSky polling requests. Defaults to 30 seconds.

The monitor prints aircraft summaries that include the type (manufacturer/model), recent origin/destination airports (when available), call sign, and position data. All API calls are anonymous; authenticated OpenSky credentials can be provided via the `--opensky-user` and `--opensky-password` flags to access more complete flight history.
