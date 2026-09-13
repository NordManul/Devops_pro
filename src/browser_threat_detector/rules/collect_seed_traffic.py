"""
Автоматический сбор ТРАФИКА с популярных легитимных сайтов — для
ML-слоя (pattern_features.py). Строит "чистую" базу поведения без
примеси личного браузинга.

ПОВТОРНЫЕ ВИЗИТЫ ДЛЯ ПРОВЕРКИ ДЕТЕРМИНИРОВАННОСТИ: каждый домен
посещается TARGET_VISITS раз (по умолчанию 5) — но не подряд в одном
запуске, а по одному разу за КАЖДЫЙ отдельный запуск скрипта. Так,
если запускать скрипт в разные дни (и/или с VPN/без VPN), повторы
естественно растягиваются во времени — это даёт возможность увидеть,
насколько стабильно (детерминированно) ведёт себя сайт: тот же ли
IP, тот же ли паттерн запросов, или есть естественный разброс.

Если делать все 5 визитов подряд за секунды — CDN обычно отдаёт один
и тот же ближайший узел, и мы измерим не реальное поведение сайта,
а особенности кэширования одного конкретного соединения.

Трафик идёт через уже запущенный mitmproxy — proxy_addon.py логирует
его в data/raw/proxy_log.jsonl, как обычно. Разные визиты естественно
разносятся по времени (разные timestamp), поэтому впоследствии их
легко сгруппировать и сравнить.

СТРУКТУРА ПРОГРЕССА (data/processed/seed_traffic_status.json):
{
  "youtube.com": {
    "target_visits": 5,
    "attempts": [
      {"timestamp": "2026-09-06T10:00:00+00:00", "status": "success", "error": null},
      {"timestamp": "2026-09-07T14:30:00+00:00", "status": "failed", "error": "TimeoutError: ..."},
      ...
    ]
  }
}
Домен считается полностью собранным, когда число attempts со
status=="success" достигает target_visits — тогда скрипт его
пропускает при последующих запусках.

ВАЖНО — порядок действий:
  1. Установи браузер (один раз): playwright install chromium
  2. Запусти mitmdump В ОТДЕЛЬНОМ терминале:
       mitmdump -s src/browser_threat_detector/ingestion/proxy_addon.py
  3. В этом (втором) терминале запускай (можно много раз, в разные дни):
       python src/browser_threat_detector/rules/collect_seed_traffic.py

Флаги:
  --top N              сколько доменов из топа Tranco рассмотреть
  --target-visits N     сколько успешных визитов накопить на домен (по умолчанию 5)
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.rules.build_seed_baseline import get_popular_domains
from browser_threat_detector.utils.io import load_config


DEFAULT_TOP_N = 30
DEFAULT_TARGET_VISITS = 3
PROXY_ADDRESS = "http://127.0.0.1:8080"
PAGE_LOAD_TIMEOUT_MS = 15_000
WAIT_AFTER_LOAD_SECONDS = 4


def load_status(status_path: str) -> dict:
    path = Path(status_path)
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def save_status(status_path: str, status: dict) -> None:
    path = Path(status_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)


def count_successful_visits(domain_entry: dict) -> int:
    """Считает, сколько раз домен уже был успешно посещён по истории attempts."""
    attempts = domain_entry.get("attempts", [])
    return sum(1 for a in attempts if a.get("status") == "success")


def collect_traffic(domains: list, status: dict, status_path: str,
                     target_visits: int,
                     proxy_address: str = PROXY_ADDRESS) -> dict:
    """
    Делает ОДНУ попытку визита на каждый домен, у которого ещё не
    накоплено target_visits успешных заходов. Домены, уже достигшие
    цели, пропускаются. Прогресс сохраняется после каждого домена.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ImportError(
            "Playwright не установлен. Установи: pip install playwright\n"
            "Затем скачай браузер: playwright install chromium"
        )

    stats = {"attempted": 0, "success": 0, "failed": 0, "already_complete": 0,
              "newly_completed": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(proxy={"server": proxy_address}, headless=True)
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()

        total = len(domains)
        for i, domain in enumerate(domains, start=1):
            entry = status.setdefault(domain, {"target_visits": target_visits, "attempts": []})
            entry["target_visits"] = target_visits

            successful_so_far = count_successful_visits(entry)

            if successful_so_far >= target_visits:
                print(f"[{i}/{total}] {domain} — уже собрано {successful_so_far}/{target_visits}, пропускаю")
                stats["already_complete"] += 1
                continue

            url = f"https://{domain}/"
            print(f"[{i}/{total}] {domain} — визит {successful_so_far + 1}/{target_visits}: {url}")
            stats["attempted"] += 1

            attempt_record = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "status": None,
                "error": None,
            }

            try:
                page.goto(url, timeout=PAGE_LOAD_TIMEOUT_MS, wait_until="domcontentloaded")
                time.sleep(WAIT_AFTER_LOAD_SECONDS)
                attempt_record["status"] = "success"
                stats["success"] += 1

                if successful_so_far + 1 >= target_visits:
                    stats["newly_completed"].append(domain)

            except Exception as e:
                error_text = f"{type(e).__name__}: {e}"
                print(f"  Не удалось: {error_text}")
                attempt_record["status"] = "failed"
                attempt_record["error"] = error_text
                stats["failed"] += 1

            entry["attempts"].append(attempt_record)

            save_status(status_path, status)

        context.close()
        browser.close()

    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Сбор трафика с популярных сайтов через headless-браузер, "
                    "с несколькими визитами на домен, растянутыми по запускам"
    )
    parser.add_argument("--top", type=int, default=DEFAULT_TOP_N,
                         help=f"Сколько доменов рассмотреть (по умолчанию {DEFAULT_TOP_N})")
    parser.add_argument("--target-visits", type=int, default=DEFAULT_TARGET_VISITS,
                         help=f"Сколько успешных визитов накопить на домен (по умолчанию {DEFAULT_TARGET_VISITS})")
    parser.add_argument("--proxy", type=str, default=PROXY_ADDRESS,
                         help=f"Адрес прокси (по умолчанию {PROXY_ADDRESS})")
    args = parser.parse_args()

    print("ВАЖНО: убедись, что mitmdump уже запущен в отдельном терминале "
          "с нашим proxy_addon.py — иначе трафик никуда не запишется.\n")

    config = load_config()
    status_path = str(Path(config["paths"]["processed_dir"]) / "seed_traffic_status.json")
    status = load_status(status_path)

    domains = get_popular_domains(args.top)

    fully_done_before = sum(
        1 for d in domains
        if count_successful_visits(status.get(d, {})) >= args.target_visits
    )
    print(f"\nИз {len(domains)} доменов уже полностью собрано "
          f"({args.target_visits}/{args.target_visits} визитов): {fully_done_before}")
    print(f"Начинаю визиты через {args.proxy}...\n")

    stats = collect_traffic(domains, status, status_path, args.target_visits, args.proxy)

    print(f"\nГотово за этот запуск:")
    print(f"  Попыток сделано: {stats['attempted']}")
    print(f"  Успешно: {stats['success']}")
    print(f"  Не удалось: {stats['failed']}")
    print(f"  Уже были полностью собраны (пропущены): {stats['already_complete']}")
    if stats["newly_completed"]:
        print(f"  Впервые достигли {args.target_visits}/{args.target_visits} в этом запуске: "
              f"{', '.join(stats['newly_completed'])}")

    fully_done_after = sum(
        1 for d in domains
        if count_successful_visits(status.get(d, {})) >= args.target_visits
    )
    print(f"\nВсего полностью собрано доменов (за всё время): {fully_done_after} из {len(domains)}")
    print(f"Статус сохранён в {status_path}")
    print("\nЗапусти скрипт ещё раз (можно в другой день / с другим VPN-состоянием),")
    print("чтобы добрать оставшиеся визиты для доменов, которые ещё не достигли цели.")


if __name__ == "__main__":
    main()