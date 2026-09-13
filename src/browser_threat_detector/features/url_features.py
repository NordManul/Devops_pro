"""
Часть 1 (правила/признаки для ML) — лексические признаки URL и домена.

Считаются напрямую из самой строки URL, без обращения к интернету
(WHOIS — отдельно, он медленный и требует сети). Эти же признаки потом
применяются как к обучающему датасету (PhiUSIIL), так и к live-трафику
из proxy_log.jsonl — код единый.
"""

import re
import math
import ipaddress
from urllib.parse import urlparse

import tldextract

# Офлайн-режим: используем встроенный snapshot списка доменных зон вместо
# попытки скачать свежий список при каждом запуске (медленно, требует сети,
# и не нужно для наших целей — список зон меняется редко).
_tld_extractor = tldextract.TLDExtract(suffix_list_urls=())


SUSPICIOUS_KEYWORDS = [
    "login", "verify", "secure", "account", "bank", "update",
    "confirm", "signin", "password", "billing", "suspended",
]

URL_SHORTENERS = [
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd",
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

    features = {
        "url_length": len(url),
        "domain_length": len(full_domain),
        "path_length": len(path),
        "query_length": len(query),

        "num_dots": url.count("."),
        "num_hyphens": url.count("-"),
        "num_at_signs": url.count("@"),
        "num_digits": sum(c.isdigit() for c in url),
        "digit_ratio": sum(c.isdigit() for c in url) / len(url) if url else 0,

        "subdomain_count": subdomain_count,
        "has_ip_instead_of_domain": int(has_ip_instead_of_domain(hostname)),

        "domain_entropy": shannon_entropy(domain),

        "is_https": int(parsed.scheme == "https"),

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