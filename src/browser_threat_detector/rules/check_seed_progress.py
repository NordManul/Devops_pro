"""
Проверка прогресса сбора seed-трафика — даёт чёткую рекомендацию,
достаточно ли уже собрано, или стоит продолжать.

Критерий не один "магический" порог, а два условия вместе:
  1. Абсолютный минимум — меньше него точно рано останавливаться,
     разнообразия доменов недостаточно для обучения.
  2. Убывающая отдача — если из большого списка "в процессе" почти
     ничего не двигается к завершению (сайты либо принципиально
     недостижимы, либо просто редко успешны), дальнейшие попытки
     дают всё меньше пользы.

Запуск (из корня проекта):
    python src/browser_threat_detector/rules/check_seed_progress.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config


# Абсолютный минимум полностью собранных доменов (5/5), ниже которого
# точно рано останавливаться. Пороги пересчитаны под ТЕКУЩИЙ источник
# доменов — список доверенных организаций из Wikidata (~1000+ доменов
# в пуле на момент написания). Ожидаем заметный отсев (банки/госсайты
# часто имеют строгую защиту от ботов), поэтому цель — не 100% пула,
# а разумная доля от него.
MIN_DOMAINS_FLOOR = 200

# "Комфортная" цель — заметная часть пула, дающая хорошее разнообразие
# организаций (банки, университеты, СМИ, техкомпании и т.д.) для
# обучения. Пул сейчас конечен (~1000-1100 доменов), поэтому цель
# не в 2-3 раза выше, как было бы с большим шумным источником вроде
# Tranco, а разумная доля этого конкретного пула.
COMFORTABLE_TARGET = 350


def load_status(status_path: str) -> dict:
    path = Path(status_path)
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def count_successful_visits(domain_entry: dict) -> int:
    return sum(1 for a in domain_entry.get("attempts", []) if a.get("status") == "success")


def count_proxy_log_rows(log_path: str) -> int:
    path = Path(log_path)
    if not path.exists():
        return 0
    with open(path, "r", encoding="utf-8") as f:
        return sum(1 for _ in f)


def main():
    config = load_config()
    status_path = str(Path(config["paths"]["processed_dir"]) / "seed_traffic_status.json")
    proxy_log_path = "data/raw/proxy_log.jsonl"

    status = load_status(status_path)

    fully_collected = []
    still_stuck = []  # много попыток, но 0 успехов вообще — вероятно недостижимый домен
    in_progress = []

    for domain, entry in status.items():
        target = entry.get("target_visits", 5)
        successful = count_successful_visits(entry)
        total_attempts = len(entry.get("attempts", []))

        if successful >= target:
            fully_collected.append(domain)
        elif successful == 0 and total_attempts >= 5:
            still_stuck.append(domain)
        else:
            in_progress.append(domain)

    total_rows = count_proxy_log_rows(proxy_log_path)

    print("=" * 60)
    print("ПРОГРЕСС СБОРА SEED-ТРАФИКА")
    print("=" * 60)
    print(f"Полностью собрано доменов (5/5): {len(fully_collected)}")
    print(f"В процессе (частично собрано): {len(in_progress)}")
    print(f"Вероятно недостижимы (5+ попыток, 0 успехов): {len(still_stuck)}")
    print(f"Всего строк в proxy_log.jsonl: {total_rows}")

    if still_stuck:
        print(f"\nВероятно недостижимые домены (можно перестать пытаться): "
              f"{', '.join(still_stuck[:10])}" + (" ..." if len(still_stuck) > 10 else ""))

    print()
    print("=" * 60)
    print("РЕКОМЕНДАЦИЯ")
    print("=" * 60)

    n = len(fully_collected)

    if n < MIN_DOMAINS_FLOOR:
        print(f"ПРОДОЛЖАЙ. Собрано {n} из минимум {MIN_DOMAINS_FLOOR} — "
              f"пока недостаточно разнообразия доменов для качественного обучения.")
    elif n < COMFORTABLE_TARGET:
        print(f"МОЖНО ОСТАНОВИТЬСЯ, но лучше продолжить. Собрано {n} — "
              f"уже выше минимума ({MIN_DOMAINS_FLOOR}), но до комфортной цели "
              f"({COMFORTABLE_TARGET}) ещё есть куда расти.")
    else:
        print(f"ДОСТАТОЧНО. Собрано {n} доменов — выше комфортной цели "
              f"({COMFORTABLE_TARGET}). Дальнейший сбор даст всё меньше "
              f"пользы для нашего масштаба признаков. Можно переходить "
              f"к пересчёту признаков и обучению модели.")

    if in_progress and n >= MIN_DOMAINS_FLOOR:
        print(f"\n(Не обязательно дожидаться, пока все {len(in_progress)} "
              f"'в процессе' доменов дособерутся — можно начать обучение "
              f"уже сейчас и дособрать данные позже отдельным запуском.)")


if __name__ == "__main__":
    main()