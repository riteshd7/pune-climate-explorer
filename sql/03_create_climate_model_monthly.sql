CREATE TABLE IF NOT EXISTS climate_model_monthly (
    model_name TEXT NOT NULL,
    scenario TEXT NOT NULL,
    month_start DATE NOT NULL,
    temperature_c NUMERIC(5, 2) NOT NULL,
    PRIMARY KEY (model_name, scenario, month_start)
);