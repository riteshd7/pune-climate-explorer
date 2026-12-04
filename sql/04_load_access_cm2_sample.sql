BEGIN;

CREATE TEMP TABLE model_sample (
    month_start DATE PRIMARY KEY,
    temperature_c NUMERIC(5, 2) NOT NULL
) ON COMMIT DROP;

\copy model_sample (month_start, temperature_c) FROM 'data/processed/nasa_access_cm2_ssp245_2050_monthly.csv' WITH (FORMAT csv, HEADER true)

INSERT INTO climate_model_monthly (model_name, scenario, month_start, temperature_c)
SELECT 'ACCESS-CM2', 'ssp245', month_start, temperature_c
FROM model_sample
ON CONFLICT (model_name, scenario, month_start) DO UPDATE
SET temperature_c = EXCLUDED.temperature_c;

COMMIT;