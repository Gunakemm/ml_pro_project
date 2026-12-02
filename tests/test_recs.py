"""Рекомендации без данных и без базы: в CI датасета нет, он в DVC. Схема проверяется на маленьком образце."""
import pandas as pd
import pandera.pandas as pa
import pytest

from viral_song import db
from viral_song.recs.data import EXPORT, ROWS, clean
from viral_song.recs.metrics import ranking_metrics


@pytest.fixture()
def raw():
    """Пять строк сырой выгрузки MovieLens: обычная оценка, дубликат пары, пропуск в user_id."""
    return pd.DataFrame({
        "user_id": [1, 1, 2, 3, None],
        "item_id": [10, 10, 20, 30, 40], # Пара (1, 10) задублирована
        "rating": [5, 4, 3, 2, 1],
        "timestamp": [874965758, 874965800, 874965900, 874966000, 874966100]
    })


def test_clean_keeps_valid_interactions(raw):
    """Проверяем, что clean удаляет NaN в user_id и дубликаты пар (user_id, item_id)."""
    df = clean(raw)
    assert len(df) == 3
    assert df["user_id"].tolist() == [1, 2, 3]
    assert df["item_id"].tolist() == [10, 20, 30]
    assert df["rating"].tolist() == [5, 3, 2]

    assert df["user_id"].dtype == "int64"
    assert df["item_id"].dtype == "int64"
    assert df["rating"].dtype == "int64"

    ROWS.validate(df)


def test_invalid_rating_is_caught(raw):
    """Проверяем, что Pandera ловит рейтинг вне диапазона [1, 5]."""
    bad = clean(raw).copy()
    bad.loc[0, "rating"] = 6
    
    with pytest.raises(pa.errors.SchemaErrors) as e:
        ROWS.validate(bad, lazy=True)
    
    assert set(e.value.failure_cases["column"]) == {"rating"}


def test_small_export_is_rejected(raw):
    """Проверяем, что маленькая выгрузка не проходит проверку EXPORT (нужно >= 100k строк)."""
    with pytest.raises(pa.errors.SchemaErrors) as e:
        EXPORT.validate(clean(raw), lazy=True)
    
    assert "меньше 100 тысяч строк: выгрузка неполная" in set(e.value.failure_cases["check"])


def test_metrics_lecture_example():
    """Пример из лекции 4.3: список A..E, потом куплены B, D и F."""
    m = ranking_metrics({0: ["A", "B", "C", "D", "E"]}, {0: {"B", "D", "F"}}, k=5, n_items=10)
    assert m["precision"] == pytest.approx(0.40)
    assert m["recall"] == pytest.approx(2 / 3)
    assert m["hitrate"] == 1
    assert m["ndcg"] == pytest.approx(0.4982, abs=1e-3)


def test_recommend_known_user(client, monkeypatch):
    """Проверяем, что для известного пользователя возвращается 200 OK и список рекомендаций."""
    monkeypatch.setattr(db, "fetch_recommendations", lambda uid, k: ([22423] * k, "als", "recs-v2"))
    r = client.get("/v1/recommend/1?k=3")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "als" 
    assert len(body["items"]) == 3 
    assert body["model_version"] == "recs-v2"


def test_recommend_not_published_is_503(client, monkeypatch):
    """Если для юзера нет рекомендаций в базе, сервис должен вернуть 503."""
    monkeypatch.setattr(db, "fetch_recommendations", lambda uid, k: None)
    assert client.get("/v1/recommend/1").status_code == 503


def test_recommend_k_out_of_range_is_422(client):
    """Проверяем валидацию параметра k (например, если k > 10)."""
    assert client.get("/v1/recommend/1?k=50").status_code == 422