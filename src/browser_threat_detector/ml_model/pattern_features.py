"""
Часть 2 (ML) — превращение последовательности proxy-событий в числовые
признаки поведения, на которых потом обучается модель.

РАСШИРЕННАЯ ВЕРСИЯ — добавлены признаки из полей, которые теперь
собирает proxy_addon.py: security-заголовки, CORS, cookies,
mixed content, HTTP-протокол.

Запуск (из корня проекта):
    python src/browser_threat_detector/ml_model/pattern_features.py
"""

import json
import sys
import statistics
from collections import defaultdict, deque
from pathlib import Path
from datetime import datetime

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config


ROLLING_WINDOW_SIZE = 10
MIN_SAMPLES_FOR_REGULARITY = 8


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


def build_event_features(events: list, burst_window_seconds: int = 60) -> pd.DataFrame:
    """
    Проходит по событиям в хронологическом порядке, считает временные
    признаки (интервалы, всплески) и добавляет "статичные" признаки
    из самого события (security-заголовки, CORS, cookies, mixed content).
    """
    last_request_time = {}
    recent_timestamps = defaultdict(deque)
    recent_intervals = defaultdict(deque)
    seen_hosts = set()
    host_total_observations = defaultdict(int)  # сколько раз вообще видели этот домен

    rows = []

    for event in events:
        host = event.get("host")
        timestamp_str = event.get("timestamp")
        if not host or not timestamp_str:
            continue

        try:
            timestamp = datetime.fromisoformat(timestamp_str)
        except ValueError:
            continue

        # --- Временные признаки (как раньше) ---
        if host in last_request_time:
            time_since_last = (timestamp - last_request_time[host]).total_seconds()
        else:
            time_since_last = None

        window = recent_timestamps[host]
        while window and (timestamp - window[0]).total_seconds() > burst_window_seconds:
            window.popleft()
        requests_in_window = len(window)

        # --- НОВОЕ: всплеск относительно "знакомости" домена ---
        # Легитимный CDN/видеостриминг видели сотни раз — даже большой
        # всплеск для него типичен. Домен, который бурстит с первого же
        # появления, гораздо подозрительнее, даже если абсолютное число
        # запросов меньше, чем у видеостриминга.
        familiarity = host_total_observations[host]
        burst_to_familiarity_ratio = requests_in_window / (familiarity + 1)

        intervals = recent_intervals[host]
        interval_cv = None
        interval_mean = None
        if len(intervals) >= MIN_SAMPLES_FOR_REGULARITY:
            interval_mean = statistics.mean(intervals)
            interval_std = statistics.stdev(intervals)
            if interval_mean > 0.01:
                interval_cv = interval_std / interval_mean

        is_new_host = host not in seen_hosts
        redirect_chain = event.get("redirect_chain") or []

        # --- Новые "статичные" признаки из аддона ---
        has_hsts = 1 if event.get("has_strict_transport_security") else 0
        has_csp = 1 if event.get("has_content_security_policy") else 0
        has_xfo = 1 if event.get("has_x_frame_options") else 0
        security_headers_score = has_hsts + has_csp + has_xfo  # 0..3

        is_http1_downgrade = 1 if event.get("http_version") in ("HTTP/1.0", "HTTP/1.1") else 0

        cors_risky = 1 if event.get("cors_wildcard_with_credentials") else 0

        cookies_set = event.get("cookies_set_count", 0) or 0
        cookies_missing_secure = event.get("cookies_missing_secure_count", 0) or 0
        cookies_missing_httponly = event.get("cookies_missing_httponly_count", 0) or 0
        cookie_insecurity_ratio = (
            (cookies_missing_secure + cookies_missing_httponly) / (cookies_set * 2)
            if cookies_set > 0 else 0
        )

        is_mixed_content = 1 if event.get("is_mixed_content") else 0

        rows.append({
            "timestamp": timestamp_str,
            "host": host,
            "url": event.get("url"),
            # временные признаки
            "time_since_last_request_to_host": time_since_last,
            "requests_to_host_last_60s": requests_in_window,
            "burst_to_familiarity_ratio": burst_to_familiarity_ratio,
            "interval_mean_last_n": interval_mean,
            "interval_cv_last_n": interval_cv,
            "redirect_chain_length": len(redirect_chain),
            "is_post": 1 if event.get("method") == "POST" else 0,
            "is_new_host": 1 if is_new_host else 0,
            "status_code": event.get("status_code") or 0,
            # признаки безопасности конфигурации
            "security_headers_score": security_headers_score,
            "is_http1_downgrade": is_http1_downgrade,
            "cors_risky": cors_risky,
            "cookie_insecurity_ratio": cookie_insecurity_ratio,
            "is_mixed_content": is_mixed_content,
        })

        if time_since_last is not None:
            intervals.append(time_since_last)
            if len(intervals) > ROLLING_WINDOW_SIZE:
                intervals.popleft()

        last_request_time[host] = timestamp
        window.append(timestamp)
        seen_hosts.add(host)
        host_total_observations[host] += 1

    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame) -> None:
    print(f"\nВсего событий с признаками: {len(df)}")
    print(f"Уникальных доменов: {df['host'].nunique()}")

    print("\nСобытия с низким security_headers_score (0 из 3 заголовков):")
    weak_headers = df[df["security_headers_score"] == 0]
    if len(weak_headers):
        print(weak_headers[["timestamp", "host"]].to_string(index=False))
    else:
        print("  (нет)")

    print("\nСобытия с рискованным CORS:")
    risky_cors = df[df["cors_risky"] == 1]
    if len(risky_cors):
        print(risky_cors[["timestamp", "host"]].to_string(index=False))
    else:
        print("  (нет)")

    print("\nСобытия с небезопасными cookies (ratio > 0):")
    bad_cookies = df[df["cookie_insecurity_ratio"] > 0]
    if len(bad_cookies):
        print(bad_cookies[["timestamp", "host", "cookie_insecurity_ratio"]].to_string(index=False))
    else:
        print("  (нет)")

    print("\nMixed content события:")
    mixed = df[df["is_mixed_content"] == 1]
    if len(mixed):
        print(mixed[["timestamp", "host", "url"]].to_string(index=False))
    else:
        print("  (нет)")


def main():
    config = load_config()

    log_path = config["paths"]["raw_proxy_log"]
    output_path = Path(config["paths"]["processed_dir"]) / "pattern_features.csv"

    print(f"Читаю proxy-лог из: {log_path}")
    events = load_proxy_log(log_path)
    print(f"Загружено событий: {len(events)}")

    df = build_event_features(events)

    summarize(df)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)
    print(f"\nПризнаки сохранены в {output_path}")


if __name__ == "__main__":
    main()