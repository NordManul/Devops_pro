"""
Аугментация обучающего датасета Слоя 1 — компенсация диагностированного
смещения PhiUSIIL.

ПРОБЛЕМА (установлена диагностикой на реальных данных): модель, обученная
только на PhiUSIIL, уверенно классифицирует известные глобальные бренды
(github.com, wikipedia.org, vk.com, google.com) как фишинг (64-99%),
при этом корректно работает на случайной выборке ИЗ СВОИХ ЖЕ обучающих
легитимных примеров (12-22%, все верно). Вывод: не баг пайплайна, а
реальное смещение состава датасета — атаки на известные бренды в PhiUSIIL
многочисленнее, чем сами оригиналы этих брендов, и модель выучила
ассоциацию "похоже на известный бренд" ≈ "вероятно, имитация".

РЕШЕНИЕ: добавляем в обучающую выборку реальные, TLS-верифицированные
легитимные домены — тот самый список доверенных организаций, который
уже собран через Wikidata для Слоя 3 (data/external/trusted_organizations.json).
Каждый домен размножается (oversampling), иначе ~1000 примеров
статистически растворятся среди 235 тысяч существующих и не повлияют
на решающую границу модели.
"""

import json
from pathlib import Path

import pandas as pd


# Больший вес доверенных доменов меняет баланс ложных тревог и пропусков.
# Порог и вес нужно сверять на отложенной выборке исходного датасета.
DEFAULT_OVERSAMPLE_FACTOR = 2

# Разные длины и структуры путей для примеров на доверенных доменах.
GENERIC_PATH_VARIANTS = [
    "/",
    "/about",
    "/help",
    "/wiki/Article_Name",
    "/blog/2024/09/15/some-article-title-here",
    "/docs/api/v2/reference/authentication",
    "/search?q=machine+learning+tutorial&category=education&sort=relevance",
    "/user/johndoe123/profile/settings",
    "/products/electronics/laptops/gaming-laptop-16-inch",
    "/articles/how-to-build-a-website-from-scratch-guide",
]


def load_trusted_domain_augmentation(
    trusted_domains_path: str,
    oversample_factor: int = DEFAULT_OVERSAMPLE_FACTOR,
) -> pd.DataFrame:
    """
    Загружает список доверенных организаций (Wikidata, тот же источник,
    что уже используется для Слоя 3) и превращает его в дополнительные
    легитимные примеры для обучения Слоя 1 — каждый домен с несколькими
    типовыми путями, не только голым корнем.

    label=0 (легитимный) — в НАШЕЙ конвенции после инверсии меток
    PhiUSIIL (см. train_url_classifier.py: 1=phishing, 0=safe).

    Возвращает пустой DataFrame (без ошибки), если файл не найден —
    аугментация в этом случае просто не применяется, обучение всё равно
    может продолжиться на одном PhiUSIIL.
    """
    path = Path(trusted_domains_path)
    if oversample_factor == 0:
        return pd.DataFrame(columns=["url", "label"])
    if not path.exists():
        print(f"Файл доверенных доменов не найден: {trusted_domains_path}. "
              f"Аугментация пропущена, используется только PhiUSIIL.")
        return pd.DataFrame(columns=["url", "label"])

    with open(path, "r", encoding="utf-8") as f:
        domains = json.load(f)

    if not domains:
        print(f"Файл доверенных доменов пуст: {trusted_domains_path}. Аугментация пропущена.")
        return pd.DataFrame(columns=["url", "label"])

    urls = [
        f"https://{domain}{path_variant}"
        for domain in domains
        for path_variant in GENERIC_PATH_VARIANTS
    ]

    # Размножаем oversample_factor раз — иначе даже с путями примеры
    # статистически теряются среди 235 тысяч существующих
    augmented_urls = urls * oversample_factor
    augmented_labels = [0] * len(augmented_urls)

    print(f"Аугментация (Wikidata): {len(domains)} доверенных доменов x "
          f"{len(GENERIC_PATH_VARIANTS)} типовых путей x {oversample_factor} "
          f"= {len(augmented_urls)} дополнительных легитимных примеров")

    return pd.DataFrame({"url": augmented_urls, "label": augmented_labels})


def load_whitelist_txt_augmentation(
    whitelist_path: str,
    oversample_factor: int = DEFAULT_OVERSAMPLE_FACTOR,
) -> pd.DataFrame:
    """
    Загружает простой текстовый список доменов (по одному на строку,
    без схемы) — например, russia-mobile-internet-whitelist — и
    превращает в дополнительные легитимные примеры.

    В отличие от Wikidata-источника, домены здесь УЖЕ преимущественно
    технические/CDN-поддомены реальных сервисов (например,
    "00.img.avito.st", "yabs.yandex.ru") — типовые пути НЕ добавляются,
    сами домены уже достаточно разнообразны по структуре и как раз
    компенсируют другой пробел: ложные тревоги Слоя 1 на технических
    поддоменах (диагностировано ранее на реальном трафике —
    clients6.google.com, beacons.gcp.gvt2.com и т.п.).

    Пустые строки и строки-комментарии (начинающиеся с #) пропускаются.
    """
    path = Path(whitelist_path)
    if oversample_factor == 0:
        return pd.DataFrame(columns=["url", "label"])
    if not path.exists():
        print(f"Файл whitelist не найден: {whitelist_path}. Аугментация из этого источника пропущена.")
        return pd.DataFrame(columns=["url", "label"])

    with open(path, "r", encoding="utf-8") as f:
        domains = [
            line.strip() for line in f
            if line.strip() and not line.strip().startswith("#")
        ]

    if not domains:
        print(f"Файл whitelist пуст: {whitelist_path}. Аугментация пропущена.")
        return pd.DataFrame(columns=["url", "label"])

    urls = [f"https://{domain}" for domain in domains]
    augmented_urls = urls * oversample_factor
    augmented_labels = [0] * len(augmented_urls)

    print(f"Аугментация (whitelist): {len(domains)} доменов x {oversample_factor} "
          f"= {len(augmented_urls)} дополнительных легитимных примеров")

    return pd.DataFrame({"url": augmented_urls, "label": augmented_labels})


def apply_augmentation(base_df: pd.DataFrame, trusted_domains_path: str,
                        whitelist_path: str = None,
                        oversample_factor: int = DEFAULT_OVERSAMPLE_FACTOR,
                        whitelist_oversample_factor: int = DEFAULT_OVERSAMPLE_FACTOR) -> pd.DataFrame:
    """
    Объединяет основной датасет (PhiUSIIL) с аугментацией из ДВУХ
    источников доверенных доменов. Порядок строк перемешивается, чтобы
    аугментированные примеры не оказались сконцентрированы в одном
    месте (важно для train/test split со стратификацией).
    """
    parts = [base_df]

    wikidata_aug = load_trusted_domain_augmentation(trusted_domains_path, oversample_factor)
    if not wikidata_aug.empty:
        parts.append(wikidata_aug)

    if whitelist_path:
        whitelist_aug = load_whitelist_txt_augmentation(whitelist_path, whitelist_oversample_factor)
        if not whitelist_aug.empty:
            parts.append(whitelist_aug)

    if len(parts) == 1:
        return base_df

    # ВАЖНО: НЕ применяем drop_duplicates здесь — это схлопнуло бы
    # намеренные повторы от oversample_factor (весь смысл повторения
    # каждого URL несколько раз — дать домену статистический вес против
    # 235 тысяч примеров PhiUSIIL; drop_duplicates не отличает "случайное
    # совпадение между источниками" от "намеренное повторение для веса").
    # Редкое пересечение доменов между Wikidata и whitelist безвредно —
    # такой домен просто получит чуть больше веса, это не проблема.
    combined = pd.concat(parts, ignore_index=True)
    combined = combined.sample(frac=1, random_state=42).reset_index(drop=True)

    return combined