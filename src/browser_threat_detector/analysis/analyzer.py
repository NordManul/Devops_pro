"""
Анализ истории браузера: сводка по доменам, временная шкала посещений
и оценка каждой ссылки моделью Слоя 1.

Модуль не зависит от источника данных: на вход приходит результат
чтения history_reader.ReadResult, на выход — JSON-совместимый словарь,
единый контракт для REST API и интерфейса.
"""

from __future__ import annotations

from urllib.parse import urlparse

import tldextract

from browser_threat_detector.analysis.domain_categories import classify_host
from browser_threat_detector.analysis.url_model import URLModel
from browser_threat_detector.features.url_features import (
    SUSPICIOUS_KEYWORDS,
    extract_url_features,
)
from browser_threat_detector.ingestion.history_reader import ReadResult

DEFAULT_THRESHOLD = 0.5
MAX_DOMAIN_ROWS = 100

_tld_extractor = tldextract.TLDExtract(cache_dir=None, suffix_list_urls=())


def split_host(url: str) -> tuple[str, str]:
    """Возвращает (host, registrable_domain) для URL."""
    parsed = urlparse(url if "://" in url else f"http://{url}")
    host = (parsed.hostname or "").lower()

    ext = _tld_extractor(url)
    if ext.domain and ext.suffix:
        return host, f"{ext.domain}.{ext.suffix}"
    return host, host


def extract_signals(url: str, features: dict) -> list:
    """
    Человекочитаемые признаки адреса, которые стоит проверить.
    Не влияют на вердикт модели — только объясняют его.
    """
    signals = []

    if features["has_ip_instead_of_domain"]:
        signals.append("IP-адрес вместо доменного имени")
    if features["is_url_shortener"]:
        signals.append("Сервис сокращения ссылок")

    found = [kw for kw in SUSPICIOUS_KEYWORDS if kw in url.lower()]
    if found:
        signals.append("Подозрительные слова: " + ", ".join(found))

    if features["subdomain_count"] >= 2:
        signals.append(f"Много поддоменов: {features['subdomain_count']}")
    if features["domain_entropy"] >= 3.5:
        signals.append(f"Высокая энтропия домена: {features['domain_entropy']:.2f}")
    if not features["is_https"]:
        signals.append("Соединение без HTTPS")
    if features["num_hyphens"] >= 3:
        signals.append("Много дефисов в адресе")
    if features["has_query"] and features["tail_length_bucket"] == 3:
        signals.append("Длинный хвост запроса")

    return signals


def _empty_payload(result: ReadResult, threshold: float | None, skipped: int) -> dict:
    return {
        "summary": {
            "visits_total": result.total_visits,
            "visits_analyzed": 0,
            "truncated": result.truncated,
            "skipped_rows": skipped,
            "unique_urls": 0,
            "unique_domains": 0,
            "suspicious_count": 0,
            "threshold": threshold,
            "period": None,
            "domains": [],
        },
        "timeline": [],
        "events": [],
    }


def analyze_history(
    result: ReadResult,
    pipeline=None,
    *,
    threshold: float = DEFAULT_THRESHOLD,
) -> dict:
    """
    Считает признаки всех посещений, оценивает их моделью Слоя 1
    (одним пакетным вызовом) и собирает сводку по доменам.

    :param result: результат history_reader.read_history
    :param pipeline: локальная URL-модель или sklearn-пайплайн с predict_proba
    :param threshold: порог вероятности для вердикта "phishing"
    """
    prepared = []
    skipped = result.skipped_rows
    for visit in sorted(result.visits, key=lambda v: v.visit_time):
        try:
            host, domain = split_host(visit.url)
            features = extract_url_features(visit.url)
        except ValueError:
            skipped += 1
            continue
        prepared.append(
            (visit, host, domain, features, extract_signals(visit.url, features))
        )

    active_threshold = threshold if pipeline is not None else None
    if not prepared:
        return _empty_payload(result, active_threshold, skipped)

    if pipeline is None:
        probabilities = [None] * len(prepared)
    elif isinstance(pipeline, URLModel):
        probabilities = [
            pipeline.score_url(visit.url) for visit, _, _, _, _ in prepared
        ]
    else:
        import pandas as pd

        frame = pd.DataFrame([features for _, _, _, features, _ in prepared])
        probabilities = pipeline.predict_proba(frame)[:, 1]

    events = []
    for index, ((visit, host, domain, _, signals), proba) in enumerate(
        zip(prepared, probabilities, strict=True)
    ):
        probability = None
        if proba is None:
            verdict = "review" if signals else "unscored"
        else:
            probability = round(float(proba), 4)
            verdict = "phishing" if float(proba) >= threshold else "safe"
        events.append(
            {
                "index": index,
                "url": visit.url,
                "host": host,
                "domain": domain,
                "category": classify_host(host) if verdict == "safe" else None,
                "title": visit.title,
                "visit_time": visit.visit_time.isoformat(),
                "visit_time_raw": visit.visit_time_raw,
                "transition_type": visit.transition_type,
                "visit_count": visit.visit_count,
                "phishing_probability": probability,
                "verdict": verdict,
                "signals": signals,
            }
        )

    aggregated: dict = {}
    for event in events:
        bucket = aggregated.get(event["domain"])
        if bucket is None:
            bucket = {
                "domain": event["domain"],
                "visits": 0,
                "urls": set(),
                "suspicious": 0,
                "max_risk": 0.0,
                "risk_sum": 0.0,
                "titles": set(),
            }
            aggregated[event["domain"]] = bucket

        bucket["visits"] += 1
        bucket["urls"].add(event["url"])
        if event["phishing_probability"] is not None:
            bucket["risk_sum"] += event["phishing_probability"]
            bucket["max_risk"] = max(bucket["max_risk"], event["phishing_probability"])
        if event["verdict"] in {"phishing", "review"}:
            bucket["suspicious"] += 1
        if event["title"]:
            bucket["titles"].add(event["title"])

    domains = []
    for bucket in aggregated.values():
        domains.append(
            {
                "domain": bucket["domain"],
                "visits": bucket["visits"],
                "urls": len(bucket["urls"]),
                "suspicious": bucket["suspicious"],
                "max_risk": round(bucket["max_risk"], 4)
                if pipeline is not None
                else None,
                "mean_risk": (
                    round(bucket["risk_sum"] / bucket["visits"], 4)
                    if pipeline is not None
                    else None
                ),
                "titles": sorted(bucket["titles"])[:3],
            }
        )

    domains.sort(
        key=lambda item: (-item["visits"], -(item["max_risk"] or 0), item["domain"])
    )
    domains = domains[:MAX_DOMAIN_ROWS]

    timeline = [
        {
            "visit_time": event["visit_time"],
            "url": event["url"],
            "domain": event["domain"],
            "title": event["title"],
            "phishing_probability": event["phishing_probability"],
            "verdict": event["verdict"],
        }
        for event in events
    ]

    summary = {
        "visits_total": result.total_visits,
        "visits_analyzed": len(events),
        "truncated": result.truncated,
        "skipped_rows": skipped,
        "unique_urls": len({event["url"] for event in events}),
        "unique_domains": len(aggregated),
        "suspicious_count": sum(
            1 for event in events if event["verdict"] in {"phishing", "review"}
        ),
        "threshold": active_threshold,
        "period": {
            "from": events[0]["visit_time"],
            "to": events[-1]["visit_time"],
        },
        "domains": domains,
    }

    return {"summary": summary, "timeline": timeline, "events": events}
