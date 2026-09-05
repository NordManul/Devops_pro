"""
Часть 1 (ML) — обучение классификатора URL на публичном датасете
PhiUSIIL Phishing URL Dataset (UCI ML Repository, id=967).

134,850 легитимных + 100,945 фишинговых URL. Используем ТОЛЬКО колонки
'URL' и 'label' из датасета — остальные его 40+ готовых признаков
намеренно не берём, потому что многие из них извлечены из содержимого
веб-страницы (HasFavicon, IsResponsive, LineOfCode и т.п.), а нам
нужно уметь классифицировать URL из live-трафика, не скачивая заново
всю страницу. Вместо этого считаем признаки СВОИМ кодом (url_features.py)
— тем же самым, что потом применяется и к proxy_log.jsonl.

Требует интернет-доступа при первом запуске (скачивание датасета).

Запуск (из корня проекта):
    python src/browser_threat_detector/rules/train_url_classifier.py
"""

import sys
import pickle
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    classification_report, roc_auc_score, confusion_matrix,
)
from sklearn.preprocessing import OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.features.url_features import extract_url_features
from browser_threat_detector.utils.io import load_config


def load_phiusiil_dataset(config: dict) -> pd.DataFrame:
    """
    Загружает датасет PhiUSIIL. Приоритет — локальный CSV-файл (путь
    в config.yaml, paths.external_dataset), который ты скачиваешь один
    раз вручную с Kaggle через браузер. Это надёжнее, чем полагаться на
    единственный API (archive.ics.uci.edu на момент написания этого кода
    отдаёт истекший SSL-сертификат — известная проблема на их стороне,
    не чинится на нашей).

    Как получить файл (нужно один раз, вручную, через браузер):
      1. Открой https://www.kaggle.com/datasets/ndarvind/phiusiil-phishing-url-dataset
         (или любое из других зеркал того же датасета на Kaggle)
      2. Нажми "Download" (нужен бесплатный аккаунт Kaggle)
      3. Распакуй архив, найди PhiUSIIL_Phishing_URL_Dataset.csv
      4. Положи файл по пути из config.yaml (paths.external_dataset),
         по умолчанию: data/external/malicious_urls.csv
    """
    local_path = Path(config["paths"]["external_dataset"])

    if local_path.exists():
        print(f"Читаю датасет из локального файла: {local_path}")
        df = pd.read_csv(local_path)

        # В разных зеркалах на Kaggle колонки могут называться чуть
        # по-разному регистром — приводим к единому виду
        columns_lower = {c.lower(): c for c in df.columns}
        url_col = columns_lower.get("url")
        label_col = columns_lower.get("label")

        if url_col is None or label_col is None:
            raise ValueError(
                f"В файле {local_path} не найдены колонки 'URL' и/или 'label'. "
                f"Реальные колонки: {list(df.columns)[:10]}... "
                f"Проверь, что скачал правильный файл."
            )

        # ВАЖНО: в оригинальном датасете PhiUSIIL метка перевёрнута
        # относительно привычной логики — label=1 означает ЛЕГИТИМНЫЙ
        # URL, а label=0 означает ФИШИНГ (см. официальное описание
        # датасета на Kaggle/UCI). Весь остальной наш код (train_model,
        # predict_url) считает наоборот: 1 = phishing, 0 = safe.
        # Инвертируем здесь один раз, чтобы не путать логику дальше.
        raw_label = df[label_col]
        corrected_label = 1 - raw_label

        return pd.DataFrame({
            "url": df[url_col],
            "label": corrected_label,
        })

    # --- Резервный вариант: попробовать ucimlrepo (может не сработать,
    # если у archive.ics.uci.edu всё ещё истёкший сертификат) ---
    print(f"Локальный файл {local_path} не найден. Пробую скачать через ucimlrepo...")
    try:
        from ucimlrepo import fetch_ucirepo
        dataset = fetch_ucirepo(id=967)
        X = dataset.data.features
        y = dataset.data.targets
        # Та же инверсия метки, что и для локального CSV (см. комментарий выше)
        raw_label = y.iloc[:, 0]
        corrected_label = 1 - raw_label
        return pd.DataFrame({"url": X["URL"], "label": corrected_label})
    except Exception as e:
        raise FileNotFoundError(
            f"Не удалось получить датасет ни локально, ни через ucimlrepo ({e}).\n\n"
            f"Скачай датасет вручную:\n"
            f"  1. https://www.kaggle.com/datasets/ndarvind/phiusiil-phishing-url-dataset\n"
            f"  2. Нажми Download (нужен бесплатный аккаунт Kaggle)\n"
            f"  3. Положи CSV-файл в: {local_path}\n"
        )


def build_feature_matrix(urls: list) -> pd.DataFrame:
    """Прогоняет список URL через extract_url_features, собирает DataFrame."""
    rows = [extract_url_features(url) for url in urls]
    return pd.DataFrame(rows)


def train_model(df: pd.DataFrame, config: dict):
    """
    Обучает Random Forest на лексических признаках URL.
    Возвращает обученный pipeline (препроцессинг + модель) и метрики.
    """
    print("Извлекаю признаки из URL...")
    feature_df = build_feature_matrix(df["url"].tolist())
    feature_df["label"] = df["label"].values

    numeric_cols = [c for c in feature_df.columns if c not in ("label", "tld")]
    categorical_cols = ["tld"]

    X = feature_df[numeric_cols + categorical_cols]
    y = feature_df["label"]

    test_size = config["model"]["test_size"]
    random_state = config["model"]["random_state"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_state, stratify=y
    )

    # TLD — категориальный признак с большим числом значений, кодируем
    # через OneHotEncoder с игнорированием неизвестных на инференсе
    preprocessor = ColumnTransformer(
        transformers=[
            ("tld_encoded", OneHotEncoder(handle_unknown="ignore"), categorical_cols),
        ],
        remainder="passthrough",  # числовые признаки пропускаем как есть
    )

    model = RandomForestClassifier(
        n_estimators=200,
        max_depth=20,
        random_state=random_state,
        n_jobs=-1,
        class_weight="balanced",
    )

    pipeline = Pipeline([
        ("preprocessor", preprocessor),
        ("classifier", model),
    ])

    print(f"Обучаю модель на {len(X_train)} примерах...")
    pipeline.fit(X_train, y_train)

    print(f"Оцениваю на {len(X_test)} тестовых примерах...")
    y_pred = pipeline.predict(X_test)
    y_proba = pipeline.predict_proba(X_test)[:, 1]

    print("\n" + "=" * 60)
    print("МЕТРИКИ КАЧЕСТВА")
    print("=" * 60)
    print(classification_report(y_test, y_pred, target_names=["safe", "phishing"]))
    print(f"ROC-AUC: {roc_auc_score(y_test, y_proba):.4f}")

    tn, fp, fn, tp = confusion_matrix(y_test, y_pred).ravel()
    print(f"\nConfusion matrix:")
    print(f"  True Negative (правильно safe):     {tn}")
    print(f"  False Positive (safe принят за атаку): {fp}  <- это то, что раздражает пользователя")
    print(f"  False Negative (атака пропущена):      {fn}  <- это самое опасное")
    print(f"  True Positive (правильно phishing):  {tp}")
    print(f"\nFalse Positive Rate: {fp / (fp + tn):.4f}")

    return pipeline


def main():
    config = load_config()

    df = load_phiusiil_dataset(config)
    print(f"Загружено URL: {len(df)}")
    print(f"  Фишинг: {(df['label'] == 1).sum()}")
    print(f"  Легитимных: {(df['label'] == 0).sum()}")

    pipeline = train_model(df, config)

    output_path = Path(config["paths"]["model_output"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as f:
        pickle.dump(pipeline, f)

    print(f"\nМодель сохранена в {output_path}")


if __name__ == "__main__":
    main()