"""
Интерактивный ручной тест Слоя 1 — вводишь ссылку, получаешь вердикт.

НЕ является pytest-тестом (нет автоматических assert) — предназначен
для ручной демонстрации и проверки модели вживую, отсюда и название
без префикса test_ (иначе pytest попытается запустить его сам и
зависнет в ожидании ввода с клавиатуры).

Запуск (из корня проекта):
    python tests/interactive_layer1_test.py

Введи 'exit' или 'quit' для выхода.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "model.pkl"

EXIT_COMMANDS = {"exit", "quit", "q", "выход"}


def load_model():
    import pickle

    if not MODEL_PATH.exists():
        print(f"Модель не найдена: {MODEL_PATH}")
        print(
            "Сначала запусти: python src/browser_threat_detector/rules/train_url_classifier.py"
        )
        sys.exit(1)

    with open(MODEL_PATH, "rb") as f:
        return pickle.load(f)


def classify(url: str, pipeline) -> dict:
    import pandas as pd

    from browser_threat_detector.features.url_features import extract_url_features

    features = extract_url_features(url)
    X = pd.DataFrame([features])
    proba = pipeline.predict_proba(X)[0][1]

    return {
        "phishing_probability": float(proba),
        "verdict": "ФИШИНГ" if proba >= 0.5 else "БЕЗОПАСНО",
    }


def print_result(url: str, result: dict) -> None:
    proba = result["phishing_probability"]
    verdict = result["verdict"]

    bar_length = 30
    filled = int(bar_length * proba)
    bar = "#" * filled + "-" * (bar_length - filled)

    print()
    print(f"  URL: {url}")
    print(f"  [{bar}] {proba:.0%}")
    print(f"  Вердикт: {verdict}")
    print()


def main():
    print("=" * 60)
    print("  Интерактивный тест Слоя 1 — классификатор URL")
    print("=" * 60)
    print("Введи ссылку для проверки. 'exit' — для выхода.\n")

    pipeline = load_model()
    print("Модель загружена.\n")

    while True:
        try:
            url = input("Ссылка > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nОстановлено.")
            break

        if not url:
            continue

        if url.lower() in EXIT_COMMANDS:
            print("Остановлено.")
            break

        try:
            result = classify(url, pipeline)
            print_result(url, result)
        except Exception as e:
            print(f"Ошибка обработки ссылки: {e}\n")


if __name__ == "__main__":
    main()
