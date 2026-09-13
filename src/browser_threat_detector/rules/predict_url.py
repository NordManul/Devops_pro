"""
Часть 1 (ML) — инференс: применение уже обученной модели к новому URL.

Запуск (из корня проекта):
    python src/browser_threat_detector/rules/predict_url.py "https://example.com"
"""

import sys
import pickle
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.features.url_features import extract_url_features
from browser_threat_detector.utils.io import load_config


def load_model(model_path: str):
    path = Path(model_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Модель не найдена: {model_path}\n"
            f"Сначала запусти train_url_classifier.py"
        )
    with open(path, "rb") as f:
        return pickle.load(f)


def predict_url(url: str, pipeline) -> dict:
    """
    Возвращает вердикт по одному URL: вероятность фишинга и метку.
    """
    features = extract_url_features(url)
    X = pd.DataFrame([features])

    proba = pipeline.predict_proba(X)[0][1]  # вероятность класса "phishing"
    label = "phishing" if proba >= 0.5 else "safe"

    return {
        "url": url,
        "label": label,
        "phishing_probability": round(float(proba), 4),
    }


def main():
    if len(sys.argv) < 2:
        print("Использование: python predict_url.py \"<url>\"")
        sys.exit(1)

    url = sys.argv[1]
    config = load_config()

    pipeline = load_model(config["paths"]["model_output"])
    result = predict_url(url, pipeline)

    print(f"URL: {result['url']}")
    print(f"Вердикт: {result['label']}")
    print(f"Вероятность фишинга: {result['phishing_probability']:.2%}")


if __name__ == "__main__":
    main()