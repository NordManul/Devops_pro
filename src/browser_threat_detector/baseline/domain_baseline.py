"""
Слой 2 — построение baseline "нормального" поведения для каждого домена
и одновременная детекция аномалий в хронологическом порядке.

КЛЮЧЕВОЙ ПРИНЦИП: baseline не строится на всём логе сразу — события
обрабатываются по времени одно за другим. Для каждого события:
  1. Сначала проверяем его против baseline, накопленного ДО этого события.
  2. Если событие выглядит аномальным (IP или сертификат не входят
     в baseline) — помечаем его и НЕ включаем в baseline (чтобы атака
     не "отравила" статистику для будущих проверок).
  3. Если событие обычное (или baseline ещё недостаточно накоплен) —
     добавляем его в baseline как есть.

Это защищает от ситуации, где сама атака оказывается "усвоена" как
норма только потому, что baseline строился на всех данных целиком,
включая момент атаки.

Запуск (из корня проекта):
    python src/browser_threat_detector/baseline/domain_baseline.py
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config


def load_proxy_log(log_path: str) -> list:
    """Читает proxy_log.jsonl построчно, пропуская битые строки."""
    path = Path(log_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Файл proxy-лога не найден: {log_path}\n"
            f"Сначала собери трафик через mitmdump с нашим аддоном."
        )

    events = []
    skipped = 0

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                skipped += 1

    if skipped:
        print(f"Пропущено битых строк: {skipped}")

    # Критично: сортируем по времени, чтобы хронологический проход
    # действительно шёл в правильном порядке, а не в порядке записи в файл
    # (обычно совпадает, но лучше не полагаться на это неявно).
    events.sort(key=lambda e: e.get("timestamp", ""))

    return events


def _new_host_state() -> dict:
    return {
        "known_ips": set(),
        "known_fingerprints": set(),
        "known_issuers": set(),
        "observation_count": 0,
        "first_seen": None,
        "last_seen": None,
    }


def check_and_update(host_state: dict, event: dict, min_observations: int) -> list:
    """
    Проверяет одно событие против текущего состояния baseline для его хоста,
    затем обновляет состояние.

    Возвращает список findings — каждый findings это dict с полями
    "severity" ("info" | "high") и "reason". Пустой список — событие
    полностью обычное, ничего необычного не найдено.

    ВАЖНО про серьёзность:
    - "info" (низкая серьёзность) — только IP отличается, сертификат тот же.
      Это типично для CDN/балансировки нагрузки, легитимно и ожидаемо.
      Такие события ВСЁ РАВНО добавляются в baseline (IP пополняет
      "известный пул"), чтобы одна и та же легитимная ротация не
      триггерила предупреждение раз за разом.
    - "high" (высокая серьёзность) — сертификат сменился на сертификат
      от НЕИЗВЕСТНОГО издателя. Это и есть настоящий тревожный сигнал
      (см. обсуждение MITM-сценария). Такие события НЕ добавляются
      в baseline — чтобы сертификат атакующего не стал "доверенным"
      для будущих проверок.
    """
    findings = []
    is_reliable = host_state["observation_count"] >= min_observations

    server_ip = event.get("server_ip")
    fingerprint = event.get("cert_fingerprint_sha256")
    issuer = event.get("cert_issuer")

    ip_is_new = server_ip and server_ip not in host_state["known_ips"]
    cert_is_new = fingerprint and fingerprint not in host_state["known_fingerprints"]
    issuer_is_new = issuer and issuer not in host_state["known_issuers"]

    if is_reliable:
        if cert_is_new and issuer_is_new:
            # Сертификат ОТ НЕИЗВЕСТНОГО издателя — сильный сигнал атаки
            findings.append({
                "severity": "high",
                "reason": (
                    f"новый сертификат ОТ НЕИЗВЕСТНОГО ИЗДАТЕЛЯ: {issuer} "
                    f"(известные издатели: {sorted(host_state['known_issuers'])})"
                ),
            })
        elif cert_is_new:
            # Сертификат новый, но издатель знакомый — похоже на плановую
            # ротацию (например, Let's Encrypt каждые 90 дней)
            findings.append({
                "severity": "info",
                "reason": f"новый сертификат, издатель знаком ({issuer}) — плановая ротация",
            })
        elif ip_is_new:
            # Только IP отличается — типично для CDN/балансировки, слабый сигнал
            findings.append({
                "severity": "info",
                "reason": f"новый IP: {server_ip} (известные: {sorted(host_state['known_ips'])})",
            })

    # --- Обновление baseline ---
    # НЕ обновляем baseline только для по-настоящему высокой серьёзности
    # (неизвестный издатель сертификата) — это и есть попытка не дать
    # атаке "раствориться" в статистике. Всё остальное (включая обычный
    # дрейф IP у CDN) спокойно пополняет baseline.
    is_high_severity = any(f["severity"] == "high" for f in findings)

    if not is_high_severity:
        if server_ip:
            host_state["known_ips"].add(server_ip)
        if fingerprint:
            host_state["known_fingerprints"].add(fingerprint)
        if issuer:
            host_state["known_issuers"].add(issuer)
        host_state["observation_count"] += 1

    timestamp = event.get("timestamp")
    if timestamp:
        if host_state["first_seen"] is None:
            host_state["first_seen"] = timestamp
        host_state["last_seen"] = timestamp

    return findings


def run_chronological_pass(events: list, min_observations: int) -> tuple:
    """
    Проходит по всем событиям в хронологическом порядке, строя baseline
    и одновременно детектируя аномалии на лету.

    Возвращает (final_baseline, anomalies), где anomalies — список
    обнаруженных подозрительных событий с причинами.
    """
    per_host_state = defaultdict(_new_host_state)
    anomalies = []

    for event in events:
        host = event.get("host")
        if not host:
            continue

        findings = check_and_update(per_host_state[host], event, min_observations)

        if findings:
            anomalies.append({
                "timestamp": event.get("timestamp"),
                "host": host,
                "url": event.get("url"),
                "server_ip": event.get("server_ip"),
                "cert_fingerprint_sha256": event.get("cert_fingerprint_sha256"),
                "findings": findings,
                "max_severity": "high" if any(f["severity"] == "high" for f in findings) else "info",
            })

    # Финальный baseline — для сохранения на диск и использования
    # при проверке БУДУЩЕГО трафика (следующего запуска mitmproxy)
    final_baseline = {}
    for host, state in per_host_state.items():
        final_baseline[host] = {
            "known_ips": sorted(state["known_ips"]),
            "known_fingerprints": sorted(state["known_fingerprints"]),
            "known_issuers": sorted(state["known_issuers"]),
            "observation_count": state["observation_count"],
            "first_seen": state["first_seen"],
            "last_seen": state["last_seen"],
            "confidence": (
                "reliable" if state["observation_count"] >= min_observations
                else "insufficient_data"
            ),
        }

    return final_baseline, anomalies


def summarize(baseline: dict, anomalies: list, min_observations: int) -> None:
    total = len(baseline)
    reliable = sum(1 for v in baseline.values() if v["confidence"] == "reliable")

    high_severity = [a for a in anomalies if a["max_severity"] == "high"]
    info_severity = [a for a in anomalies if a["max_severity"] == "info"]

    print(f"\nВсего доменов: {total}")
    print(f"  Надёжный baseline (>= {min_observations} наблюдений): {reliable}")
    print(f"  Недостаточно данных: {total - reliable}")

    print(f"\n{'='*60}")
    print(f"ТРЕВОГИ (high severity): {len(high_severity)}")
    print(f"{'='*60}")
    for a in high_severity:
        print(f"\n  [{a['timestamp']}] {a['host']}")
        print(f"    URL: {a['url']}")
        for f in a["findings"]:
            print(f"    [{f['severity'].upper()}] {f['reason']}")

    print(f"\n{'-'*60}")
    print(f"Информационные события (info, не тревога): {len(info_severity)}")
    print(f"{'-'*60}")
    # Инфо-события не расписываем построчно (их может быть много и это
    # ожидаемо для CDN) — просто группируем по домену для краткости
    info_by_host = defaultdict(int)
    for a in info_severity:
        info_by_host[a["host"]] += 1
    for host, count in sorted(info_by_host.items(), key=lambda x: -x[1]):
        print(f"  {host}: {count} раз(а) — обычный дрейф IP/плановая ротация сертификата")


def main():
    config = load_config()

    log_path = config["paths"]["raw_proxy_log"]
    baseline_output_path = Path(config["paths"]["domain_baseline"])
    anomalies_output_path = baseline_output_path.parent / "detected_anomalies.json"
    min_observations = config["baseline"]["min_observations"]

    print(f"Читаю proxy-лог из: {log_path}")
    events = load_proxy_log(log_path)
    print(f"Загружено событий: {len(events)}")

    baseline, anomalies = run_chronological_pass(events, min_observations)

    summarize(baseline, anomalies, min_observations)

    baseline_output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(baseline_output_path, "w", encoding="utf-8") as f:
        json.dump(baseline, f, ensure_ascii=False, indent=2)

    with open(anomalies_output_path, "w", encoding="utf-8") as f:
        json.dump(anomalies, f, ensure_ascii=False, indent=2)

    print(f"\nBaseline сохранён в {baseline_output_path}")
    print(f"Аномалии сохранены в {anomalies_output_path}")


if __name__ == "__main__":
    main()