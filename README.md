# Pune Climate Explorer

Pune Climate Explorer is a web dashboard for exploring how annual temperatures in Pune are projected to change under the ACCESS-CM2 climate model and the SSP2-4.5 emissions scenario. The dashboard plots projections from 2027 to 2076 and summarizes average warming for 2057–2076 relative to 1991–2020.

- [Open the live dashboard](https://pune-climate-explorer-2.onrender.com/)
- [View the annual data as JSON](https://pune-climate-explorer-1.onrender.com/api/projections/annual)

## How to read the dashboard

Each chart point represents one projected year. The vertical axis shows the temperature change in degrees Celsius relative to the historical baseline. The summary card shows **+2.80 °C** of average projected warming over 2057–2076 and a **27.00 °C** average projected temperature for the same period. These values describe the selected model and scenario. The released dashboard covers annual projections.

## How the pieces fit together

| Layer | Tools | Responsibility |
|---|---|---|
| Climate inputs | Historical monthly temperatures and ACCESS-CM2 monthly projections | Supply the baseline and future model series |
| Data and calculations | PostgreSQL, pgAdmin, Neon | Store the monthly inputs, calculate projections through SQL views, and host the database |
| API | Python, FastAPI, Psycopg, Uvicorn | Query PostgreSQL and return annual data and summary metrics as JSON |
| Dashboard | React and Vite | Fetch the API response and render the chart, summary card, and error state |
| Deployment | Git, GitHub, Render | Deploy the API as a Web Service and the dashboard as a Static Site |

```mermaid
flowchart LR
    I["Monthly climate data"] --> D["PostgreSQL tables and views"]
    D --> A["FastAPI annual endpoint"]
    A --> F["React dashboard"]
```

## Build the database and projection logic

Choose one way to populate the database. A PostgreSQL backup reproduces the database as it was exported. Building from source data requires the original input files and SQL definitions to reproduce the published results.

### Option A: Restore the project database

1. Install PostgreSQL and pgAdmin. The project was exported from PostgreSQL 19. Use PostgreSQL 19 and its matching utilities for this backup.
2. In pgAdmin, create an empty local database named `pune_climate` if you don't already have one. Right-click the database, select **Restore**, and choose the project's custom-format `pune_climate.backup`.
3. If pgAdmin picks up an older utility, open **File → Preferences → Paths → Binary paths** and point it at the PostgreSQL 19 `bin` folder. Enter the directory containing `pg_restore.exe` and `pg_dump.exe`.
4. Open the Query Tool for the restored database and check the annual view:

   ```sql
   SELECT COUNT(*) AS annual_rows
   FROM public.pune_annual_projection;
   ```

   The published dataset has **50** annual records.

### Option B: Rebuild from monthly climate data

1. **Gather the inputs.** The 1991–2020 historical baseline came from the Copernicus Climate Data Store dataset `reanalysis-era5-land-monthly-means`. The saved NetCDF contains monthly averaged 2 m temperature (`t2m`) in Kelvin from January 1991 through December 2020. The returned grid spans 18.3–18.8°N and 73.6–74.1°E. The extractor selects the grid point nearest to 18.52°N, 73.86°E, which is 18.50°N, 73.90°E in that file. The exact submitted area bounds and download options remain unverified. For the model series, use the ACCESS-CM2 baseline and SSP2-4.5 future inputs described in `build_model_baseline.ps1`. [Copernicus ERA5-Land monthly averaged data](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land-monthly-means?tab=download)
2. **Prepare the data.** Select the Pune location or grid cell, normalize dates and temperature units, and check for duplicated or missing months. If an input uses Kelvin, convert it to Celsius by subtracting 273.15.
3. **Load PostgreSQL.** Create the tables using the project's schema and import the matching columns into `public.historical_monthly` and `public.climate_model_monthly`. Confirm coverage for both the baseline and future periods before calculating annual values.
4. **Create the SQL views in dependency order.** The project has a monthly calibration view, a monthly projection view, and the `public.pune_annual_projection` view. Use the project's SQL definitions for the actual calibration, unit handling, and aggregation. A general implementation would compare model and historical temperatures by calendar month over a shared reference period, apply the resulting corrections to the future months, and aggregate the adjusted values by year. The specific correction formula and month weighting affect the final values.
5. **Validate the outputs.** Check there is one annual value per year from 2027 through 2076 and that the 2057–2076 summary covers 20 years.

The annual temperature change is expressed as **projected annual temperature minus the historical baseline temperature**. The summary shows the mean projected temperature and mean change for the final 20 years. Exact raw-data reproduction requires the dataset identifiers, download settings, preprocessing steps, table schemas, and view definitions used for the published results.

## Run the local city batch

`cities.csv` lists 50 cities, including the Pune, Mumbai, and Delhi pilot. The manifest preserves the pilot coordinates and uses GeoNames populated-place coordinates for the additional cities. The report records the actual grid cell selected from each dataset. [GeoNames Gazetteer](https://download.geonames.org/export/dump/)

```powershell
.\.venv\Scripts\python.exe batch_projections.py
```

The runner uses the existing Pune inputs under `data/raw/`, downloads missing NASA point CSVs to a local cache, and saves the published Pune API response for comparison. The report at `data/processed/city_batch/batch_report.json` contains annual values, source coverage, duplicate city-years, missing temperatures or changes, shared model cells, and the Pune API comparison. Use `--offline` to work from local files and the cached API response. The runner completes the pilot and checks Pune against the API before processing additional cities.

For all 50 cities, request one ERA5-Land monthly averaged reanalysis file from the CDS link above. Select **2m temperature**, all 12 months of **1991–2020**, **00:00**, and **unarchived NetCDF**. Use a sub-region with **north 34.5, west 69.4, south 8.2, east 95.3**. Save the file as `data/raw/era5_land_india_1991_2020.nc` or pass its path with `--era5-shared`. The runner will continue to prefer existing city files. For example, copy the verified Mumbai and Delhi files to `data/raw/era5_land_mumbai_1991_2020.nc` and `data/raw/era5_land_delhi_1991_2020.nc`, or use `--era5 "mumbai=C:\path\to\mumbai.nc" --era5 "delhi=C:\path\to\delhi.nc"`.

To automate the single regional download, sign in and accept the dataset terms on the CDS site. Configure the CDS API client outside the repository and keep the credentials there. [CDS API setup](https://cds.climate.copernicus.eu/how-to-api)

```powershell
.\.venv\Scripts\python.exe download_era5_india.py --show-request
.\.venv\Scripts\python.exe download_era5_india.py
```

The first command prints the request without submitting it. The second downloads the NetCDF, or reuses it if it is already present, and checks all city points for 360 valid months. For per-city acquisition, run the batch with `--download-era5`.

If an ERA5-Land cell is masked for the entire baseline, run the batch with `--nearest-valid-era5` to use the nearest cell with all 360 months within 0.3° of the city in both axes. The report records the masked cell, replacement cell, and distance from the city. This option keeps the model grid selection tied to the original city coordinates.

## Regenerate the Excel workbook

From the repository root in PowerShell, use the completed batch report at `data/processed/city_batch/batch_report.json` and the ERA5-Land NetCDF files referenced by it. The export uses the existing projections and computes annual baseline temperatures from the selected historical grid cells. It makes no network requests.

```powershell
# One-time installation into the project environment
.\.venv\Scripts\python.exe -m pip install "openpyxl>=3.1,<4"

# Generate and verify the workbook
.\.venv\Scripts\python.exe export_climate_workbook.py
```

The script writes `output/india_climate_projections_2027_2076.xlsx` with **Annual Projections**, **Warming by City**, and **Methodology**. It reopens the workbook in Python and checks the sheet names, filters, frozen headers, numeric temperature cells, 2,500 annual records, 50 city summaries, and Pune's **+2.80 °C** mean warming and **27.00 °C** mean projected temperature for 2057–2076. Close the workbook in Excel before regenerating it.

## Run the API locally

Clone the repository with a GitHub account that has access, then open a terminal in the project root. The commands below use Windows PowerShell.

```powershell
git clone https://github.com/riteshd7/pune-climate-explorer.git
cd pune-climate-explorer
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The current API reads its PostgreSQL connection string from `DATABASE_URL`. Supply a URL for the local database you restored or for your Neon database. In PowerShell, enter the connection string at the prompt so it stays out of your command history:

```powershell
$dbUrl = Read-Host 'Database connection URL' -AsSecureString
$env:DATABASE_URL = ([System.Net.NetworkCredential]::new('', $dbUrl)).Password
.\.venv\Scripts\python.exe -m uvicorn api:app --reload --port 8000
```

Use a raw `postgresql://...` URL. For local PostgreSQL, use the port and database name configured on your machine. For Neon, copy the connection URL with its SSL parameters. Keep credentials out of Git.

Open [the local annual endpoint](http://127.0.0.1:8000/api/projections/annual). The FastAPI route in `api.py` connects with Psycopg, reads the annual view, and returns JSON with these fields:

| Field | Contents |
|---|---|
| `model`, `scenario`, `baseline_period` | Context for interpreting the series |
| `annual_projections` | Annual records with `year`, `projected_temperature_c`, and `change_from_baseline_c` |
| `late_period_summary` | `start_year`, `end_year`, `years_in_average`, `mean_projected_c`, and `mean_change_c` |

## Run the React dashboard locally

Keep the API running. Open a second terminal at the repository root and run:

```powershell
cd frontend
npm ci
npm run dev
```

Use `npm install` if the checkout has no npm lockfile. Open the **Local** address printed by Vite. With no `VITE_API_BASE_URL`, the React request uses the relative path `/api/projections/annual`. The local Vite server needs to proxy that path to `http://127.0.0.1:8000`; check the existing Vite configuration if the chart doesn't load.

In `frontend/src/App.jsx`, the dashboard fetches the annual endpoint, checks the HTTP status, and stores the parsed JSON in React state. The chart reads the annual series and the card reads the late-period summary. The dashboard displays an error if the request fails.

## Deploy it

### 1. Host PostgreSQL on Neon

Create a Neon project with PostgreSQL 19 and an empty target database. Open **Connect**, turn off connection pooling for the restore, and use the direct host and role. Run the matching PostgreSQL 19 `pg_restore` against the Neon database with SSL and use the database password when prompted. For example, after substituting your actual host, role, path, and database name:

```powershell
& 'C:\Program Files\PostgreSQL\19\bin\pg_restore.exe' --dbname="host=YOUR_NEON_HOST port=5432 dbname=neondb user=YOUR_NEON_ROLE sslmode=require" --password --no-owner --no-privileges --single-transaction "C:\path\to\pune_climate.backup"
```

Run the annual row-count query in Neon's SQL Editor and check for 50 results in the count.

### 2. Deploy FastAPI as a Render Web Service

Connect the GitHub repository and choose the `main` branch. Use the repository root and the Python runtime.

| Setting | Value |
|---|---|
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn api:app --host 0.0.0.0 --port $PORT` |
| Environment variable | `DATABASE_URL` set to the Neon connection URL |

Once the service is live, append `/api/projections/annual` to its public URL and confirm it returns JSON.

### 3. Deploy React as a Render Static Site

Create a second Render service using **Static Site** and connect the same repository.

| Setting | Value |
|---|---|
| Branch | `main` |
| Root Directory | `frontend` |
| Build command | `npm ci && npm run build` with a committed npm lockfile |
| Publish directory | `dist` |
| Environment variable | `VITE_API_BASE_URL` set to the public API base URL, with no trailing slash |

Rebuild the Static Site after changing this variable. Vite inserts the value into the frontend at build time. Use only the public API address in this setting.

### 4. Allow the frontend origin in FastAPI

The dashboard and API use separate addresses. In `api.py`, add the public frontend origin to FastAPI's `CORSMiddleware`. For this deployment, the configuration allows the dashboard's origin to read GET responses:

```python
from fastapi.middleware.cors import CORSMiddleware

# Add this after creating the FastAPI app.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://pune-climate-explorer-2.onrender.com"],
    allow_methods=["GET"],
)
```

Use your own frontend origin for a new deployment. Commit the change, redeploy the API, and refresh the dashboard.

## Verify the finished project

- The Neon annual view returns 50 rows.
- The public API returns HTTP 200 and JSON with projections for 2027–2076.
- The public dashboard renders the annual chart and the **+2.80 °C** summary card for 2057–2076.
- If the endpoint opens directly but the dashboard says **Failed to fetch**, inspect the browser Console for a CORS error and check that the API allows the frontend's exact origin.
- If the API returns HTTP 500, inspect the API logs for the underlying exception. Check that `DATABASE_URL` exists on the API service and points to the restored database.
