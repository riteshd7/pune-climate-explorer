import os

import psycopg
from fastapi import FastAPI

app = FastAPI(title="Pune Climate Explorer")

def connect_db():
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        return psycopg.connect(database_url)

    return psycopg.connect(
        host="localhost",
        port=5433,
        dbname="pune_climate",
        user="postgres",
        password=os.environ["PUNE_DB_PASSWORD"],
    )

@app.get("/api/projections/annual")
def annual_projections():
    with connect_db() as connection:
        rows = connection.execute(
            """
            SELECT
                projection_year,
                ROUND(annual_projected_c, 2),
                ROUND(annual_change_c, 2)
            FROM pune_annual_projection
            ORDER BY projection_year
            """
        ).fetchall()
        summary_row = connection.execute(
            """
            SELECT
                COUNT(*) AS years_in_average,
                ROUND(AVG(annual_projected_c), 2) AS mean_projected_c,
                ROUND(AVG(annual_change_c), 2) AS mean_change_c
            FROM pune_annual_projection
            WHERE projection_year BETWEEN 2057 AND 2076
            HAVING COUNT(*) = 20
            """
        ).fetchone()

    summary = None
    if summary_row is not None:
        years, mean_temperature, mean_change = summary_row
        summary = {
            "start_year": 2057,
            "end_year": 2076,
            "years_in_average": years,
            "mean_projected_c": float(mean_temperature),
            "mean_change_c": float(mean_change),
        }

    return {
        "model": "ACCESS-CM2",
        "scenario": "ssp245",
        "baseline_period": "1991–2020",
        "late_period_summary": summary,
        "annual_projections": [
            {
                "year": year,
                "projected_temperature_c": float(temperature),
                "change_from_baseline_c": float(change),
            }
            for year, temperature, change in rows
        ],
    }