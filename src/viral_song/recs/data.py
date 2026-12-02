"""Данные рекомендаций: сырая выгрузка, очищенный слой и его схема pandera.

  uv run python -m viral_song.recs.data      шаг validate: чистка, проверка, отчёт в MLflow; при нарушениях код выхода 1
"""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import mlflow
import pandas as pd
import pandera.pandas as pa

RAW_PATH = Path(os.getenv("RECS_DATA_PATH", "datasets/movielens_100k.parquet"))
EXPERIMENT = os.getenv("RECS_EXPERIMENT", "recs")

# правила для каждой строки: их можно проверить и на маленьком образце в CI
ROWS = pa.DataFrameSchema(
    {
        "user_id": pa.Column(int, pa.Check.greater_than(0)),
        "item_id": pa.Column(int, pa.Check.greater_than(0)),
        "rating": pa.Column(int, pa.Check.in_range(1, 5)),
        "datetime": pa.Column("datetime64[ns]", pa.Check.greater_than(pd.Timestamp("1970-01-01")))
    },
    strict=True, 
)

# правила для выгрузки целиком: объём и распределение, на образце не проверить
EXPORT = pa.DataFrameSchema(
    ROWS.columns,
    checks=[
        pa.Check(lambda df: len(df) >= 100_000, error="меньше 100 тысяч строк: выгрузка неполная"),
        pa.Check(lambda df: df["user_id"].nunique() >= 900, error="меньше 900 клиентов"),
    ],
    strict=True,
)


def file_md5(path: Path) -> str:
    """Тот же md5, что DVC пишет в .dvc-файл: по нему видно, на какой версии данных обучена модель."""
    return hashlib.md5(path.read_bytes()).hexdigest()


def load_raw(path: Path = RAW_PATH) -> pd.DataFrame:
    return pd.read_parquet(path)


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.dropna(subset=["user_id"])
    df = df.drop_duplicates(subset=["user_id", "item_id"])
    df['user_id'] = df['user_id'].astype('int64')
    df['item_id'] = df['item_id'].astype('int64')
    df['rating'] = df['rating'].astype('int64')
    df['datetime'] = pd.to_datetime(df['timestamp'], unit='s')
    return df[['user_id', 'item_id', 'rating', 'datetime']].reset_index(drop=True)


def load_clean(path: Path = RAW_PATH) -> pd.DataFrame:
    return EXPORT.validate(clean(load_raw(path)), lazy=True)


def main() -> int:
    raw = load_raw()
    df = clean(raw)
    md5 = file_md5(RAW_PATH)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name="validate"):
        mlflow.log_params({"step": "validate", "data": str(RAW_PATH), "data_md5": md5})
        mlflow.log_metrics({"raw_rows": len(raw), "clean_rows": len(df)})
        try:
            EXPORT.validate(df, lazy=True)
        except pa.errors.SchemaErrors as e:
            fc = e.failure_cases
            summary = fc.groupby(["column", "check"], dropna=False).size().rename("cases").reset_index()
            with tempfile.TemporaryDirectory() as tmp:
                fc.head(1000).to_csv(Path(tmp) / "failure_cases.csv", index=False)
                mlflow.log_artifact(str(Path(tmp) / "failure_cases.csv"))
            mlflow.log_metric("failed_checks", len(summary))
            mlflow.set_tag("valid", "false")
            print("данные не прошли проверку, отчёт failure_cases.csv в MLflow:")
            print(summary.to_string(index=False))
            return 1
        mlflow.set_tag("valid", "true")
        mlflow.log_metrics({"users": df["user_id"].nunique(), "items": df["item_id"].nunique()})
    result = {"valid": True, "data_md5": md5, "clean_rows": len(df), "users": int(df["user_id"].nunique()),
              "items": int(df["item_id"].nunique()), "last_date": str(df["datetime"].max())}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())