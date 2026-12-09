"""Download one ERA5-Land baseline NetCDF for the India city manifest."""

import argparse
import json

from batch_projections import (
    CDS_DATASET,
    INDIA_AREA,
    ROOT,
    SHARED_ERA5,
    extract_historical,
    historical_request,
    read_cities,
    save_atomic,
)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show-request", action="store_true", help="Print the CDS parameters without submitting")
    args = parser.parse_args()
    cities = read_cities(ROOT / "cities.csv")
    pune = cities[0]
    request = historical_request(pune)
    request["area"] = INDIA_AREA
    if args.show_request:
        print(json.dumps({"dataset": CDS_DATASET, "request": request, "target": str(SHARED_ERA5)}, indent=2))
        return 0

    if not SHARED_ERA5.is_file():
        try:
            import cdsapi
        except ImportError:
            parser.exit(1, 'Install cdsapi first with: python -m pip install "cdsapi>=0.7.7"\n')

        try:
            client = cdsapi.Client()
        except Exception:
            parser.exit(1, "CDS client setup failed. Configure your local CDS API credentials "
                        "as described at https://cds.climate.copernicus.eu/how-to-api.\n")

        def download(path):
            client.retrieve(CDS_DATASET, request).download(str(path))
            extract_historical(path, pune["latitude"], pune["longitude"])

        try:
            save_atomic(SHARED_ERA5, download)
        except (OSError, ValueError, RuntimeError, KeyError, AssertionError) as exc:
            parser.exit(1, f"CDS download or file check failed ({type(exc).__name__}). "
                        "Check your local CDS API configuration, accepted dataset terms, and request status.\n")

    failures = []
    for city in cities:
        try:
            extract_historical(SHARED_ERA5, city["latitude"], city["longitude"])
        except (OSError, ValueError, KeyError) as exc:
            failures.append((city["name"], str(exc)))
    print(f"Regional baseline: {SHARED_ERA5}")
    print(f"Validated baseline coverage for {len(cities) - len(failures)}/{len(cities)} cities.")
    for name, error in failures:
        print(f"{name}: {error}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
