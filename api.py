import os

import psycopg
from fastapi import FastAPI

app = FastAPI(title="Pune Climate Explorer")


@app.get("/api/projections/annual")
def annual_projections():
    with psycopg.connect(
        host="localhost",
        port=5433,
        dbname="pune_climate",
        user="postgres",
        password=os.environ["PUNE_DB_PASSWORD"],
    ) as connection:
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

    return {
        "model": "ACCESS-CM2",
        "scenario": "ssp245",
        "baseline_period": "1991–2020",
        "annual_projections": [
            {
                "year": year,
                "projected_temperature_c": float(temperature),
                "change_from_baseline_c": float(change),
            }
            for year, temperature, change in rows
        ],
    }