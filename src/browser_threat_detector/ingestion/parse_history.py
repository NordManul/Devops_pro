"""
Парсинг истории браузера (Chromium-based) в структурированный DataFrame и CSV.

Поддерживает Google Chrome, Яндекс.Браузер, Microsoft Edge — все построены
на движке Chromium, структура файла History у них идентична.

Скрипт находит ВСЕ установленные браузеры из списка поддерживаемых
и даёт выбрать, какой (какие) сканировать — при нескольких найденных
браузерах, при одном найденном — использует его автоматически.

ВАЖНО перед запуском:
1. Закрой браузер(ы), которые собираешься сканировать (иначе файл History
   заблокирован для чтения).
2. Запусти из корня проекта: python src/browser_threat_detector/ingestion/parse_history.py

Режимы запуска:
  python ... parse_history.py                  — интерактивный выбор из найденных
  python ... parse_history.py --browser chrome  — сразу конкретный браузер
  python ... parse_history.py --all             — все найденные браузеры сразу
  python ... parse_history.py --source <путь>   — ручной путь к файлу History
"""

import argparse
import platform
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config


CHROME_EPOCH_OFFSET = 11644473600  # секунд между 1601-01-01 и 1970-01-01

TRANSITION_CORE_MASK = 0xFF
TRANSITION_TYPES = {
    0: "LINK",
    1: "TYPED",
    2: "AUTO_BOOKMARK",
    3: "AUTO_SUBFRAME",
    4: "MANUAL_SUBFRAME",
    5: "GENERATED",
    6: "AUTO_TOPLEVEL",
    7: "FORM_SUBMIT",
    8: "RELOAD",
    9: "KEYWORD",
    10: "KEYWORD_GENERATED",
}

SUPPORTED_BROWSERS = {
    "chrome": {
        "display_name": "Google Chrome",
        "Windows": ["AppData", "Local", "Google", "Chrome", "User Data", "Default", "History"],
        "Darwin": ["Library", "Application Support", "Google", "Chrome", "Default", "History"],
        "Linux": [".config", "google-chrome", "Default", "History"],
    },
    "yandex": {
        "display_name": "Яндекс.Браузер",
        "Windows": ["AppData", "Local", "Yandex", "YandexBrowser", "User Data", "Default", "History"],
        "Darwin": ["Library", "Application Support", "Yandex", "YandexBrowser", "Default", "History"],
        "Linux": [".config", "yandex-browser", "Default", "History"],
    },
    "edge": {
        "display_name": "Microsoft Edge",
        "Windows": ["AppData", "Local", "Microsoft", "Edge", "User Data", "Default", "History"],
        "Darwin": ["Library", "Application Support", "Microsoft Edge", "Default", "History"],
        "Linux": [".config", "microsoft-edge", "Default", "History"],
    },
}


def find_all_installed_browsers() -> list:
    """
    Проверяет все поддерживаемые браузеры и возвращает список найденных.
    """
    system = platform.system()
    home = Path.home()

    found = []

    for browser_id, info in SUPPORTED_BROWSERS.items():
        relative_parts = info.get(system)
        if relative_parts is None:
            continue

        candidate_path = home.joinpath(*relative_parts)
        if candidate_path.exists():
            found.append({
                "id": browser_id,
                "name": info["display_name"],
                "path": candidate_path,
            })

    return found


def choose_browsers_interactively(found: list) -> list:
    """
    Показывает список найденных браузеров и просит выбрать, какие сканировать.
    """
    print("\nНайдено установленных браузеров:")
    for i, browser in enumerate(found, start=1):
        print(f"  {i}. {browser['name']}  ({browser['path']})")
    print(f"  {len(found) + 1}. Все сразу")

    while True:
        choice = input(
            f"\nВыбери номер браузера для сканирования (1-{len(found) + 1}), "
            f"или несколько через запятую (например, 1,2): "
        ).strip()

        if choice == str(len(found) + 1):
            return found

        try:
            indices = [int(x.strip()) for x in choice.split(",")]
            if all(1 <= i <= len(found) for i in indices):
                return [found[i - 1] for i in indices]
        except ValueError:
            pass

        print("Некорректный ввод, попробуй снова.")


def copy_history_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(source, destination)
    except PermissionError as e:
        raise PermissionError(
            f"Не удалось скопировать файл истории: {e}\n"
            f"Скорее всего, браузер ещё открыт и держит файл заблокированным. "
            f"Полностью закрой браузер и попробуй снова."
        )


def chrome_time_to_datetime(chrome_timestamp: int):
    if not chrome_timestamp:
        return None
    unix_seconds = chrome_timestamp / 1_000_000 - CHROME_EPOCH_OFFSET
    return datetime.fromtimestamp(unix_seconds, tz=timezone.utc)


def parse_chrome_history(db_path: str, browser_label: str) -> pd.DataFrame:
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"Файл истории браузера не найден: {db_path}")

    query = """
    SELECT
        urls.id AS url_id,
        urls.url AS url,
        urls.title AS title,
        urls.visit_count AS total_visit_count,
        visits.visit_time AS visit_time_raw,
        visits.transition AS transition_raw
    FROM urls
    JOIN visits ON urls.id = visits.url
    ORDER BY visits.visit_time ASC
    """

    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")
        df = pd.read_sql_query(query, conn)

    df["visit_time"] = df["visit_time_raw"].apply(chrome_time_to_datetime)
    df["transition_code"] = df["transition_raw"].apply(lambda x: x & TRANSITION_CORE_MASK)
    df["transition_type"] = df["transition_code"].map(TRANSITION_TYPES).fillna("OTHER")
    df["domain"] = df["url"].str.extract(r"https?://([^/]+)")
    df["source_browser"] = browser_label

    result = df[[
        "url", "domain", "title", "visit_time",
        "transition_type", "total_visit_count", "source_browser"
    ]].copy()

    return result


def summarize(df: pd.DataFrame) -> None:
    print(f"\nВсего записей о визитах: {len(df)}")
    if len(df) == 0:
        return

    print(f"Период: {df['visit_time'].min()} — {df['visit_time'].max()}")
    print(f"Уникальных доменов: {df['domain'].nunique()}")

    if df["source_browser"].nunique() > 1:
        print("\nЗаписей по источникам:")
        print(df["source_browser"].value_counts().to_string())

    print("\nТоп-10 доменов по числу визитов:")
    print(df["domain"].value_counts().head(10).to_string())

    print("\nРаспределение типов переходов (transition_type):")
    print(df["transition_type"].value_counts().to_string())


def main():
    parser = argparse.ArgumentParser(description="Парсинг истории браузера(ов) в CSV")
    parser.add_argument("--source", type=str, default=None,
                         help="Путь к оригинальному файлу History (ручной режим, один файл)")
    parser.add_argument("--browser", type=str, choices=list(SUPPORTED_BROWSERS.keys()), default=None,
                         help="Сразу выбрать конкретный браузер без меню (chrome/yandex/edge)")
    parser.add_argument("--all", action="store_true",
                         help="Сканировать все найденные браузеры сразу")
    args = parser.parse_args()

    config = load_config()
    raw_dir = Path(config["paths"]["raw_history_db"]).parent

    if args.source:
        selected = [{"id": "manual", "name": "указанный вручную", "path": Path(args.source)}]
        if not selected[0]["path"].exists():
            raise FileNotFoundError(f"Указанный файл не найден: {args.source}")
    else:
        print("Ищу установленные браузеры (Chrome, Яндекс.Браузер, Edge)...")
        found = find_all_installed_browsers()

        if not found:
            raise FileNotFoundError(
                "Не удалось найти файл History ни у одного из поддерживаемых "
                "браузеров (Chrome, Яндекс.Браузер, Edge).\n"
                "Укажи путь вручную: python src/browser_threat_detector/ingestion/parse_history.py "
                "--source \"путь_к_файлу\""
            )

        if args.browser:
            selected = [b for b in found if b["id"] == args.browser]
            if not selected:
                raise FileNotFoundError(
                    f"Браузер '{args.browser}' не найден на этой системе. "
                    f"Найденные браузеры: {', '.join(b['id'] for b in found)}"
                )
        elif args.all:
            selected = found
        elif len(found) == 1:
            selected = found
            print(f"Найден один браузер: {selected[0]['name']} — сканирую его.")
        else:
            selected = choose_browsers_interactively(found)

    all_dataframes = []

    for browser in selected:
        source = browser["path"]
        destination = raw_dir / f"history_copy_{browser['id']}.sqlite"

        print(f"\n--- {browser['name']} ---")
        print(f"Копирую {source} -> {destination}")
        copy_history_file(source, destination)

        df = parse_chrome_history(str(destination), browser_label=browser["name"])
        all_dataframes.append(df)
        print(f"Прочитано записей: {len(df)}")

    combined = pd.concat(all_dataframes, ignore_index=True)
    combined = combined.sort_values("visit_time").reset_index(drop=True)

    summarize(combined)

    output_path = Path(config["paths"]["processed_dir"]) / "history.csv"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(output_path, index=False)
    print(f"\nСохранено в {output_path}")


if __name__ == "__main__":
    main()
