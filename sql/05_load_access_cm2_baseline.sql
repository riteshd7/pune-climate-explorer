BEGIN;

CREATE TEMP TABLE model_baseline (
    LIKE climate_model_monthly INCLUDING CONSTRAINTS
) ON COMMIT DROP;

\copy model_baseline (model_name, scenario, month_start, temperature_c) FROM 'data/processed/access_cm2_baseline_1991_2020.csv' WITH (FORMAT csv, HEADER true)

INSERT INTO climate_model_monthly (
    model_name, scenario, month_start, temperature_c
)
SELECT model_name, scenario, month_start, temperature_c
FROM model_baseline
ON CONFLICT (model_name, scenario, month_start) DO UPDATE
SET temperature_c = EXCLUDED.temperature_c;

COMMIT;
