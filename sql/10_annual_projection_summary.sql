CREATE OR REPLACE VIEW pune_annual_projection AS
WITH monthly AS (
    SELECT
        EXTRACT(YEAR FROM month_start)::int AS projection_year,
        projected_pune_c,
        model_change_c,
        (month_start + INTERVAL '1 month')::date - month_start AS days_in_month
    FROM pune_monthly_projection
)
SELECT
    projection_year,
    SUM(projected_pune_c * days_in_month) / SUM(days_in_month)
        AS annual_projected_c,
    SUM(model_change_c * days_in_month) / SUM(days_in_month)
        AS annual_change_c
FROM monthly
GROUP BY projection_year
HAVING COUNT(*) = 12;

SELECT
    projection_year,
    ROUND(annual_projected_c, 2) AS annual_projected_c,
    ROUND(annual_change_c, 2) AS annual_change_c
FROM pune_annual_projection
ORDER BY projection_year;

SELECT
    COUNT(*) AS years_in_average,
    ROUND(AVG(annual_projected_c), 2) AS mean_projected_c,
    ROUND(AVG(annual_change_c), 2) AS mean_change_c
FROM pune_annual_projection
WHERE projection_year BETWEEN 2057 AND 2076;