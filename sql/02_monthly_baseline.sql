SELECT
    EXTRACT(MONTH FROM month_start) AS month_number,
    COUNT(*) AS years_in_average,
    ROUND(AVG(temperature_c), 2) AS baseline_c
FROM historical_monthly
WHERE month_start >= DATE '1991-01-01'
  AND month_start < DATE '2021-01-01'
GROUP BY EXTRACT(MONTH FROM month_start)
ORDER BY month_number;

