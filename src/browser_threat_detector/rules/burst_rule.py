"""
Часть 1 (правила) — детекция стопроцентно очевидных временных паттернов:
  1. Всплеск запросов к домену, которого НЕТ в твоей долгосрочной истории
     браузера — типично для автоматизированной атаки/скрипта, а не для
     обычного сайта, которым ты реально пользуешься.
  2. Идеально регулярные интервалы запросов к такому же незнакомому
     домену — классический паттерн C2-маячка вредоносного ПО.

ВАЖНЫЙ ДИЗАЙН-ВЫБОР: "знакомость" домена берётся НЕ из счётчика внутри
текущей proxy-сессии (это не работает — при быстром всплеске счётчик
"знакомости" растёт вместе с самой атакой и запутывает логику уже
через несколько запросов), а из ДОЛГОСРОЧНОЙ истории браузера
(history.csv из parse_history.py, обычно месяцы данных). Домен, который
ты реально посещал раньше (видеостриминг, соцсети, рабочие сайты) —
будет в истории. Домен атаки — почти наверняка нет.

Отличие от ML-слоя (pattern_features.py): здесь чёткий детерминированный
порог, а не оценка риска — как и с IP/сертификатом в domain_baseline.py.

Запуск (из корня проекта):
    python src/browser_threat_detector/rules/burst_rule.py
"""

import csv
import json
import statistics
import sys
from collections import defaultdict, deque
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config


def load_known_domains(history_csv_path: str) -> set:
    """
    Загружает множество доменов из долгосрочной истории браузера
    (файл, который создаёт parse_history.py). Если файла нет — вернёт
    пустое множество, и правило будет считать ВСЕ домены незнакомыми
    (консервативно, но лучше явно предупредить об этом).
    """
    path = Path(history_csv_path)
    if not path.exists():
        print(f"ПРЕДУПРЕЖДЕНИЕ: файл истории {history_csv_path} не найден. "
              f"Правило будет считать все домены незнакомыми — "
              f"сначала запусти parse_history.py для точности.")
        return set()

    domains = set()
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            domain = row.get("domain")
            if domain:
                domains.add(domain)

    return domains


def load_proxy_log(log_path: str) -> list:
    path = Path(log_path)
    if not path.exists():
        raise FileNotFoundError(f"Файл proxy-лога не найден: {log_path}")

    events = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    events.sort(key=lambda e: e.get("timestamp", ""))
    return events


def _new_host_state() -> dict:
    return {
        "recent_timestamps": deque(),
        "recent_intervals": deque(),
        "already_alerted": False,
    }


def check_event(host_state: dict, event: dict, is_known_domain: bool, config: dict) -> list:
    """
    Проверяет событие на всплеск/регулярность, но ТОЛЬКО если домен
    отсутствует в долгосрочной истории браузера (is_known_domain=False).
    Для знакомых доменов правило вообще не срабатывает — сколько бы
    запросов они ни генерировали.
    """
    if is_known_domain:
        return []

    burst_cfg = config["burst_rule"]
    min_requests_for_burst = burst_cfg["min_requests_for_burst_alert"]
    burst_window_seconds = burst_cfg["burst_window_seconds"]
    min_samples_for_regularity = burst_cfg["min_samples_for_regularity"]
    max_cv_for_beacon = burst_cfg["max_cv_for_beacon"]
    min_beacon_interval_seconds = burst_cfg["min_beacon_interval_seconds"]

    findings = []

    timestamp_str = event.get("timestamp")
    try:
        timestamp = datetime.fromisoformat(timestamp_str)
    except (TypeError, ValueError):
        return findings

    window = host_state["recent_timestamps"]
    while window and (timestamp - window[0]).total_seconds() > burst_window_seconds:
        window.popleft()
    requests_in_window = len(window) + 1

    if requests_in_window >= min_requests_for_burst and not host_state["already_alerted"]:
        findings.append({
            "severity": "high",
            "type": "unknown_domain_burst",
            "reason": (
                f"{requests_in_window} запросов за {burst_window_seconds}с к домену, "
                f"который отсутствует в истории браузера"
            ),
        })

    intervals = host_state["recent_intervals"]
    if len(intervals) >= min_samples_for_regularity and not host_state["already_alerted"]:
        interval_mean = statistics.mean(intervals)
        interval_std = statistics.stdev(intervals)
        if interval_mean >= min_beacon_interval_seconds and interval_mean > 0:
            cv = interval_std / interval_mean
            if cv <= max_cv_for_beacon:
                findings.append({
                    "severity": "high",
                    "type": "unknown_domain_beacon",
                    "reason": (
                        f"Идеально регулярные запросы (интервал ~{interval_mean:.1f}с, "
                        f"разброс {cv:.3f}) к домену, отсутствующему в истории браузера "
                        f"— похоже на C2-маячок"
                    ),
                })

    if findings:
        host_state["already_alerted"] = True

    return findings


def run_chronological_pass(events: list, known_domains: set, config: dict) -> list:
    per_host_state = defaultdict(_new_host_state)
    alerts = []

    for event in events:
        host = event.get("host")
        timestamp_str = event.get("timestamp")
        if not host or not timestamp_str:
            continue

        try:
            timestamp = datetime.fromisoformat(timestamp_str)
        except ValueError:
            continue

        state = per_host_state[host]
        is_known = host in known_domains

        findings = check_event(state, event, is_known, config)
        if findings:
            alerts.append({
                "timestamp": timestamp_str,
                "host": host,
                "url": event.get("url"),
                "findings": findings,
            })

        if state["recent_timestamps"]:
            last_time = state["recent_timestamps"][-1]
            interval = (timestamp - last_time).total_seconds()
            state["recent_intervals"].append(interval)
            if len(state["recent_intervals"]) > 20:
                state["recent_intervals"].popleft()

        state["recent_timestamps"].append(timestamp)

    return alerts


def summarize(alerts: list, known_domains: set) -> None:
    print(f"\nДоменов в долгосрочной истории (считаются 'знакомыми'): {len(known_domains)}")
    print(f"Обнаружено алертов: {len(alerts)}")
    for a in alerts:
        print(f"\n  [{a['timestamp']}] {a['host']}")
        print(f"    URL: {a['url']}")
        for f in a["findings"]:
            print(f"    [{f['severity'].upper()}] [{f['type']}] {f['reason']}")


def main():
    config = load_config()

    log_path = config["paths"]["raw_proxy_log"]
    history_path = str(Path(config["paths"]["processed_dir"]) / "history.csv")
    output_path = Path(config["paths"]["processed_dir"]) / "burst_rule_alerts.json"

    print(f"Читаю долгосрочную историю браузера из: {history_path}")
    known_domains = load_known_domains(history_path)

    print(f"Читаю proxy-лог из: {log_path}")
    events = load_proxy_log(log_path)
    print(f"Загружено событий: {len(events)}")

    alerts = run_chronological_pass(events, known_domains, config)

    summarize(alerts, known_domains)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(alerts, f, ensure_ascii=False, indent=2)

    print(f"\nАлерты сохранены в {output_path}")


if __name__ == "__main__":
    main()