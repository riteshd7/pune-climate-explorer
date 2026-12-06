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

1. **Gather the inputs.** Obtain monthly historical temperatures for the 1991–2020 baseline and ACCESS-CM2 SSP2-4.5 monthly projections covering the required calibration and future periods. Use the original location selection, model run, variables, and units when reproducing the published chart.
2. **Prepare the data.** Select the Pune location or grid cell, normalize dates and temperature units, and check for duplicated or missing months. If an input uses Kelvin, convert it to Celsius by subtracting 273.15.
3. **Load PostgreSQL.** Create the tables using the project's schema and import the matching columns into `public.historical_monthly` and `public.climate_model_monthly`. Confirm coverage for both the baseline and future periods before calculating annual values.
4. **Create the SQL views in dependency order.** The project has a monthly calibration view, a monthly projection view, and the `public.pune_annual_projection` view. Use the project's SQL definitions for the actual calibration, unit handling, and aggregation. A general implementation would compare model and historical temperatures by calendar month over a shared reference period, apply the resulting corrections to the future months, and aggregate the adjusted values by year. The specific correction formula and month weighting affect the final values.
5. **Validate the outputs.** Check there is one annual value per year from 2027 through 2076 and that the 2057–2076 summary covers 20 years.

The annual temperature change is expressed as **projected annual temperature minus the historical baseline temperature**. The summary shows the mean projected temperature and mean change for the final 20 years. Exact raw-data reproduction requires the dataset identifiers, download settings, preprocessing steps, table schemas, and view definitions used for the published results.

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
