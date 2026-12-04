import argparse
from pathlib import Path

import xarray as xr


def main():
    parser = argparse.ArgumentParser(
        description="Extract daily ACCESS-CM2 temperatures near Pune."
    )
    parser.add_argument("input_path", type=Path, help="NetCDF file to read")
    parser.add_argument("output_path", type=Path, help="Daily CSV to write")
    args = parser.parse_args()

    with xr.open_dataset(args.input_path, engine="netcdf4") as dataset:
        pune = dataset["tas"].sel(lat=18.52, lon=73.86, method="nearest")
        if pune.attrs.get("units") != "K":
            raise ValueError("Expected the NetCDF temperature units to be K.")

        print(f"Selected grid point: {pune.lat.item():.3f}, {pune.lon.item():.3f}")
        daily = pune.to_series().rename('tas[unit="K"]').reset_index()

    args.output_path.parent.mkdir(parents=True, exist_ok=True)
    daily.to_csv(args.output_path, index=False)
    print(f"Saved {len(daily)} daily rows to {args.output_path}")


if __name__ == "__main__":
    main()