"""
Определение владельца сети (организации) по IP-адресу через публичный
протокол RDAP (Registration Data Access Protocol) — открытая замена WHOIS.

Используется в правилах (domain_baseline.py): если у домена появился
новый, ранее не виденный IP, мы можем спросить "а тот же ли это
владелец сети, что и раньше?", не полагаясь только на собственную
историю наблюдений.

Используется единая глобальная точка входа rdap.org, которая сама
определяет нужный региональный регистратор (RIPE/ARIN/APNIC/LACNIC/AFRINIC)
по конкретному IP.

Результаты кэшируются на диск, чтобы не делать повторные сетевые
запросы для одного и того же IP при каждом запуске.
"""

import json
import requests
from pathlib import Path
from typing import Optional


RDAP_TIMEOUT_SECONDS = 5


def load_cache(cache_path: str) -> dict:
    path = Path(cache_path)
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def save_cache(cache_path: str, cache: dict) -> None:
    path = Path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def _extract_org_from_vcard(vcard_array) -> Optional[str]:
    if not vcard_array or len(vcard_array) < 2:
        return None

    properties = vcard_array[1]
    org_value = None
    fn_value = None

    for prop in properties:
        if not isinstance(prop, list) or len(prop) < 4:
            continue
        prop_name = prop[0]
        prop_value = prop[3]
        if prop_name == "org" and isinstance(prop_value, str):
            org_value = prop_value
        elif prop_name == "fn" and isinstance(prop_value, str):
            fn_value = prop_value

    return org_value or fn_value


def parse_rdap_response(data: dict) -> Optional[str]:
    for entity in data.get("entities", []):
        org_name = _extract_org_from_vcard(entity.get("vcardArray"))
        if org_name:
            return org_name

    netname = data.get("name")
    if netname:
        return netname

    return data.get("handle")


def get_ip_organization(ip: str, cache: dict, timeout: int = RDAP_TIMEOUT_SECONDS) -> Optional[str]:
    """
    Возвращает название организации-владельца для данного IP, либо None,
    если определить не удалось (сеть недоступна, таймаут, битый ответ).
    None означает "не удалось проверить", а не "подозрительно".
    """
    if ip in cache:
        return cache[ip]

    url = f"https://rdap.org/ip/{ip}"

    try:
        response = requests.get(
            url,
            timeout=timeout,
            headers={"Accept": "application/rdap+json"},
        )
        response.raise_for_status()
        data = response.json()
        org = parse_rdap_response(data)
    except (requests.RequestException, ValueError, KeyError):
        org = None

    cache[ip] = org
    return org