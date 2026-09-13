"""
Часть 2 (ML) — обучение Isolation Forest на поведенческих признаках
трафика (pattern_features.csv) и сохранение модели для дальнейшего
использования.

Unsupervised: не нужны метки "атака/не атака" — модель сама строит
представление о "типичном" поведении и находит отклонения.

Запуск (из корня проекта):
    python src/browser_threat_detector/ml_model/train_pattern_model.py
"""

import sys
import pickle
from pathlib import Path

import pandas as pd
from sklearn.ensemble import IsolationForest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config


FEATURE_COLUMNS = [
    "burst_to_familiarity_ratio",
    "interval_mean_last_n",
    "interval_cv_last_n",
    "redirect_chain_length",
    "is_post",
    "is_new_host",
    "status_code",
    "security_headers_score",
    "is_http1_downgrade",
    "cors_risky",
    "cookie_insecurity_ratio",
    "is_mixed_content",
]


def load_features(path: str) -> pd.DataFrame:
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(
            f"Файл признаков не найден: {path}\n"
            f"Сначала запусти pattern_features.py, чтобы собрать признаки "
            f"из proxy_log.jsonl."
        )
    return pd.read_csv(file_path)


def train_isolation_forest(df: pd.DataFrame, config: dict):
    """
    Обучает Isolation Forest на числовых поведенческих признаках.
    NaN (например, когда ещё недостаточно наблюдений для регулярности)
    заполняются -1 — отдельным "нейтральным" значением, а не средним,
    чтобы модель не путала "нет данных" с "типичное значение".
    """
    missing_cols = [c for c in FEATURE_COLUMNS if c not in df.columns]
    if missing_cols:
        raise ValueError(
            f"В файле признаков отсутствуют ожидаемые колонки: {missing_cols}. "
            f"Похоже, pattern_features.py устарел — пересобери признаки."
        )

    X = df[FEATURE_COLUMNS].fillna(-1)

    contamination = config.get("pattern_model", {}).get("contamination", 0.1)
    random_state = config["model"]["random_state"]

    model = IsolationForest(
        contamination=contamination,
        random_state=random_state,
        n_estimators=200,
    )
    model.fit(X)

    return model


def summarize(df: pd.DataFrame, model) -> None:
    X = df[FEATURE_COLUMNS].fillna(-1)
    risk_scores = -model.score_samples(X)

    df = df.copy()
    df["risk_score"] = risk_scores

    print(f"\nВсего событий: {len(df)}")
    print(f"\nТоп-10 самых рискованных событий:")
    top10 = df.nlargest(10, "risk_score")[["timestamp", "host", "risk_score"]]
    print(top10.to_string(index=False))


def main():
    config = load_config()

    features_path = Path(config["paths"]["processed_dir"]) / "pattern_features.csv"
    output_path = Path(config["paths"]["pattern_model_output"])

    print(f"Читаю признаки из: {features_path}")
    df = load_features(str(features_path))
    print(f"Загружено событий: {len(df)}")

    model = train_isolation_forest(df, config)

    summarize(df, model)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as f:
        pickle.dump(model, f)

    print(f"\nМодель сохранена в {output_path}")


if __name__ == "__main__":
    main()