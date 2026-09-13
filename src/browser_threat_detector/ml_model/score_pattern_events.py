"""
Часть 2 (ML) — применение уже обученной Isolation Forest к текущим
поведенческим признакам, чтобы получить risk_score на каждое событие.

Запуск (из корня проекта):
    python src/browser_threat_detector/ml_model/score_pattern_events.py
"""

import sys
import pickle
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config
from browser_threat_detector.ml_model.train_pattern_model import FEATURE_COLUMNS


def load_model(model_path: str):
    path = Path(model_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Модель не найдена: {model_path}\n"
            f"Сначала запусти train_pattern_model.py"
        )
    with open(path, "rb") as f:
        return pickle.load(f)


def score_events(df: pd.DataFrame, model) -> pd.DataFrame:
    X = df[FEATURE_COLUMNS].fillna(-1)
    df = df.copy()
    df["risk_score"] = -model.score_samples(X)
    df["risk_percentile"] = df["risk_score"].rank(pct=True) * 100
    return df.sort_values("risk_score", ascending=False)


def main():
    config = load_config()

    features_path = Path(config["paths"]["processed_dir"]) / "pattern_features.csv"
    model_path = Path(config["paths"]["pattern_model_output"])
    output_path = Path(config["paths"]["processed_dir"]) / "pattern_scores.csv"

    print(f"Читаю признаки из: {features_path}")
    df = pd.read_csv(features_path)
    print(f"Загружено событий: {len(df)}")

    model = load_model(str(model_path))
    scored = score_events(df, model)

    print(f"\nТоп-15 самых рискованных событий (по мнению ML-модели):")
    print(scored.head(15)[["timestamp", "host", "url", "risk_score"]].to_string(index=False))

    scored.to_csv(output_path, index=False)
    print(f"\nВсе оценки сохранены в {output_path}")


if __name__ == "__main__":
    main()