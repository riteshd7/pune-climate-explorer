CREATE OR REPLACE VIEW pune_monthly_projection AS
WITH era5_baseline AS (
    SELECT
        EXTRACT(MONTH FROM month_start) AS month_number,
        AVG(temperature_c) AS baseline_c
    FROM historical_monthly
    WHERE month_start >= DATE '1991-01-01'
      AND month_start < DATE '2021-01-01'
    GROUP BY EXTRACT(MONTH FROM month_start)
    HAVING COUNT(*) = 30
),
model_baseline AS (
    SELECT
        EXTRACT(MONTH FROM month_start) AS month_number,
        AVG(temperature_c) AS baseline_c
    FROM climate_model_monthly
    WHERE model_name = 'ACCESS-CM2'
      AND (
          (scenario = 'historical'
           AND month_start >= DATE '1991-01-01'
           AND month_start < DATE '2015-01-01')
          OR
          (scenario = 'ssp245'
           AND month_start >= DATE '2015-01-01'
           AND month_start < DATE '2021-01-01')
      )
    GROUP BY EXTRACT(MONTH FROM month_start)
    HAVING COUNT(*) = 30
)
SELECT
    future.month_start,
    ROUND(era5.baseline_c, 2) AS era5_baseline_c,
    ROUND(model.baseline_c, 2) AS model_baseline_c,
    future.temperature_c AS model_2050_c,
    ROUND(future.temperature_c - model.baseline_c, 2) AS model_change_c,
    ROUND(
        era5.baseline_c + (future.temperature_c - model.baseline_c),
        2
    ) AS projected_pune_c
FROM climate_model_monthly AS future
JOIN model_baseline AS model
    ON model.month_number = EXTRACT(MONTH FROM future.month_start)
JOIN era5_baseline AS era5
    ON era5.month_number = EXTRACT(MONTH FROM future.month_start)
WHERE future.model_name = 'ACCESS-CM2'
  AND future.scenario = 'ssp245'
  AND future.month_start >= DATE '2027-01-01'
  AND future.month_start < DATE '2077-01-01';
  
SELECT *
FROM pune_monthly_projection
ORDER BY month_start;