"""
mitmproxy-аддон: логирует HTTP(S)-трафик в JSON.

РАСШИРЕННАЯ ВЕРСИЯ — добавлены поля, которые видны во вкладке Network
браузерных DevTools (F12), но раньше не собирались:

  - http_version: протокол (HTTP/1.1 vs HTTP/2) — понижение протокола
    у обычно h2-сайта может быть слабым сигналом
  - security-заголовки (HSTS, CSP, X-Frame-Options) — их отсутствие
    типично для наспех сделанных фишинговых клонов
  - CORS-заголовки — слишком разрешительная конфигурация
    (Access-Control-Allow-Origin: * вместе с Allow-Credentials: true)
    — известная ошибка конфигурации безопасности
  - cookies без Secure/HttpOnly флагов — небрежная реализация
  - mixed_content: HTTP-ресурс, подгруженный с HTTPS-страницы

Запуск (из корня проекта):
    mitmdump -s src/browser_threat_detector/ingestion/proxy_addon.py
"""

import json
import traceback
from datetime import datetime, timezone
from pathlib import Path

from mitmproxy import http, ctx


SECURITY_HEADERS = [
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
]


class ThreatLoggerAddon:
    def __init__(self):
        self.output_path = Path("data/raw/proxy_log.jsonl")
        self.error_log_path = Path("data/raw/proxy_addon_errors.log")
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        self.redirect_chains = {}

        self.total_responses_seen = 0
        self.total_logged = 0
        self.total_errors = 0

    def response(self, flow: http.HTTPFlow) -> None:
        self.total_responses_seen += 1

        try:
            event = self._build_event(flow)
            self._append_to_log(event)
            self.total_logged += 1
        except Exception as e:
            self.total_errors += 1
            self._log_error(flow, e)
            ctx.log.error(
                f"[ThreatLoggerAddon] Ошибка обработки {flow.request.pretty_url}: {e}"
            )

    def done(self) -> None:
        ctx.log.info(
            f"[ThreatLoggerAddon] Итого: обработано ответов={self.total_responses_seen}, "
            f"успешно залогировано={self.total_logged}, ошибок={self.total_errors}"
        )

    def _build_event(self, flow: http.HTTPFlow) -> dict:
        request = flow.request
        response = flow.response

        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "method": request.method,
            "url": request.pretty_url,
            "host": request.pretty_host,
            "status_code": response.status_code if response else None,
            "response_size": len(response.content) if response and response.content else 0,
            "content_type": response.headers.get("content-type", "") if response else "",
            "user_agent": request.headers.get("user-agent", ""),
            "referrer": request.headers.get("referer", ""),
        }

        # --- IP-адрес сервера ---
        server_ip = None
        if flow.server_conn is not None:
            peername = flow.server_conn.peername
            if peername is not None:
                server_ip = peername[0]
        event["server_ip"] = server_ip

        # --- TLS-сертификат ---
        event.update(self._extract_tls_info(flow))

        # --- Редиректы ---
        event["redirect_chain"] = self._track_redirect(flow)

        # --- НОВОЕ: HTTP-протокол ---
        event["http_version"] = request.http_version

        # --- НОВОЕ: security-заголовки ---
        event.update(self._extract_security_headers(response))

        # --- НОВОЕ: CORS-заголовки ---
        event.update(self._extract_cors_info(response))

        # --- НОВОЕ: атрибуты cookies ---
        event.update(self._extract_cookie_flags(response))

        # --- НОВОЕ: mixed content (HTTP-ресурс на HTTPS-странице) ---
        event["is_mixed_content"] = self._check_mixed_content(request)

        return event

    def _extract_tls_info(self, flow: http.HTTPFlow) -> dict:
        tls_info = {
            "tls_version": None,
            "cert_issuer": None,
            "cert_fingerprint_sha256": None,
        }

        server_conn = flow.server_conn
        if server_conn is None:
            return tls_info

        tls_info["tls_version"] = server_conn.tls_version

        cert_list = server_conn.certificate_list
        if not cert_list:
            return tls_info

        cert = cert_list[0]

        try:
            tls_info["cert_issuer"] = str(cert.issuer)
        except Exception as e:
            ctx.log.warn(f"[ThreatLoggerAddon] Не удалось прочитать issuer: {e}")

        try:
            fingerprint_bytes = cert.fingerprint()
            tls_info["cert_fingerprint_sha256"] = fingerprint_bytes.hex()
        except Exception as e:
            ctx.log.warn(f"[ThreatLoggerAddon] Не удалось прочитать fingerprint: {e}")

        return tls_info

    def _track_redirect(self, flow: http.HTTPFlow) -> list:
        response = flow.response
        current_url = flow.request.pretty_url

        chain = self.redirect_chains.get(current_url, [current_url])

        if response and 300 <= response.status_code < 400:
            location = response.headers.get("location", "")
            if location:
                self.redirect_chains[location] = chain + [location]

        return chain if len(chain) > 1 else []

    def _extract_security_headers(self, response) -> dict:
        """
        Проверяет наличие заголовков, которые легитимные сайты обычно
        выставляют, а наспех сделанные фишинговые клоны — часто нет.
        Каждый флаг — просто "есть/нет", без оценки содержимого
        (даже наличие говорит о некоторой зрелости настройки сервера).
        """
        result = {f"has_{h.replace('-', '_')}": False for h in SECURITY_HEADERS}

        if response is None:
            return result

        for header in SECURITY_HEADERS:
            key = f"has_{header.replace('-', '_')}"
            result[key] = header in response.headers

        return result

    def _extract_cors_info(self, response) -> dict:
        """
        Проверяет классическую ошибку конфигурации: разрешить запросы
        с любого источника (*) вместе с разрешением передавать credentials —
        по спецификации это вообще не должно работать одновременно,
        но встречается на плохо настроенных/поддельных серверах.
        """
        result = {
            "cors_allow_origin": None,
            "cors_wildcard_with_credentials": False,
        }

        if response is None:
            return result

        allow_origin = response.headers.get("access-control-allow-origin")
        allow_credentials = response.headers.get("access-control-allow-credentials", "").lower()

        result["cors_allow_origin"] = allow_origin
        result["cors_wildcard_with_credentials"] = (
            allow_origin == "*" and allow_credentials == "true"
        )

        return result

    def _extract_cookie_flags(self, response) -> dict:
        """
        Смотрит на заголовки Set-Cookie: считает, сколько из них НЕ имеют
        флагов Secure/HttpOnly — небрежная реализация, типичная для
        наспех сделанных клонов страниц входа.
        """
        result = {
            "cookies_set_count": 0,
            "cookies_missing_secure_count": 0,
            "cookies_missing_httponly_count": 0,
        }

        if response is None:
            return result

        set_cookie_headers = response.headers.get_all("set-cookie")
        result["cookies_set_count"] = len(set_cookie_headers)

        for cookie_header in set_cookie_headers:
            lower = cookie_header.lower()
            if "secure" not in lower:
                result["cookies_missing_secure_count"] += 1
            if "httponly" not in lower:
                result["cookies_missing_httponly_count"] += 1

        return result

    def _check_mixed_content(self, request) -> bool:
        """
        True, если текущий запрос идёт по HTTP, а страница, с которой
        он инициирован (referrer), была загружена по HTTPS — классический
        mixed content, который сам браузер помечает предупреждением.
        """
        referrer = request.headers.get("referer", "")
        current_url = request.pretty_url

        return referrer.startswith("https://") and current_url.startswith("http://")

    def _append_to_log(self, event: dict) -> None:
        with open(self.output_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def _log_error(self, flow: http.HTTPFlow, exc: Exception) -> None:
        with open(self.error_log_path, "a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.now(timezone.utc).isoformat()} ---\n")
            f.write(f"URL: {flow.request.pretty_url}\n")
            f.write(traceback.format_exc())
            f.write("\n")


addons = [ThreatLoggerAddon()]