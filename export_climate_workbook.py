"""Export and verify the completed India climate batch as an Excel workbook."""

import argparse
import json
import math
from calendar import monthrange
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from textwrap import wrap

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties

from batch_projections import extract_historical, round2

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "data/processed/city_batch/batch_report.json"
OUTPUT = ROOT / "output/india_climate_projections_2027_2076.xlsx"
SHEETS = ["Annual Projections", "Warming by City", "Methodology"]
YEARS = list(range(2027, 2077))
LATE_YEARS = range(2057, 2077)
BASELINE = "1991–2020"
LATE_PERIOD = "2057–2076"
HEADER_ROW = 7
SIGNED_C = "+0.00;-0.00;0.00"
FONT = "Helvetica Neue"
INK = "233B50"
CDS_URL = "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land-monthly-means"
NASA_URL = "https://www.nccs.nasa.gov/data-collections/nex-gddp-cmip6/"

ANNUAL_HEADERS = ("City ID", "City", "State or UT", "Year", "Projected annual temperature (°C)",
                  "Baseline temperature (°C)", "Change from baseline (°C)")
SUMMARY_HEADERS = ("City ID", "City", "State or UT", "Annual records", "Projection period", "Baseline period",
                   "Warming period", "Mean projected temperature (°C)", "Mean warming (°C)")
METHOD_HEADERS = ("Topic", "Method or coverage detail")


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def baseline_temperatures(result):
    city, source = result["city"], result["historical_source"]
    path = Path(source["file"])
    if not path.is_file():
        path = ROOT / "data/raw" / source["file"].replace("\\", "/").rsplit("/", 1)[-1]
    temperatures, cell = extract_historical(
        path, city["latitude"], city["longitude"],
        fallback={} if "masked_grid_cell" in source else None,
    )
    if cell != source["grid_cell"]:
        raise ValueError(f"{city['city_id']}: ERA5-Land cell differs from the verified batch.")
    if len(temperatures) != 360:
        raise ValueError(f"{city['city_id']}: expected 360 baseline temperatures.")
    monthly_mean = [sum(temperatures[i::12]) / 30 for i in range(12)]
    annual = {}
    for year in (2027, 2028):
        days = [monthrange(year, month)[1] for month in range(1, 13)]
        annual[sum(days)] = float(round2(sum(value * weight for value, weight in zip(monthly_mean, days)) / sum(days)))
    return annual


def methodology_rows(cities):
    rows = [
        ("Historical input", "Copernicus CDS ERA5-Land monthly averaged reanalysis, 2 m temperature (t2m), January 1991 to December 2020. The pipeline converts Kelvin to Celsius and rounds each monthly input to 0.01 °C."),
        ("Model and scenario", "NASA NEX-GDDP-CMIP6 daily near-surface air temperature (tas), ACCESS-CM2 v2.0, member r1i1p1f1, on a 0.25° grid. Projections use SSP2-4.5 (ssp245) for 2027–2076."),
        ("Model baseline", "1991–2014 uses the historical experiment. 2015–2020 uses SSP2-4.5. Daily temperatures are converted to Celsius and averaged by calendar month, then rounded to 0.01 °C."),
        ("City-to-grid matching", "The pipeline selects the nearest latitude and longitude separately on the ERA5-Land and NASA grids. Three pilot cities retain their original verified baseline files. The other cities use the regional ERA5-Land file."),
        ("Monthly calibration", "Subtract the 1991–2020 model mean for the matching calendar month from each future model month. Add that change to the matching ERA5-Land monthly mean. Round the projected value and the model change separately to 0.01 °C."),
        ("Annual aggregation", "Weight the 12 monthly projections and monthly model changes by days in each month, including leap days. The annual change column contains the weighted model changes."),
        ("Annual baseline temperature", "Weight the 12 ERA5-Land calendar-month means for 1991–2020 by days in the projection year. Independent rounding can make the displayed projected temperature minus the baseline differ from the change column."),
        ("Late-century summary", "For 2057–2076 each year has equal weight. Mean projected temperature averages the displayed annual projections. Mean warming comes from the batch’s annual changes before their final display rounding."),
        ("Coverage and limits", "The completed batch covers all 50 cities. Coastal replacement cells listed below contain all 360 baseline months. Each value represents a grid cell and a single climate model and scenario."),
    ]
    for result in cities:
        source = result["historical_source"]
        if "masked_grid_cell" in source:
            old_lat, old_lon = source["masked_grid_cell"]
            new_lat, new_lon = source["grid_cell"]
            rows.append((
                f"{result['city']['name']} coastal baseline",
                f"ERA5-Land cell at {old_lat:.1f}°N, {old_lon:.1f}°E is masked. "
                f"Used the nearest complete land cell at {new_lat:.1f}°N, {new_lon:.1f}°E, "
                f"{source['distance_from_city_km']:.2f} km from the city point. The NASA model cell stays tied to the city coordinates.",
            ))
    return rows


def extract_tables(report):
    cities = report["cities"]
    pune_check = report["pune_validation"]
    if (len(cities) != 50 or report["baseline_period"] != [1991, 2020]
            or report["projection_period"] != [YEARS[0], YEARS[-1]]
            or report["quality_checks"]["status"] != "passed"
            or pune_check["status"] != "passed" or pune_check["rows_compared"] != 50
            or pune_check["batch_mean_change_c"] != 2.80):
        raise ValueError("Expected the verified 50-city report for 2027–2076 with Pune warming of +2.80 °C.")

    annual, summaries = [], []
    seen = set()
    for result in cities:
        city = result["city"]
        city_id, name, state = (city[field] for field in ("city_id", "name", "state"))
        if city_id in seen or result["status"] != "complete":
            raise ValueError(f"Duplicate or incomplete city: {city_id}")
        seen.add(city_id)
        rows = sorted(result["annual_projections"], key=lambda row: row["year"])
        if [row["year"] for row in rows] != YEARS:
            raise ValueError(f"{city_id}: expected one record per year for 2027–2076.")
        baseline_by_days = baseline_temperatures(result)
        for row in rows:
            projected, change = row["projected_temperature_c"], row["change_from_baseline_c"]
            if not finite_number(projected) or not finite_number(change):
                raise ValueError(f"{city_id}: missing or invalid temperature in {row['year']}.")
            days = 365 + monthrange(row["year"], 2)[1] - 28
            annual.append((city_id, name, state, row["year"], projected, baseline_by_days[days], change))

        warming = result["late_period_mean_change_c"]
        if not finite_number(warming) or (city_id == "pune" and warming != 2.80):
            raise ValueError(f"{city_id}: invalid late-period mean warming.")
        late_projections = [Decimal(str(row["projected_temperature_c"])) for row in rows if row["year"] in LATE_YEARS]
        mean_projected = float(round2(sum(late_projections) / len(LATE_YEARS)))
        summaries.append((city_id, name, state, len(rows), "2027–2076", BASELINE, LATE_PERIOD, mean_projected, warming))

    if "pune" not in seen:
        raise ValueError("The batch is missing Pune.")
    return annual, summaries, methodology_rows(cities)


def write_table(sheet, title, note, headers, rows, widths, formats, freeze_column="D"):
    sheet.sheet_view.showGridLines = False
    sheet.column_dimensions["A"].width = 2
    sheet.sheet_format.defaultRowHeight = 14
    sheet.row_dimensions[2].height = 22
    sheet.row_dimensions[HEADER_ROW].height = 24
    sheet["B2"] = title
    sheet["B2"].font = Font(name=FONT, size=14, bold=True, color=INK)
    sheet["B2"].alignment = Alignment(vertical="center")
    sheet["B3"] = sheet.title
    sheet["B3"].font = Font(name=FONT, size=10, color=INK)
    sheet["B5"] = note
    sheet["B5"].font = Font(name=FONT, size=10, italic=True, color=INK)

    rule = Border(bottom=Side(style="thin", color="B4CCD8"))
    for index, (heading, width) in enumerate(zip(headers, widths), start=2):
        col = get_column_letter(index)
        sheet.column_dimensions[col].width = width
        sheet.cell(2, index).border = rule
        cell = sheet.cell(HEADER_ROW, index, heading)
        cell.font = Font(name=FONT, size=10, bold=True, color=INK)
        cell.fill = PatternFill("solid", fgColor="F2F2F2")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    body = Font(name=FONT, size=10, color="202830")
    band = PatternFill("solid", fgColor="F5F8FA")
    for number, row in enumerate(rows, start=HEADER_ROW + 1):
        for index, value in enumerate(row, start=2):
            cell = sheet.cell(number, index, value)
            cell.font = body
            cell.alignment = Alignment(horizontal="right" if index in formats else "left", vertical="center")
            if number % 2 == 0:
                cell.fill = band
            if index in formats:
                cell.number_format = formats[index]
    last = get_column_letter(len(headers) + 1)
    sheet.auto_filter.ref = f"B{HEADER_ROW}:{last}{sheet.max_row}"
    sheet.freeze_panes = f"{freeze_column}{HEADER_ROW + 1}"
    sheet.print_title_rows = f"1:{HEADER_ROW}"
    sheet.print_area = f"B2:{last}{sheet.max_row}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    for margin in ("top", "bottom", "left", "right"):
        setattr(sheet.page_margins, margin, .25)


def create_workbook(tables):
    book = Workbook()
    book.calculation = CalcProperties(calcMode="autoNoTable", iterate=True, iterateCount=100, iterateDelta=.001)
    annual, summaries, methodology = tables
    annual_sheet = book.active
    annual_sheet.title = SHEETS[0]
    write_table(annual_sheet, "Annual temperature projections for India",
                f"ACCESS-CM2, SSP2-4.5. Temperature change is relative to {BASELINE}.",
                ANNUAL_HEADERS, annual, (24, 25, 23, 12, 37, 29, 31),
                {5: "0", 6: "0.00", 7: "0.00", 8: SIGNED_C})
    write_table(book.create_sheet(SHEETS[1]), "Late-century warming by city",
                f"Mean temperature and warming across {LATE_PERIOD}. Warming is relative to {BASELINE}.",
                SUMMARY_HEADERS, summaries, (24, 25, 23, 20, 21, 20, 20, 37, 23),
                {5: "0", 9: "0.00", 10: SIGNED_C})
    methods_sheet = book.create_sheet(SHEETS[2])
    write_table(methods_sheet, "India climate projection methodology",
                "Input sources, calculations, and coverage for the 2027–2076 projections.",
                METHOD_HEADERS, methodology, (35, 115), {}, freeze_column="C")
    for row, (_, detail) in enumerate(methodology, start=HEADER_ROW + 1):
        methods_sheet.cell(row, 3).alignment = Alignment(vertical="center", wrap_text=True)
        methods_sheet.row_dimensions[row].height = 14 * len(wrap(detail, width=90)) + 4
    for address, label, target in (("B6", "Copernicus CDS", CDS_URL), ("C6", "NASA NEX-GDDP-CMIP6", NASA_URL)):
        cell = methods_sheet[address]
        cell.value, cell.hyperlink = label, target
        cell.font = Font(name=FONT, size=10, color="336B87", underline="single")
    return book


def verify_workbook(path, tables):
    with path.open("rb") as source:
        book = load_workbook(source, data_only=True)
    try:
        if book.sheetnames != SHEETS:
            raise ValueError("Saved workbook has unexpected sheet names.")
        for sheet, expected, headers, freeze_column in zip(
            book, tables, (ANNUAL_HEADERS, SUMMARY_HEADERS, METHOD_HEADERS), ("D", "D", "C")
        ):
            last_column = len(headers) + 1
            rows = list(sheet.iter_rows(min_row=HEADER_ROW + 1, min_col=2, max_col=last_column, values_only=True))
            if rows != expected or sheet.freeze_panes != f"{freeze_column}{HEADER_ROW + 1}":
                raise ValueError(f"Saved data or frozen headers differ on {sheet.title}.")
            if sheet.auto_filter.ref != f"B{HEADER_ROW}:{get_column_letter(last_column)}{sheet.max_row}":
                raise ValueError(f"Wrong filter range on {sheet.title}.")
        annual, summaries, _ = book.worksheets
        if annual.max_row - HEADER_ROW != 2500 or summaries.max_row - HEADER_ROW != 50:
            raise ValueError("Expected 2,500 annual records and 50 city summaries.")
        for worksheet, columns in ((annual, (6, 7, 8)), (summaries, (9, 10))):
            for row in range(HEADER_ROW + 1, worksheet.max_row + 1):
                for col in columns:
                    cell = worksheet.cell(row, col)
                    if cell.data_type != "n" or not finite_number(cell.value):
                        raise ValueError(f"Expected a numeric temperature at {worksheet.title}!{cell.coordinate}.")
        pune_row = next(row for row in range(HEADER_ROW + 1, summaries.max_row + 1)
                        if summaries.cell(row, 2).value == "pune")
        if summaries.cell(pune_row, 10).value != 2.80:
            raise ValueError("Saved Pune mean warming differs from +2.80 °C.")
        if summaries.cell(pune_row, 9).value != 27.00:
            raise ValueError("Saved Pune mean projected temperature differs from 27.00 °C.")
    finally:
        book.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    tables = extract_tables(json.loads(args.report.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Stage beside the destination so Windows gives both files the same inherited ACL.
    with NamedTemporaryFile(dir=args.output.parent, suffix=".xlsx", delete=False) as temp:
        staged = Path(temp.name)
    try:
        workbook = create_workbook(tables)
        workbook.save(staged)
        workbook.close()
        verify_workbook(staged, tables)
        staged.replace(args.output)
    finally:
        staged.unlink(missing_ok=True)
    verify_workbook(args.output, tables)
    print(f"Verified 2,500 annual records and 50 city summaries. Pune warming: +2.80 °C.")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
