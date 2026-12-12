"""
Часть 1 (правила/признаки для ML) — лексические признаки URL и домена.

Считаются напрямую из самой строки URL, без обращения к интернету
(WHOIS — отдельно, он медленный и требует сети). Эти же признаки потом
применяются как к обучающему датасету (PhiUSIIL), так и к live-трафику
из proxy_log.jsonl — код единый.
"""

import ipaddress
import math
from urllib.parse import urlparse

import tldextract

# Офлайн-режим: используем встроенный snapshot списка доменных зон вместо
# попытки скачать свежий список при каждом запуске (медленно, требует сети,
# и не нужно для наших целей — список зон меняется редко).
_tld_extractor = tldextract.TLDExtract(cache_dir=None, suffix_list_urls=())


SUSPICIOUS_KEYWORDS = [
    "login",
    "verify",
    "secure",
    "account",
    "bank",
    "update",
    "confirm",
    "signin",
    "password",
    "billing",
    "suspended",
]

URL_SHORTENERS = [
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "goo.gl",
    "ow.ly",
    "is.gd",
]


def shannon_entropy(s: str) -> float:
    """
    Энтропия Шеннона строки — мера "случайности" символов.
    Высокая энтропия у домена (например, случайный набор символов
    вроде DGA-доменов вредоносного ПО) — подозрительный признак.
    """
    if not s:
        return 0.0

    freq = {}
    for char in s:
        freq[char] = freq.get(char, 0) + 1

    length = len(s)
    entropy = 0.0
    for count in freq.values():
        p = count / length
        entropy -= p * math.log2(p)

    return entropy


def has_ip_instead_of_domain(hostname: str) -> bool:
    """True, если вместо доменного имени используется голый IP-адрес."""
    if not hostname:
        return False
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return False


def extract_url_features(url: str) -> dict:
    """
    Извлекает набор лексических признаков из URL. Возвращает словарь,
    готовый стать строкой в DataFrame для обучения/инференса модели.

    КЛЮЧЕВОЙ ПРИНЦИП (установлен диагностикой на реальных данных):
    домен и ПЕРВЫЙ сегмент пути ("маршрут", например /wiki/, /dp/,
    /product/) несут содержательный лексический сигнал — именно так
    выглядят структурные признаки фишинга (login, verify и т.п.).
    А вот ВСЁ, что идёт дальше (конкретное название статьи, ID товара,
    номер заказа) — по сути случайный идентификатор конкретного
    ресурса, которых у одного легитimного домена могут быть миллионы
    разных вариантов (Wikipedia — миллионы статей, Amazon — миллионы
    товаров). Подробные посимвольные признаки (число цифр, дефисов,
    точек) считаются ТОЛЬКО по "домен + первый сегмент пути" — не по
    всему URL. Иначе ID товара вроде "B08N5WRWNW" или номер станции
    РЖД "9353" ошибочно увеличивают "похожесть на фишинг" точно так
    же, как обфусцированный путь настоящей атаки — хотя по смыслу это
    совершенно разные вещи.

    "Хвост" (всё после первого сегмента пути + query) не игнорируется
    полностью, но представлен только ГРУБО (есть/нет, диапазон длины)
    — не даёт модели зацепиться за случайные детали конкретного
    ресурса.
    """
    if not url or not isinstance(url, str):
        url = ""

    parsed = urlparse(url if "://" in url else f"http://{url}")
    hostname = parsed.hostname or ""

    ext = _tld_extractor(url)
    domain = ext.domain or ""
    suffix = ext.suffix or ""
    subdomain = ext.subdomain or ""

    full_domain = f"{domain}.{suffix}" if suffix else domain

    path = parsed.path or ""
    query = parsed.query or ""

    subdomain_count = len(subdomain.split(".")) if subdomain else 0

    # --- Разбор пути на "маршрут" (первый сегмент) и "хвост" (остальное) ---
    path_segments = [s for s in path.split("/") if s]
    first_segment = path_segments[0] if path_segments else ""
    tail_segments = path_segments[1:]
    tail = "/".join(tail_segments)
    tail_full = f"{tail}?{query}" if query else tail  # хвост + query вместе

    # "Маршрут" — то, что действительно детально анализируем посимвольно
    route_string = f"{full_domain}/{first_segment}"

    tail_length = len(tail_full)
    if tail_length == 0:
        tail_length_bucket = 0
    elif tail_length < 20:
        tail_length_bucket = 1
    elif tail_length < 60:
        tail_length_bucket = 2
    else:
        tail_length_bucket = 3

    features = {
        "url_length": len(url),
        "domain_length": len(full_domain),
        "route_length": len(route_string),
        "has_deep_path": int(len(path_segments) > 1),
        "has_query": int(bool(query)),
        "tail_length_bucket": tail_length_bucket,
        # Посимвольные признаки — ТОЛЬКО по маршруту (домен + первый
        # сегмент пути), не по хвосту с произвольным ID/названием
        "num_dots": route_string.count("."),
        "num_hyphens": route_string.count("-"),
        "num_at_signs": url.count("@"),  # @ в URL подозрителен где угодно
        "num_digits": sum(c.isdigit() for c in route_string),
        "digit_ratio": (
            sum(c.isdigit() for c in route_string) / len(route_string)
            if route_string
            else 0
        ),
        "subdomain_count": subdomain_count,
        "has_ip_instead_of_domain": int(has_ip_instead_of_domain(hostname)),
        "domain_entropy": shannon_entropy(domain),
        "is_https": int(parsed.scheme == "https"),
        # Ключевые слова — сканируем ВЕСЬ URL, позиция не важна
        # (login/verify подозрительны и в маршруте, и в хвосте)
        "has_suspicious_keyword": int(
            any(kw in url.lower() for kw in SUSPICIOUS_KEYWORDS)
        ),
        "suspicious_keyword_count": sum(
            1 for kw in SUSPICIOUS_KEYWORDS if kw in url.lower()
        ),
        "is_url_shortener": int(
            any(shortener in full_domain for shortener in URL_SHORTENERS)
        ),
        "tld": suffix,
    }

    return features
