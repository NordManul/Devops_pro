"""
Слой 2 — построение baseline "нормального" поведения для каждого домена
и одновременная детекция аномалий в хронологическом порядке.

ИСПРАВЛЕНИЕ: сравнение издателя сертификата теперь идёт по ОРГАНИЗАЦИИ
(поле 'O' в issuer), а не по полной строке целиком. Причина: крупные
центры сертификации (Google Trust Services, Let's Encrypt и др.)
используют НЕСКОЛЬКО параллельных промежуточных CA для балансировки
нагрузки (например, у Google это WE1/WE2/WR1/WR2 и т.п.) — сервер может
легитимно отдавать то один, то другой промежуточный сертификат от ТОЙ
ЖЕ организации. Сравнение по полной строке (включая конкретный CN
промежуточного сертификата) ошибочно считало такую ротацию сменой
издателя и создавало массу ложных тревог high severity.

Запуск (из корня проекта):
    python src/browser_threat_detector/rules/domain_baseline.py
"""

import ast
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.utils.io import load_config


def extract_issuer_organization(issuer_str: str) -> str:
    """
    Извлекает поле организации ('O') из строкового представления issuer
    сертификата (вида "[('C', 'US'), ('O', 'Google Trust Services'), ...]").

    Если строку не удаётся распарсить как список пар — возвращает её как
    есть (безопасный откат, ничего не ломает, просто менее точное сравнение
    для нестандартного формата).
    """
    if not issuer_str:
        return issuer_str

    try:
        parsed = ast.literal_eval(issuer_str)
        for key, value in parsed:
            if key == "O":
                return value
    except (ValueError, SyntaxError, TypeError):
        pass

    return issuer_str


# Известные крупные, репутационные центры сертификации. Если сайт
# мигрирует МЕЖДУ ДВУМЯ такими CA (например, DigiCert -> Let's Encrypt) —
# это типичная легитимная операционная миграция (компании периодически
# меняют провайдера сертификатов ради цены/производительности), а не
# признак атаки. Настоящая тревога — когда НОВЫЙ издатель НЕ входит
# в этот список (неизвестный/самоподписанный/приватный CA).
REPUTABLE_CERTIFICATE_AUTHORITIES = {
    "DigiCert Inc",
    "Let's Encrypt",
    "GlobalSign nv-sa",
    "Google Trust Services",
    "GoDaddy.com, Inc.",
    "Sectigo Limited",
    "Amazon",
    "Comodo CA Limited",
    "Cloudflare, Inc.",
    "Microsoft Corporation",
    "Entrust, Inc.",
}


def is_reputable_ca(issuer_org: str) -> bool:
    """Проверяет, входит ли организация-издатель в список известных CA."""
    return issuer_org in REPUTABLE_CERTIFICATE_AUTHORITIES


def load_proxy_log(log_path: str) -> list:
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

    events.sort(key=lambda e: e.get("timestamp", ""))

    return events


def _new_host_state() -> dict:
    return {
        "known_ips": set(),
        "known_fingerprints": set(),
        "known_issuers": set(),           # полные строки — для истории/отображения
        "known_issuer_orgs": set(),       # ТОЛЬКО организации — для сравнения
        "observation_count": 0,
        "first_seen": None,
        "last_seen": None,
    }


def check_and_update(host_state: dict, event: dict, min_observations: int) -> list:
    findings = []
    is_reliable = host_state["observation_count"] >= min_observations

    server_ip = event.get("server_ip")
    fingerprint = event.get("cert_fingerprint_sha256")
    issuer = event.get("cert_issuer")
    issuer_org = extract_issuer_organization(issuer) if issuer else None

    ip_is_new = server_ip and server_ip not in host_state["known_ips"]
    cert_is_new = fingerprint and fingerprint not in host_state["known_fingerprints"]
    # СРАВНЕНИЕ ПО ОРГАНИЗАЦИИ, а не по полной строке издателя.
    # ВАЖНО: если known_issuer_orgs пуст — это значит, что у домена ещё
    # НИ РАЗУ не было зафиксировано ни одного сертификата (например,
    # первые observation_count наблюдений были без TLS-данных вообще).
    # В этом случае "новая" организация — это не аномалия, а просто
    # первая запись, сравнивать не с чем.
    has_any_known_issuer = bool(host_state["known_issuer_orgs"])
    issuer_is_new = (
        issuer_org
        and has_any_known_issuer
        and issuer_org not in host_state["known_issuer_orgs"]
    )

    if is_reliable:
        if cert_is_new and issuer_is_new:
            # Даже при смене организации целиком — если ОБЕ (старая и новая)
            # входят в список известных репутационных CA, это скорее всего
            # легитимная операционная миграция (компании периодически меняют
            # провайдера сертификатов), а не атака. Понижаем до info.
            old_orgs_reputable = all(
                is_reputable_ca(org) for org in host_state["known_issuer_orgs"]
            )
            if is_reputable_ca(issuer_org) and old_orgs_reputable:
                findings.append({
                    "severity": "info",
                    "reason": (
                        f"смена CA между известными организациями: "
                        f"{sorted(host_state['known_issuer_orgs'])} → {issuer_org} "
                        f"— похоже на плановую миграцию инфраструктуры"
                    ),
                })
            else:
                findings.append({
                    "severity": "high",
                    "reason": (
                        f"новый сертификат ОТ НЕИЗВЕСТНОЙ ОРГАНИЗАЦИИ: {issuer_org} "
                        f"(известные организации: {sorted(host_state['known_issuer_orgs'])})"
                    ),
                })
        elif cert_is_new and not has_any_known_issuer and issuer_org:
            findings.append({
                "severity": "info",
                "reason": f"первый зафиксированный сертификат для домена, организация: {issuer_org}",
            })
        elif cert_is_new:
            findings.append({
                "severity": "info",
                "reason": f"новый сертификат, организация знакома ({issuer_org}) — плановая ротация",
            })
        elif ip_is_new:
            findings.append({
                "severity": "info",
                "reason": f"новый IP: {server_ip} (известные: {sorted(host_state['known_ips'])})",
            })

    is_high_severity = any(f["severity"] == "high" for f in findings)

    if not is_high_severity:
        if server_ip:
            host_state["known_ips"].add(server_ip)
        if fingerprint:
            host_state["known_fingerprints"].add(fingerprint)
        if issuer:
            host_state["known_issuers"].add(issuer)
        if issuer_org:
            host_state["known_issuer_orgs"].add(issuer_org)
        host_state["observation_count"] += 1

    timestamp = event.get("timestamp")
    if timestamp:
        if host_state["first_seen"] is None:
            host_state["first_seen"] = timestamp
        host_state["last_seen"] = timestamp

    return findings


def run_chronological_pass(events: list, min_observations: int) -> tuple:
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

    final_baseline = {}
    for host, state in per_host_state.items():
        final_baseline[host] = {
            "known_ips": sorted(state["known_ips"]),
            "known_fingerprints": sorted(state["known_fingerprints"]),
            "known_issuers": sorted(state["known_issuers"]),
            "known_issuer_orgs": sorted(state["known_issuer_orgs"]),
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
    for a in high_severity[:20]:
        print(f"\n  [{a['timestamp']}] {a['host']}")
        print(f"    URL: {a['url']}")
        for f in a["findings"]:
            print(f"    [{f['severity'].upper()}] {f['reason']}")
    if len(high_severity) > 20:
        print(f"\n  ... и ещё {len(high_severity) - 20} тревог (см. detected_anomalies.json)")

    print(f"\n{'-'*60}")
    print(f"Информационные события (info, не тревога): {len(info_severity)}")
    print(f"{'-'*60}")
    info_by_host = defaultdict(int)
    for a in info_severity:
        info_by_host[a["host"]] += 1
    for host, count in sorted(info_by_host.items(), key=lambda x: -x[1])[:15]:
        print(f"  {host}: {count} раз(а) — обычный дрейф IP/плановая ротация сертификата")


def main():
    config = load_config()

    log_path = config["paths"]["raw_proxy_log"]
    baseline_output_path = Path(config["paths"]["processed_dir"]) / "domain_baseline.json"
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