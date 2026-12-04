CREATE OR REPLACE VIEW pune_calibration_monthly AS
SELECT
    model.month_start,
    EXTRACT(MONTH FROM model.month_start)::int AS month_number,
    model.temperature_c AS model_temperature_c,
    era5.temperature_c AS era5_temperature_c,
    CASE
        WHEN model.month_start < DATE '2006-01-01' THEN 'train'
        ELSE 'test'
    END AS data_split
FROM climate_model_monthly AS model
JOIN historical_monthly AS era5
    ON era5.month_start = model.month_start
WHERE model.model_name = 'ACCESS-CM2'
  AND model.scenario = 'historical'
  AND model.month_start >= DATE '1991-01-01'
  AND model.month_start < DATE '2015-01-01';

SELECT
    data_split,
    COUNT(*) AS months,
    MIN(month_start) AS first_month,
    MAX(month_start) AS last_month
FROM pune_calibration_monthly
GROUP BY data_split
ORDER BY MIN(month_start);