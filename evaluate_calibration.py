from getpass import getpass

import pandas as pd
import psycopg
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


def main():
    password = getpass("PostgreSQL password for postgres: ")

    with psycopg.connect(
        host="localhost",
        port=5433,
        dbname="pune_climate",
        user="postgres",
        password=password,
    ) as connection:
        rows = connection.execute(
            """
            SELECT month_number,
                   model_temperature_c::double precision,
                   era5_temperature_c::double precision,
                   data_split
            FROM pune_calibration_monthly
            ORDER BY month_start
            """
        ).fetchall()

    data = pd.DataFrame(
        rows,
        columns=[
            "month_number",
            "model_temperature_c",
            "era5_temperature_c",
            "data_split",
        ],
    )

    train = data.loc[data["data_split"] == "train"].copy()
    test = data.loc[data["data_split"] == "test"].copy()
    if len(train) != 180 or len(test) != 108:
        raise ValueError(f"Expected 180 train and 108 test rows. Got {len(train)} and {len(test)}.")

    train["offset_c"] = train["era5_temperature_c"] - train["model_temperature_c"]
    monthly_offsets = train.groupby("month_number")["offset_c"].mean()
    corrected = test["model_temperature_c"] + test["month_number"].map(monthly_offsets)

    features = ["model_temperature_c", "month_number"]
    preprocessing = ColumnTransformer(
        [
            ("temperature", StandardScaler(), ["model_temperature_c"]),
            ("month", OneHotEncoder(), ["month_number"]),
        ]
    )
    ridge = make_pipeline(preprocessing, Ridge(alpha=1.0))
    ridge.fit(train[features], train["era5_temperature_c"])

    monthly_era5_mean = train.groupby("month_number")["era5_temperature_c"].mean()
    month_only = test["month_number"].map(monthly_era5_mean)

    actual = test["era5_temperature_c"]
    predictions = {
        "Raw ACCESS-CM2": test["model_temperature_c"],
        "Monthly bias correction": corrected,
        "Ridge regression": ridge.predict(test[features]),
        "ERA5 month-only average": month_only,
    }

    print(f"\nTraining months: {len(train)} | Test months: {len(test)}")
    print("Mean absolute error on the 2006–2014 test period")
    for method, predicted in predictions.items():
        error = mean_absolute_error(actual, predicted)
        print(f"{method:<25} {error:.3f} °C")

    errors = pd.DataFrame({
        method: predicted - actual
        for method, predicted in predictions.items()
    })
    monthly_bias = errors.groupby(test["month_number"]).mean()

    print("\nMean signed error by calendar month (°C)")
    print(monthly_bias.round(2).to_string())

    warmer = test[features].copy()
    warmer["model_temperature_c"] += 1.0
    ridge_response = ridge.predict(warmer) - predictions["Ridge regression"]

    print("\nResponse to adding 1.0 °C to the model input")
    print("Monthly bias correction: 1.000 °C")
    print(f"Ridge regression:        {ridge_response.mean():.3f} °C")

if __name__ == "__main__":
    main()