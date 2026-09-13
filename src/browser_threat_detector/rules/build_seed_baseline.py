"""
Строит ГЛОБАЛЬНЫЙ seed-baseline с сайтов доверенных организаций —
решает проблему "холодного старта": в момент первого включения
прокси у personal baseline (domain_baseline.json) ещё нет вообще
никаких данных, и любой домен выглядит "незнакомым".

ИСТОЧНИК ДОМЕНОВ: Wikidata (через fetch_trusted_organizations.py) —
систематический запрос организаций (банки, университеты, госагентства,
СМИ, авиакомпании и т.д.), у которых есть официальный сайт (свойство
P856). Каждая такая запись уже прошла минимальный порог значимости для
попадания в Wikidata — это и есть критерий доверенности, в отличие от
голого рейтинга по трафику (Tranco), который не разбирает, легитимный
сайт или нет.

Результат кэшируется на диск (data/external/trusted_organizations.json) —
SPARQL-запрос к Wikidata не выполняется заново при каждом запуске
сборщика трафика, только когда кэш отсутствует или явно обновляется
флагом --refresh.

Для каждого домена IP и сертификат получаются НАПРЯМУЮ через обычное
сетевое соединение (DNS + TLS handshake) — без mitmproxy и без
открытия браузера.

Запуск (из корня проекта):
    python src/browser_threat_detector/rules/build_seed_baseline.py
    python src/browser_threat_detector/rules/build_seed_baseline.py --top 300
    python src/browser_threat_detector/rules/build_seed_baseline.py --refresh
"""

import argparse
import json
import socket
import ssl
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from browser_threat_detector.rules.ip_lookup import get_ip_organization, load_cache, save_cache
from browser_threat_detector.rules.fetch_trusted_organizations import fetch_trusted_organizations
from browser_threat_detector.utils.io import load_config


TLS_TIMEOUT_SECONDS = 5
DEFAULT_TOP_N = 100
DEFAULT_LIMIT_PER_CATEGORY = 100

TRUSTED_ORGS_CACHE_FILENAME = "trusted_organizations.json"

# Резервный список — используется, ТОЛЬКО если Wikidata недоступна
# (нет интернета и т.п.) И кэша тоже ещё нет, чтобы скрипт не падал
# полностью, а хотя бы дал минимальный работающий seed.
FALLBACK_DOMAINS = [
    "google.com", "wikipedia.org", "github.com", "yandex.ru",
]


def get_trusted_domains(cache_dir: str, limit_per_category: int, refresh: bool = False) -> list:
    """
    Возвращает список доменов доверенных организаций — из кэша, если
    он есть (и не запрошено принудительное обновление флагом refresh),
    иначе запрашивает Wikidata заново и сохраняет результат в кэш.
    """
    cache_path = Path(cache_dir) / TRUSTED_ORGS_CACHE_FILENAME

    if cache_path.exists() and not refresh:
        with open(cache_path, "r", encoding="utf-8") as f:
            domains = json.load(f)
        print(f"Загружен список доверенных организаций из кэша: {len(domains)} доменов "
              f"({cache_path})")
        return domains

    print("Запрашиваю Wikidata заново (кэш отсутствует или запрошено обновление)...")
    try:
        domains = fetch_trusted_organizations(limit_per_category)
    except Exception as e:
        print(f"Не удалось получить список от Wikidata ({type(e).__name__}: {e}).")
        if cache_path.exists():
            print("Использую устаревший кэш вместо этого.")
            with open(cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        print(f"Кэша тоже нет. Использую резервный список из {len(FALLBACK_DOMAINS)} доменов.")
        return FALLBACK_DOMAINS

    if not domains:
        print("Wikidata вернула пустой список.")
        if cache_path.exists():
            print("Использую существующий кэш вместо этого.")
            with open(cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return FALLBACK_DOMAINS

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(domains, f, ensure_ascii=False, indent=2)

    print(f"Получено и закэшировано {len(domains)} доменов доверенных организаций")
    return domains


def get_popular_domains(top_n: int, refresh: bool = False) -> list:
    """
    Возвращает не более top_n доменов доверенных организаций.
    """
    config = load_config()
    cache_dir = str(Path(config["paths"]["external_dataset"]).parent)

    all_domains = get_trusted_domains(cache_dir, DEFAULT_LIMIT_PER_CATEGORY, refresh)
    result = all_domains[:top_n]

    print(f"Используется {len(result)} доменов (из {len(all_domains)} доступных)")

    return result


def fetch_ip_and_cert(hostname: str) -> dict:
    """
    Подключается к домену напрямую (DNS + TLS handshake), не открывая
    браузер и не используя прокси. Возвращает IP и данные сертификата.
    Возвращает None в случае ошибки — просто пропускаем такой домен.
    """
    try:
        context = ssl.create_default_context()

        with socket.create_connection((hostname, 443), timeout=TLS_TIMEOUT_SECONDS) as sock:
            ip = sock.getpeername()[0]
            with context.wrap_socket(sock, server_hostname=hostname) as ssock:
                cert = ssock.getpeercert()
                issuer = dict(x[0] for x in cert.get("issuer", []))
                issuer_org = issuer.get("organizationName", "Unknown")

        return {"ip": ip, "issuer_org": issuer_org}

    except (socket.error, ssl.SSLError, OSError, TimeoutError) as e:
        print(f"  Не удалось подключиться к {hostname}: {e}")
        return None


def build_seed_baseline(domains: list, rdap_cache: dict) -> dict:
    """
    Для каждого домена получает IP, издателя сертификата и (через RDAP)
    владельца сети. Возвращает словарь в формате, совместимом с
    personal domain_baseline.json.
    """
def load_existing_seed(output_path: str) -> dict:
    """Загружает уже собранный seed_baseline.json с прошлых запусков (если есть)."""
    path = Path(output_path)
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def save_seed(output_path: str, seed: dict) -> None:
    """Сохраняет seed на диск сразу после каждого домена — прогресс не
    теряется при прерывании скрипта (Ctrl+C, обрыв сети и т.п.)."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(seed, f, ensure_ascii=False, indent=2)


def build_seed_baseline(domains: list, rdap_cache: dict, existing_seed: dict,
                         output_path: str) -> dict:
    """
    Для каждого домена получает IP, издателя сертификата и (через RDAP)
    владельца сети — но ТОЛЬКО если домена ещё нет в existing_seed
    (т.е. он ещё не был успешно собран на прошлых запусках). Результат
    сохраняется после каждого домена, чтобы повторные запуски не
    дублировали уже сделанную работу, а прогресс не терялся при
    прерывании скрипта.
    """
    seed = dict(existing_seed)  # начинаем с того, что уже было собрано раньше

    already_done = sum(1 for d in domains if d in existing_seed)
    to_process = [d for d in domains if d not in existing_seed]

    print(f"Уже собрано ранее: {already_done} из {len(domains)}")
    print(f"Будет обработано в этом запуске: {len(to_process)}")

    for i, domain in enumerate(to_process, start=1):
        print(f"[{i}/{len(to_process)}] Обрабатываю {domain}...")
        result = fetch_ip_and_cert(domain)

        if result is None:
            # Не сохраняем неудачу как "готово" — при следующем запуске
            # этот домен попробуется снова (в отличие от collect_seed_traffic.py,
            # тут нет смысла считать попытки — сама проверка IP/сертификата
            # дешёвая, повторить её на следующем запуске не накладно).
            continue

        ip = result["ip"]
        issuer_org = result["issuer_org"]

        network_org = get_ip_organization(ip, rdap_cache)

        seed[domain] = {
            "known_ips": [ip],
            "known_issuers": [issuer_org],
            "known_network_orgs": [network_org] if network_org else [],
            "source": "wikidata_trusted_orgs",
        }

        # Сохраняем сразу после каждого домена
        save_seed(output_path, seed)

    return seed


def main():
    parser = argparse.ArgumentParser(description="Построение глобального seed-baseline")
    parser.add_argument("--top", type=int, default=DEFAULT_TOP_N,
                         help=f"Сколько доменов обработать (по умолчанию {DEFAULT_TOP_N})")
    parser.add_argument("--refresh", action="store_true",
                         help="Принудительно обновить список из Wikidata, игнорируя кэш")
    args = parser.parse_args()

    config = load_config()

    output_path = Path(config["paths"]["external_dataset"]).parent / "seed_baseline.json"
    rdap_cache_path = str(Path(config["paths"]["processed_dir"]) / "rdap_cache.json")

    rdap_cache = load_cache(rdap_cache_path)
    existing_seed = load_existing_seed(str(output_path))

    domains = get_popular_domains(args.top, args.refresh)
    seed = build_seed_baseline(domains, rdap_cache, existing_seed, str(output_path))

    save_cache(rdap_cache_path, rdap_cache)
    save_seed(str(output_path), seed)  # финальное сохранение (на случай, если process не сохранял по ходу — но это уже подстраховка)

    print(f"\nSeed-baseline построен для {len(seed)} доменов")
    print(f"Сохранён в {output_path}")


if __name__ == "__main__":
    main()