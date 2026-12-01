"""Скачать MovieLens 100K и сохранить сырую выгрузку как есть: datasets/movielens_100k.parquet.

Данные: Harper, F. M., & Konstan, J. A. (2015). The MovieLens Datasets: History and Context.
GroupLens Research. https://grouplens.org/datasets/movielens/100k/
Содержит 100 000 оценок фильмов от 943 пользователей.

  uv run --with pyarrow python scripts/get_movielens_100k.py

Сырой слой ничем не чистится. Чистка и проверка живут в следующем слое.
"""

import io
import ssl
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

URL = "https://files.grouplens.org/datasets/movielens/ml-100k.zip"
OUT = Path("datasets/movielens_100k.parquet")

print("Скачиваем архив...")
# Скачиваем архив в память
context = ssl._create_unverified_context()
response = urllib.request.urlopen(URL, timeout=120, context=context)
raw_zip = zipfile.ZipFile(io.BytesIO(response.read()))

# В архиве лежит папка ml-100k, внутри которой файл u.data
# u.data — это TSV файл без заголовков (user_id, item_id, rating, timestamp)
print("Читаем файл u.data (взаимодействия пользователей)...")
with raw_zip.open("ml-100k/u.data") as f:
    df = pd.read_csv(
        f,
        sep="\t",
        header=None,
        names=["user_id", "item_id", "rating", "timestamp"],
        dtype={"user_id": int, "item_id": int, "rating": float, "timestamp": int}
    )

OUT.parent.mkdir(exist_ok=True)
df.to_parquet(OUT, index=False)

print(f"{OUT}: {len(df)} строк, {OUT.stat().st_size / 1e6:.1f} МБ")
print(f"Уникальных пользователей: {df.user_id.nunique()}")
print(f"Уникальных фильмов: {df.item_id.nunique()}")