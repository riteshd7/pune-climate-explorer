import argparse
from pathlib import Path

import xarray as xr

PUNE_LATITUDE = 18.52
PUNE_LONGITUDE = 73.86

parser = argparse.ArgumentParser(
    description="Extract monthly Pune temperatures from an ERA5-Land NetCDF file."
)
parser.add_argument("input_path", type=Path, help="NetCDF file to read")
parser.add_argument("output_path", type=Path, help="CSV file to write")
args = parser.parse_args()

input_path = args.input_path
output_path = args.output_path

with xr.open_dataset(input_path, engine="netcdf4") as dataset:
    temperature = dataset["t2m"]

    pune_temperature = temperature.sel(
        latitude=PUNE_LATITUDE,
        longitude=PUNE_LONGITUDE,
        method="nearest",
    )

    print("Selected grid latitude:", float(pune_temperature.latitude.item()))
    print("Selected grid longitude:", float(pune_temperature.longitude.item()))

    temperature_c = (pune_temperature - 273.15).rename("temperature_c")
    table = temperature_c.to_dataframe().reset_index()

time_column = "valid_time" if "valid_time" in table.columns else "time"
table["month_start"] = (
    table[time_column].dt.to_period("M").dt.to_timestamp()
)

result = table[["month_start", "temperature_c"]].sort_values("month_start")

output_path.parent.mkdir(parents=True, exist_ok=True)
result.to_csv(output_path, index=False, float_format="%.2f")

print(result.to_string(index=False))
print(f"\nSaved {len(result)} rows to {output_path}")