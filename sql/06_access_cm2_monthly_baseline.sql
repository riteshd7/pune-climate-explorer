SELECT
    EXTRACT(MONTH FROM month_start) AS month_number,
    COUNT(*) AS years_in_average,
    ROUND(AVG(temperature_c), 2) AS model_baseline_c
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
ORDER BY month_number;