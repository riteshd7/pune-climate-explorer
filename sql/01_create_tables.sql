CREATE TABLE IF NOT EXISTS public.historical_monthly (
    month_start date NOT NULL,
    temperature_c numeric(5, 2) NOT NULL,
    CONSTRAINT historical_monthly_pkey PRIMARY KEY (month_start)
);