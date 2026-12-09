"""Build local city projections using the calculation in sql/09 and sql/10."""

import argparse
import calendar
import csv
import json
import math
import os
import re
import shutil
import time
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, localcontext
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

import pandas as pd
import xarray as xr

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data/raw"
SHARED_ERA5 = RAW / "era5_land_india_1991_2020.nc"
CDS_DATASET = "reanalysis-era5-land-monthly-means"
NASA_BASE = "https://ds.nccs.nasa.gov/thredds/ncss/grid/AMES/NEX/GDDP-CMIP6"
INDIA_AREA = [34.5, 69.4, 8.2, 95.3]
PUBLISHED_API = "https://pune-climate-explorer-1.onrender.com/api/projections/annual"
MODEL = "ACCESS-CM2"
MEMBER = "r1i1p1f1"
SCENARIO = "ssp245"
VERSION = "2.0"
BASELINE = range(1991, 2021)
FUTURE = range(2027, 2077)
LATE = range(2057, 2077)


def read_cities(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        cities = list(csv.DictReader(source))
    if not cities or set(cities[0]) != {"city_id", "name", "state", "latitude", "longitude"}:
        raise ValueError("Expected city_id,name,state,latitude,longitude in the city manifest.")
    ids = set()
    for city in cities:
        city_id = city["city_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", city_id or "") or city_id in ids:
            raise ValueError(f"Invalid or duplicate city ID: {city_id!r}")
        ids.add(city_id)
        for axis, limit in (("latitude", 90), ("longitude", 180)):
            city[axis] = float(city[axis])
            if not -limit <= city[axis] <= limit:
                raise ValueError(f"{city_id}: {axis} out of range")
    if "pune" not in ids:
        raise ValueError("Include Pune in the manifest for comparison with the published API.")
    order = {"pune": 0, "mumbai": 1, "delhi": 2}
    return sorted(cities, key=lambda city: order.get(city["city_id"], 3))


def save_atomic(path, writer):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as stream:
        temp = Path(stream.name)
    try:
        writer(temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def fetch(url, path):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=60) as response, path.open("wb") as output:
                shutil.copyfileobj(response, output)
            return
        except (URLError, TimeoutError) as exc:
            if attempt == 2 or (isinstance(exc, HTTPError) and exc.code < 500 and exc.code != 429):
                raise
            time.sleep(2 ** attempt)


def month_index(years):
    return pd.PeriodIndex([f"{year}-{month:02d}" for year in years for month in range(1, 13)], freq="M")


def historical_request(city):
    # Leave grid points on both sides of the requested location in the return.
    lat, lon = (Decimal(str(city[axis])) for axis in ("latitude", "longitude"))
    padding = Decimal(".25")
    tenth = Decimal(".1")
    return {
        "product_type": ["monthly_averaged_reanalysis"],
        "variable": ["2m_temperature"],
        "year": [str(year) for year in BASELINE],
        "month": [f"{month:02d}" for month in range(1, 13)],
        "time": ["00:00"],
        "area": [
            float((lat + padding).quantize(tenth, rounding=ROUND_CEILING)),
            float((lon - padding).quantize(tenth, rounding=ROUND_FLOOR)),
            float((lat - padding).quantize(tenth, rounding=ROUND_FLOOR)),
            float((lon + padding).quantize(tenth, rounding=ROUND_CEILING)),
        ],
        "data_format": "netcdf",
        "download_format": "unarchived",
    }


def historical_months(city, work, allow_cds, supplied, shared, provenance, nearest_valid=False):
    city_id = city["city_id"]
    lat, lon = city["latitude"], city["longitude"]
    request = historical_request(city)
    local = RAW / ("era5_land_1991_2020.nc" if city_id == "pune" else f"era5_land_{city_id}_1991_2020.nc")
    area_key = "_".join(map(str, request["area"]))
    cached = work / "cache/era5" / f"{area_key}.nc"
    path = supplied
    if path is None:
        path = next((option for option in (local, cached, shared) if option.is_file()), cached)
    provenance.update(dataset=CDS_DATASET, variable="t2m", units="K",
                      grid_rule="nearest latitude and longitude", file=str(path),
                      download_request=request if path == cached else None)
    if not path.is_file():
        if supplied:
            raise FileNotFoundError(f"Specified ERA5-Land NetCDF is missing: {supplied}")
        if not allow_cds:
            raise FileNotFoundError(f"Missing ERA5-Land NetCDF. Supply {local} or use --download-era5.")
        try:
            import cdsapi
        except ImportError:
            raise RuntimeError("Install cdsapi and configure your local CDS credentials before using --download-era5.") from None

        def download(temp):
            cdsapi.Client().retrieve(CDS_DATASET, request).download(str(temp))
            extract_historical(temp, lat, lon, fallback={} if nearest_valid else None)

        try:
            save_atomic(path, download)
        except Exception as exc:
            # Provider exceptions may include private request details or credentials.
            raise RuntimeError(f"CDS download failed ({type(exc).__name__}). Check local CDS setup and dataset terms.") from None
    months, cell = extract_historical(path, lat, lon, fallback=provenance if nearest_valid else None)
    provenance["grid_cell"] = cell
    return months


def nearest_valid_land(temperature, lat, lon):
    # Check a small neighborhood only, and require every baseline month to be finite.
    neighbors = temperature.where(
        (abs(temperature.latitude - lat) <= .3) & (abs(temperature.longitude - lon) <= .3), drop=True
    ).load()
    time_axis = "valid_time" if "valid_time" in neighbors.dims else "time"
    available = neighbors.where(abs(neighbors) < math.inf).notnull().all(dim=time_axis)
    lat_radians = math.radians(lat)
    candidates = []
    for i, j in zip(*available.transpose("latitude", "longitude").values.nonzero()):
        y, x = float(available.latitude[i]), float(available.longitude[j])
        # The haversine term is monotonic with great-circle distance.
        distance = (math.sin(math.radians(y - lat) / 2) ** 2
                    + math.cos(lat_radians) * math.cos(math.radians(y))
                    * math.sin(math.radians(x - lon) / 2) ** 2)
        candidates.append((distance, y, x))
    if not candidates:
        raise ValueError("No ERA5-Land cell with 360 valid months within 0.3° of both coordinates")
    distance, y, x = min(candidates)
    return neighbors.sel(latitude=y, longitude=x), 12742 * math.asin(math.sqrt(distance))


def extract_historical(path, lat, lon, fallback=None):
    with xr.open_dataset(path, engine="netcdf4") as dataset:
        temperature = dataset["t2m"]
        if temperature.attrs.get("units") != "K":
            raise ValueError(f"{path}: expected t2m in Kelvin")
        for axis, coordinate in (("latitude", lat), ("longitude", lon)):
            values = temperature[axis]
            if not float(values.min()) <= coordinate <= float(values.max()):
                raise ValueError(f"{path}: requested location is outside its {axis} coverage")
        point = temperature.sel(latitude=lat, longitude=lon, method="nearest")
        cell = [round(float(point[axis]), 8) for axis in ("latitude", "longitude")]
        table = (point - 273.15).to_series().sort_index()
        if not table.index.to_period("M").equals(month_index(BASELINE)):
            raise ValueError(f"{path}: expected exactly January 1991 to December 2020")
        if not all(map(math.isfinite, table)):
            if fallback is None or table.notna().any():
                raise ValueError(f"{path}: selected ERA5-Land cell has missing or invalid values")
            point, distance = nearest_valid_land(temperature, lat, lon)
            fallback.update(grid_rule="nearest valid ERA5-Land cell after all-month mask",
                            masked_grid_cell=cell, distance_from_city_km=round(distance, 2))
            cell = [round(float(point[axis]), 8) for axis in ("latitude", "longitude")]
            table = (point - 273.15).to_series().sort_index()
        return [Decimal(f"{value:.2f}") for value in table], cell


def nasa_file_url(scenario, year):
    filename = f"tas_day_{MODEL}_{scenario}_{MEMBER}_gn_{year}_v{VERSION}.nc"
    return f"{NASA_BASE}/{MODEL}/{scenario}/{MEMBER}/tas/{filename}"


def nasa_url(scenario, year, lat, lon):
    query = urlencode({
        "var": "tas", "latitude": lat, "longitude": lon,
        "time_start": f"{year}-01-01T00:00:00Z", "time_end": f"{year}-12-31T23:59:59Z",
        "accept": "csv",
    })
    return f"{nasa_file_url(scenario, year)}?{query}"


def nasa_region_url(scenario, year):
    north, west, south, east = INDIA_AREA
    query = urlencode({
        "var": "tas", "north": north, "west": west, "south": south, "east": east,
        "time_start": f"{year}-01-01T00:00:00Z", "time_end": f"{year}-12-31T23:59:59Z",
        "accept": "netCDF4",
    })
    return f"{nasa_file_url(scenario, year)}?{query}"


def model_months(path, year, lat, lon):
    if path.suffix == ".nc":
        with xr.open_dataset(path, engine="netcdf4") as dataset:
            point = dataset["tas"].sel(lat=lat, lon=lon, method="nearest")
            if point.attrs.get("units") != "K":
                raise ValueError(f"{path}: expected tas in Kelvin")
            daily = point.to_series().rename('tas[unit="K"]').reset_index()
            daily["lat"], daily["lon"] = float(point.lat), float(point.lon)
    else:
        daily = pd.read_csv(path)
    time = pd.to_datetime(daily["time"], utc=True).dt.tz_localize(None).dt.normalize()
    values = pd.to_numeric(daily['tas[unit="K"]']) - 273.15
    series = pd.Series(values.to_numpy(), index=time).sort_index()
    cell = []
    for names in (('latitude[unit="degrees_north"]', "lat"), ('longitude[unit="degrees_east"]', "lon")):
        column = next((name for name in names if name in daily.columns), None)
        if column is None:
            raise ValueError(f"{path}: missing model grid coordinates")
        coords = daily[column].unique()
        if len(coords) != 1 or not math.isfinite(coords[0]):
            raise ValueError(f"{path}: multiple or invalid model grid coordinates")
        cell.append(float(coords[0]))
    monthly = aggregate_model_days(series, year, path)
    return [Decimal(f"{value:.2f}") for value in monthly], cell


def aggregate_model_days(daily, year, path):
    if not daily.index.equals(pd.date_range(f"{year}-01-01", f"{year}-12-31")):
        raise ValueError(f"{path}: expected exactly one record per Gregorian day")
    if daily.isna().to_numpy().any() or (daily.abs().to_numpy() == math.inf).any():
        raise ValueError(f"{path}: missing or invalid tas values")
    return daily.resample("MS").mean()


def regional_model_months(path, year, cities):
    ids = [city["city_id"] for city in cities]
    latitude = xr.DataArray([city["latitude"] for city in cities], dims="city", coords={"city": ids})
    longitude = xr.DataArray([city["longitude"] % 360 for city in cities], dims="city", coords={"city": ids})
    with xr.open_dataset(path, engine="netcdf4") as dataset:
        tas = dataset["tas"]
        if tas.attrs.get("units") != "K":
            raise ValueError(f"{path}: expected tas in Kelvin")
        # Read the compact regional array once instead of decompressing it for every city.
        points = tas.load().sel(lat=latitude, lon=longitude, method="nearest")
        daily = points.transpose("time", "city").to_pandas()
        cells = list(zip(map(float, points.lat.values), map(float, points.lon.values)))
    daily.index = pd.to_datetime(daily.index, utc=True).tz_localize(None).normalize()
    valid = daily.notna().all() & (daily.abs() < math.inf).all()
    monthly = aggregate_model_days((daily.loc[:, valid] - 273.15).sort_index(), year, path)
    return {
        city_id: ([Decimal(f"{value:.2f}") for value in monthly[city_id]], list(cell))
        for city_id, cell in zip(ids, cells) if valid[city_id]
    }


def get_model(city, work, online, provenance, *, regional_cache=None, cities=()):
    lat, lon = city["latitude"], city["longitude"]
    matches_pune = (city["city_id"], lat, lon) == ("pune", 18.52, 73.86)
    request_lon = lon % 360
    baseline, future = [], []
    provenance.update(dataset="NEX-GDDP-CMIP6", model=MODEL, member=MEMBER, version=VERSION,
                      grid_resolution_degrees=0.25, variable="tas", units="K",
                      grid_rule="NASA NCSS nearest point or local xarray nearest point",
                      requests=[])
    for years, output in ((BASELINE, baseline), (FUTURE, future)):
        for year in years:
            scenario = "historical" if year <= 2014 else SCENARIO
            url = nasa_url(scenario, year, lat, request_lon)
            path = work / "cache/nasa" / f"{lat}_{request_lon}" / f"{scenario}_{year}.csv"
            if matches_pune:
                stem = f"nasa_access_cm2_{scenario}_{year}"
                for candidate in (RAW / f"{stem}.nc", RAW / f"{stem}.csv"):
                    if candidate.is_file():
                        path = candidate
                        break
            if not path.is_file():
                regional = work / "cache/nasa_region" / f"{scenario}_{year}.nc"
                original = RAW / f"nasa_access_cm2_{scenario}_{year}.nc"
                if original.is_file():
                    path = original
                elif regional.is_file():
                    path, url = regional, nasa_region_url(scenario, year)
            source = {"year": year, "scenario": scenario, "file": str(path)}
            if path.suffix == ".nc" and path.parent == RAW:
                source["source"] = "original NASA model NetCDF"
            else:
                source["ncss_url"] = url
            provenance["requests"].append(source)
            if not path.is_file():
                if not online:
                    raise FileNotFoundError(f"Missing NASA input for {scenario} {year}: {path}")

                def download(temp):
                    fetch(url, temp)
                    model_months(temp, year, lat, request_lon)

                save_atomic(path, download)
            if regional_cache is not None and path.parent.name == "nasa_region":
                if path not in regional_cache:
                    regional_cache[path] = regional_model_months(path, year, cities)
                data = regional_cache[path].get(city["city_id"])
            else:
                data = None
            if data is None:
                monthly, cell = model_months(path, year, lat, request_lon)
            else:
                monthly, cell = data
            recorded = provenance.setdefault("grid_cell", cell)
            if cell != recorded or abs(cell[0] - lat) > .126 or abs((cell[1] - lon + 180) % 360 - 180) > .126:
                raise ValueError(f"{path}: unexpected model cell {cell} for {lat}, {lon}")
            output.extend(monthly)
    return baseline, future


def round2(value):
    return value.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def calculate(history, baseline, future):
    """Use the same monthly rounding, Gregorian weighting and two API fields."""
    with localcontext() as context:
        context.prec = 40
        offsets = [(sum(history[m::12]) - sum(baseline[m::12])) / 30 for m in range(12)]
        model_mean = [sum(baseline[m::12]) / 30 for m in range(12)]
        rounded, annual_change = [], []
        for index, year in enumerate(FUTURE):
            days = [calendar.monthrange(year, month)[1] for month in range(1, 13)]
            temperatures = future[index * 12:(index + 1) * 12]
            projected = [round2(value + offset) for value, offset in zip(temperatures, offsets)]
            changes = [round2(value - mean) for value, mean in zip(temperatures, model_mean)]
            annual_p = sum(value * weight for value, weight in zip(projected, days)) / sum(days)
            annual_c = sum(value * weight for value, weight in zip(changes, days)) / sum(days)
            rounded.append({"year": year, "projected_temperature_c": float(round2(annual_p)),
                            "change_from_baseline_c": float(round2(annual_c))})
            if year in LATE:
                annual_change.append(annual_c)
        return rounded, float(round2(sum(annual_change) / len(LATE)))


def compare_pune(rows, warming, path, online):
    if not path.is_file():
        if not online:
            raise FileNotFoundError(f"Published API snapshot is missing: {path}")
        save_atomic(path, lambda temp: fetch(PUBLISHED_API, temp))
    reference = json.loads(path.read_text(encoding="utf-8-sig"))
    if (reference["model"], reference["scenario"], reference["baseline_period"]) != (MODEL, SCENARIO, "1991–2020"):
        raise ValueError("Published API model, scenario or baseline period differs")
    expected = reference["annual_projections"]
    if [row["year"] for row in expected] != list(FUTURE):
        raise ValueError("Published API reference does not contain the 50 ordered years 2027–2076")
    mismatches = [
        {"year": actual["year"], "batch": actual, "published": published}
        for actual, published in zip(rows, expected) if actual != published
    ]
    summary = reference["late_period_summary"]
    summary_matches = (
        summary["start_year"] == LATE.start and summary["end_year"] == LATE.stop - 1
        and summary["years_in_average"] == len(LATE) and summary["mean_change_c"] == warming == 2.80
    )
    return {"status": "mismatch" if mismatches or not summary_matches else "passed",
            "url": PUBLISHED_API, "file": str(path), "rows_compared": len(expected),
            "mismatches": mismatches, "batch_mean_change_c": warming,
            "published_late_period_summary": summary, "late_mean_matches": summary_matches}


def quality_checks(cities, results):
    expected = {(city["city_id"], year) for city in cities for year in FUTURE}
    counts = Counter()
    missing_values = []
    observed_cells = defaultdict(list)
    expected_cells = defaultdict(list)
    incomplete_cities = {}
    for city in cities:
        # Native NEX 0.25-degree cell centers sit 0.125 degrees from grid edges.
        predicted_cell = tuple(math.floor(city[axis] * 4) / 4 + .125 for axis in ("latitude", "longitude"))
        expected_cells[predicted_cell].append(city["city_id"])
    for result in results:
        city_id = result["city"]["city_id"]
        cell = result["model_source"].get("grid_cell")
        if cell is not None:
            observed_cells[tuple(cell)].append(city_id)
        if result["status"] != "complete":
            incomplete_cities[city_id] = {"stage": result["failed_stage"], "error": result["error"]}
        for row in result.get("annual_projections", []):
            year = row["year"]
            counts[city_id, year] += 1
            for field in ("projected_temperature_c", "change_from_baseline_c"):
                value = row.get(field)
                if not isinstance(value, (int, float)) or not math.isfinite(value):
                    missing_values.append({"city_id": city_id, "year": year, "field": field})
    missing_years = defaultdict(list)
    for city_id, year in sorted(expected - counts.keys()):
        missing_years[city_id].append(year)
    duplicates = [
        {"city_id": city_id, "year": year, "count": count}
        for (city_id, year), count in sorted(counts.items()) if count > 1
    ]
    unexpected = sorted(counts.keys() - expected)
    not_run = sorted({city["city_id"] for city in cities} - {result["city"]["city_id"] for result in results})
    return {
        "status": "failed" if missing_years or duplicates or missing_values or unexpected or incomplete_cities else "passed",
        "expected_records": len(expected), "actual_records": sum(counts.values()),
        "missing_years_by_city": missing_years, "duplicate_city_years": duplicates,
        "missing_or_nonfinite_values": missing_values, "unexpected_city_years": unexpected,
        "incomplete_cities": incomplete_cities, "cities_not_run": not_run,
        "cities_with_observed_model_cells": sum(map(len, observed_cells.values())),
        "shared_observed_model_cells": [
            {"grid_cell": cell, "city_ids": ids} for cell, ids in observed_cells.items() if len(ids) > 1
        ],
        "shared_expected_model_cells": [
            {"grid_cell": cell, "city_ids": ids} for cell, ids in expected_cells.items() if len(ids) > 1
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cities", type=Path, default=ROOT / "cities.csv")
    parser.add_argument("--work", type=Path, default=ROOT / "data/processed/city_batch")
    parser.add_argument("--api-reference", type=Path)
    parser.add_argument("--era5", action="append", default=[], metavar="CITY=NETCDF",
                        help="Use an existing ERA5-Land NetCDF for this city")
    parser.add_argument("--era5-shared", type=Path, default=SHARED_ERA5,
                        help="Use one regional ERA5-Land NetCDF for cities without their own file")
    parser.add_argument("--nearest-valid-era5", action="store_true",
                        help="For entirely masked ERA5-Land cells, use the nearest complete local land cell")
    parser.add_argument("--offline", action="store_true", help="Use local inputs and API snapshot only")
    parser.add_argument("--download-era5", action="store_true", help="Enable authenticated CDS downloads")
    args = parser.parse_args()
    if args.offline and args.download_era5:
        parser.error("--offline and --download-era5 cannot be used together")
    cities = read_cities(args.cities)
    supplied = {}
    for option in args.era5:
        city_id, separator, path = option.partition("=")
        if not separator or not path or city_id not in {city["city_id"] for city in cities} or city_id in supplied:
            parser.error(f"Expected a unique city ID and NetCDF path in --era5: {option}")
        supplied[city_id] = Path(path)
    reference = args.api_reference or args.work / "cache/published_pune_annual.json"
    report = {"baseline_period": [BASELINE.start, BASELINE.stop - 1],
              "projection_period": [FUTURE.start, FUTURE.stop - 1], "cities": []}
    regional_cache = {}
    for city in cities:
        if len(report["cities"]) == 3:
            pilot_ids = {item["city"]["city_id"] for item in report["cities"]}
            if (pilot_ids != {"pune", "mumbai", "delhi"} or
                    any(item["status"] != "complete" for item in report["cities"])):
                report["stopped"] = "Complete all three pilot cities before expanding the batch."
                break
        result = {"city": city, "historical_source": {}, "model_source": {}}
        report["cities"].append(result)
        stage = "era5_land_baseline"
        try:
            history = historical_months(city, args.work, args.download_era5,
                                        supplied.get(city["city_id"]), args.era5_shared,
                                        result["historical_source"], args.nearest_valid_era5)
            stage = "nasa_model_inputs"
            baseline, future = get_model(city, args.work, not args.offline, result["model_source"],
                                         regional_cache=regional_cache, cities=cities)
            stage = "projection_calculation"
            rows, warming = calculate(history, baseline, future)
            result.update(status="complete", annual_projections=rows, late_period_mean_change_c=warming)
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            result.update(status="failed", failed_stage=stage, error=str(exc))
        if city["city_id"] == "pune" and result["status"] == "complete":
            try:
                report["pune_validation"] = compare_pune(rows, warming, reference, not args.offline)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                report["pune_validation"] = {"status": "unverified", "error": str(exc)}
        if city["city_id"] == "pune" and len(cities) > 3:
            if report.get("pune_validation", {}).get("status") != "passed":
                report["stopped"] = "Pune must pass the published comparison before expanding the pilot."
                break
    checks = quality_checks(cities, report["cities"])
    report["quality_checks"] = checks
    report_path = args.work / ("pilot_report.json" if len(cities) <= 3 else "batch_report.json")
    save_atomic(report_path, lambda temp: temp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8"))
    for result in report["cities"]:
        print(f'{result["city"]["name"]}: {result.get("error", result["status"])}')
    verification = report.get("pune_validation", {})
    print(f'Pune API comparison: {verification.get("error", verification.get("status", "unavailable"))}')
    print(f'Annual records: {checks["actual_records"]}/{checks["expected_records"]}')
    if "stopped" in report:
        print(report["stopped"])
    print(report_path)
    return int(verification.get("status") != "passed" or "stopped" in report or checks["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
