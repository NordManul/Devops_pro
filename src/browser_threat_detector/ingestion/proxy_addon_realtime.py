"""
Real-time расширение proxy_addon.py — ПЕРВЫЙ ИНКРЕМЕНТ.

Добавляет к обычному логированию трафика МГНОВЕННЫЕ проверки на каждый
запрос:
  1. Слой 1 — классификация URL по тексту (обученная модель, models/model.pkl)
  2. Правила — IP/сертификат против уже накопленного personal baseline
     (domain_baseline.json)
  3. Правила — всплеск/маячок к домену, которого нет ни в истории
     браузера, ни в надёжном baseline

Если сработала любая из трёх проверок — тревога печатается СРАЗУ в
консоль mitmdump (через ctx.log.alert), а не только пишется в файл,
который нужно потом читать отдельным скриптом.

ЧТО ПОКА НЕ ВКЛЮЧЕНО (следующий инкремент):
  - ML-оценка риска (Isolation Forest, pattern_model.pkl) — требует
    накопления состояния по ходу сессии таким же образом, как
    pattern_features.py, это отдельная, более сложная задача
  - Промежуточная категория "неоднозначно" со счётчиком визитов и
    вопросом пользователю — потребует канала связи с пользователем
    (десктопные уведомления или локальный дашборд), которого пока нет

baseline и история браузера читаются ОДИН РАЗ при старте mitmdump —
это снимок на момент последнего запуска domain_baseline.py/
parse_history.py, а не живое обновление. Чтобы обновить — нужно
периодически (например, раз в день) перезапускать batch-скрипты и
mitmdump заново. Это соответствует дизайну "периодическое дообучение",
который мы уже обсуждали.

Запуск (из корня проекта):
    mitmdump -s src/browser_threat_detector/ingestion/proxy_addon_realtime.py
"""

import csv
import json
import pickle
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

from mitmproxy import http, ctx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.features.url_features import extract_url_features
from browser_threat_detector.rules.domain_baseline import (
    extract_issuer_organization,
    is_reputable_ca,
)


LAYER1_PHISHING_THRESHOLD = 0.5

SECURITY_HEADERS = [
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
]

# Параметры детекции всплеска/маячка — те же значения, что в burst_rule.py
BURST_WINDOW_SECONDS = 60
MIN_REQUESTS_FOR_BURST_ALERT = 8
MIN_SAMPLES_FOR_REGULARITY = 8
MAX_CV_FOR_BEACON = 0.15
MIN_BEACON_INTERVAL_SECONDS = 1.0


class RealtimeThreatDetector:
    def __init__(self):
        self.output_path = Path("data/raw/proxy_log.jsonl")
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        self.alerts_path = Path("data/raw/security_alerts.jsonl")

        self.layer1_pipeline = self._load_layer1_model()
        self.known_domains = self._load_known_domains()
        self.domain_baseline = self._load_domain_baseline()

        # Состояние для burst/beacon-детекции — накапливается по ходу
        # текущей mitmdump-сессии (сбрасывается при перезапуске mitmdump)
        self.host_request_times = {}   # host -> list[datetime] за последние BURST_WINDOW_SECONDS
        self.host_intervals = {}       # host -> list[float] последних интервалов
        self.host_last_request_time = {}
        self.host_already_alerted_burst = set()

        self.redirect_chains = {}

        self.total_responses_seen = 0
        self.total_alerts_layer1 = 0
        self.total_alerts_rules_cert = 0
        self.total_alerts_rules_burst = 0

    def _write_alert(self, alert_type: str, severity: str, host: str, url: str, reason: str) -> None:
        """
        Пишет тревогу в отдельный структурированный файл (JSON Lines) —
        именно его читает watch_security_console.py для живого
        отображения, не смешиваясь с шумным выводом самого mitmdump.
        """
        alert = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "type": alert_type,      # "layer1" | "ip_cert" | "burst_beacon"
            "severity": severity,     # "high" (пока только high в этом инкременте)
            "host": host,
            "url": url,
            "reason": reason,
        }
        with open(self.alerts_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(alert, ensure_ascii=False) + "\n")

    def _load_layer1_model(self):
        model_path = Path("models/model.pkl")
        if not model_path.exists():
            ctx.log.warn(f"[RealtimeDetector] Модель Слоя 1 не найдена: {model_path}. "
                          f"Проверка по тексту URL будет отключена.")
            return None
        with open(model_path, "rb") as f:
            return pickle.load(f)

    def _load_known_domains(self) -> set:
        """Домены из истории браузера + надёжный baseline — снимок на момент старта."""
        domains = set()

        history_path = Path("data/processed/history.csv")
        if history_path.exists():
            with open(history_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    domain = row.get("domain")
                    if domain:
                        domains.add(domain)

        baseline_path = Path("data/processed/domain_baseline.json")
        if baseline_path.exists():
            with open(baseline_path, "r", encoding="utf-8") as f:
                baseline = json.load(f)
            for host, data in baseline.items():
                if data.get("confidence") == "reliable":
                    domains.add(host)

        ctx.log.info(f"[RealtimeDetector] Загружено {len(domains)} 'знакомых' доменов "
                     f"(история + надёжный baseline)")
        return domains

    def _load_domain_baseline(self) -> dict:
        """Полный baseline (IP/сертификаты) — снимок на момент старта mitmdump."""
        baseline_path = Path("data/processed/domain_baseline.json")
        if not baseline_path.exists():
            ctx.log.warn(f"[RealtimeDetector] domain_baseline.json не найден. "
                         f"Проверка IP/сертификата будет отключена.")
            return {}
        with open(baseline_path, "r", encoding="utf-8") as f:
            return json.load(f)

    # ------------------------------------------------------------------
    # Слой 1 — проверка по тексту URL
    # ------------------------------------------------------------------
    def check_layer1(self, url: str, sec_fetch_dest: str = None) -> dict:
        """
        Возвращает {'is_alert': bool, 'phishing_probability': float} или
        None, если модель не загружена ИЛИ это не навигация (а фоновый
        запрос — картинка/скрипт/API-вызов).

        ВАЖНО: проверяем только настоящую навигацию (Sec-Fetch-Dest:
        document — человек реально перешёл по этому URL), а не КАЖДЫЙ
        фоновый запрос страницы. Причина: обучающий датасет (PhiUSIIL)
        состоит из URL, на которые люди реально заходят, а не из
        внутренних API/телеметрия-путей — такие пути модель никогда не
        видела и путает их техническую сложность с фишингом, давая
        массу ложных тревог на полностью безобидных фоновых запросах.
        """
        if self.layer1_pipeline is None:
            return None

        # Если заголовок явно говорит "это не документ" — пропускаем
        # (фоновый запрос, не то, на что действительно "перешёл" человек)
        if sec_fetch_dest is not None and sec_fetch_dest != "document":
            return None

        import pandas as pd
        features = extract_url_features(url)
        X = pd.DataFrame([features])
        proba = self.layer1_pipeline.predict_proba(X)[0][1]

        return {
            "is_alert": proba >= LAYER1_PHISHING_THRESHOLD,
            "phishing_probability": round(float(proba), 4),
        }

    # ------------------------------------------------------------------
    # Правила — IP/сертификат против baseline
    # ------------------------------------------------------------------
    def check_ip_cert(self, host: str, server_ip: str, cert_issuer: str) -> dict:
        """
        Сравнивает текущее соединение с уже накопленным baseline (снимок
        на момент старта). Возвращает {'is_alert': bool, 'reason': str}
        или None, если для домена нет надёжного baseline вообще.
        """
        host_baseline = self.domain_baseline.get(host)
        if not host_baseline or host_baseline.get("confidence") != "reliable":
            return None

        known_ips = set(host_baseline.get("known_ips", []))
        known_issuer_orgs = set(host_baseline.get("known_issuer_orgs", []))

        issuer_org = extract_issuer_organization(cert_issuer) if cert_issuer else None

        ip_is_new = server_ip and server_ip not in known_ips
        issuer_is_new = issuer_org and known_issuer_orgs and issuer_org not in known_issuer_orgs

        if issuer_is_new:
            old_reputable = all(is_reputable_ca(o) for o in known_issuer_orgs)
            if is_reputable_ca(issuer_org) and old_reputable:
                return {"is_alert": False, "reason": "смена CA между известными организациями"}
            return {
                "is_alert": True,
                "reason": (
                    f"сертификат от неизвестной организации: {issuer_org} "
                    f"(известные: {sorted(known_issuer_orgs)})"
                ),
            }

        if ip_is_new:
            return {"is_alert": False, "reason": f"новый IP (обычно CDN-дрейф): {server_ip}"}

        return {"is_alert": False, "reason": "совпадает с baseline"}

    # ------------------------------------------------------------------
    # Правила — всплеск/маячок к незнакомому домену
    # ------------------------------------------------------------------
    def check_burst_beacon(self, host: str, timestamp: datetime) -> dict:
        """
        Возвращает {'is_alert': bool, 'reason': str} или None, если домен
        уже "знаком" (история/надёжный baseline) — тогда правило вообще
        не применяется.
        """
        if host in self.known_domains:
            return None

        if host in self.host_already_alerted_burst:
            return {"is_alert": False, "reason": "уже была тревога по этому домену в этой сессии"}

        window = self.host_request_times.setdefault(host, [])
        window[:] = [t for t in window if (timestamp - t).total_seconds() <= BURST_WINDOW_SECONDS]
        requests_in_window = len(window) + 1

        if requests_in_window >= MIN_REQUESTS_FOR_BURST_ALERT:
            self.host_already_alerted_burst.add(host)
            return {
                "is_alert": True,
                "reason": f"{requests_in_window} запросов за {BURST_WINDOW_SECONDS}с "
                          f"к домену, которого нет в истории/baseline",
            }

        intervals = self.host_intervals.setdefault(host, [])
        if len(intervals) >= MIN_SAMPLES_FOR_REGULARITY:
            mean = sum(intervals) / len(intervals)
            variance = sum((x - mean) ** 2 for x in intervals) / len(intervals)
            std = variance ** 0.5
            if mean >= MIN_BEACON_INTERVAL_SECONDS and mean > 0:
                cv = std / mean
                if cv <= MAX_CV_FOR_BEACON:
                    self.host_already_alerted_burst.add(host)
                    return {
                        "is_alert": True,
                        "reason": f"идеально регулярные запросы (интервал ~{mean:.1f}с) "
                                  f"к незнакомому домену — похоже на C2-маячок",
                    }

        return {"is_alert": False, "reason": None}

    def _update_burst_state(self, host: str, timestamp: datetime) -> None:
        if self.host_last_request_time.get(host):
            interval = (timestamp - self.host_last_request_time[host]).total_seconds()
            intervals = self.host_intervals.setdefault(host, [])
            intervals.append(interval)
            if len(intervals) > 20:
                intervals.pop(0)

        self.host_last_request_time[host] = timestamp
        self.host_request_times.setdefault(host, []).append(timestamp)

    # ------------------------------------------------------------------
    # Основной обработчик mitmproxy
    # ------------------------------------------------------------------
    def response(self, flow: http.HTTPFlow) -> None:
        self.total_responses_seen += 1

        try:
            self._handle_response(flow)
        except Exception as e:
            ctx.log.error(f"[RealtimeDetector] Ошибка обработки {flow.request.pretty_url}: {e}")
            with open("data/raw/realtime_addon_errors.log", "a", encoding="utf-8") as f:
                f.write(f"\n--- {datetime.now(timezone.utc).isoformat()} ---\n")
                f.write(traceback.format_exc())

    def _handle_response(self, flow: http.HTTPFlow) -> None:
        request = flow.request
        response = flow.response
        host = request.pretty_host
        url = request.pretty_url
        timestamp = datetime.now(timezone.utc)

        server_ip = None
        if flow.server_conn is not None and flow.server_conn.peername:
            server_ip = flow.server_conn.peername[0]

        cert_issuer = None
        if flow.server_conn and flow.server_conn.certificate_list:
            try:
                cert_issuer = str(flow.server_conn.certificate_list[0].issuer)
            except Exception:
                pass

        # --- Слой 1 ---
        sec_fetch_dest = request.headers.get("sec-fetch-dest")
        layer1_result = self.check_layer1(url, sec_fetch_dest)
        if layer1_result and layer1_result["is_alert"]:
            self.total_alerts_layer1 += 1
            reason = f"Вероятность фишинга: {layer1_result['phishing_probability']:.0%}"
            ctx.log.alert(f"[ТРЕВОГА — Слой 1] {url}\n    {reason}")
            self._write_alert("layer1", "high", host, url, reason)

        # --- Правила: IP/сертификат ---
        ip_cert_result = self.check_ip_cert(host, server_ip, cert_issuer)
        if ip_cert_result and ip_cert_result["is_alert"]:
            self.total_alerts_rules_cert += 1
            ctx.log.alert(f"[ТРЕВОГА — IP/сертификат] {host}\n    {ip_cert_result['reason']}")
            self._write_alert("ip_cert", "high", host, url, ip_cert_result["reason"])

        # --- Правила: всплеск/маячок ---
        burst_result = self.check_burst_beacon(host, timestamp)
        if burst_result and burst_result["is_alert"]:
            self.total_alerts_rules_burst += 1
            ctx.log.alert(f"[ТРЕВОГА — всплеск/маячок] {host}\n    {burst_result['reason']}")
            self._write_alert("burst_beacon", "high", host, url, burst_result["reason"])
        self._update_burst_state(host, timestamp)

        # --- Обычное логирование трафика (как в proxy_addon.py) ---
        event = {
            "timestamp": timestamp.isoformat(),
            "method": request.method,
            "url": url,
            "host": host,
            "status_code": response.status_code if response else None,
            "server_ip": server_ip,
            "cert_issuer": cert_issuer,
        }
        with open(self.output_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def done(self) -> None:
        ctx.log.info(
            f"[RealtimeDetector] Итого: обработано={self.total_responses_seen}, "
            f"тревог Слой1={self.total_alerts_layer1}, "
            f"тревог IP/сертификат={self.total_alerts_rules_cert}, "
            f"тревог всплеск/маячок={self.total_alerts_rules_burst}"
        )


addons = [RealtimeThreatDetector()]