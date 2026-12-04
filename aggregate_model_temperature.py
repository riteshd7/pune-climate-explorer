import argparse
from pathlib import Path

import pandas as pd


def main():
    parser = argparse.ArgumentParser(
        description="Convert one year of daily NASA temperatures to monthly averages."
    )
    
    parser.add_argument("input_path", type=Path, help="Daily NASA CSV to read")
    parser.add_argument("output_path", type=Path, help="Monthly CSV to write")
    parser.add_argument("--year", type=int, required=True, help="Year in the daily CSV")
    args = parser.parse_args()

    daily = pd.read_csv(args.input_path)

    timestamps = pd.to_datetime(daily["time"], utc=True)
    daily["date"] = timestamps.dt.tz_localize(None).dt.normalize()
    daily["temperature_c"] = pd.to_numeric(daily['tas[unit="K"]']) - 273.15
    daily = daily.sort_values("date")

    expected_dates = pd.date_range(
    f"{args.year}-01-01",
    f"{args.year}-12-31",
    freq="D",
    )
    if not pd.DatetimeIndex(daily["date"]).equals(expected_dates):
        raise ValueError(f"Expected exactly one reading per day in {args.year}.")

    if daily["temperature_c"].isna().any():
        raise ValueError("The CSV contains missing temperature values.")

    monthly = (
        daily.set_index("date")["temperature_c"]
        .resample("MS")
        .mean()
        .rename_axis("month_start")
        .reset_index()
    )

    args.output_path.parent.mkdir(parents=True, exist_ok=True)
    monthly.to_csv(args.output_path, index=False, float_format="%.2f")

    print(monthly.to_string(index=False, float_format=lambda value: f"{value:.2f}"))
    print(f"\nRead {len(daily)} daily rows. Saved {len(monthly)} monthly rows.")


if __name__ == "__main__":
    main()