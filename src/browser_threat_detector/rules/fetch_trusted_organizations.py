"""
Систематическое получение списка доверенных организаций с сайтами —
через Wikidata, а не вручную по одной.

Идея: Wikidata хранит структурированное свойство "official website"
(P856) у организаций — компаний, банков, госагентств, университетов,
СМИ и т.д. Каждая такая запись прошла минимальный порог значимости для
попадания в Wikidata (не спам, не однодневка) — это и есть наш критерий
"доверенности", в отличие от голого рейтинга по трафику (Tranco),
который не разбирает, легитимный сайт или нет.

Сортировка по "заметности" (wikibase:sitelinks — количество языковых
версий Wikipedia, где есть статья об организации) — грубая, но рабочая
замена "популярности": чем больше языков охватывает статья, тем
известнее организация.

Запуск (из корня проекта):
    python src/browser_threat_detector/rules/fetch_trusted_organizations.py
"""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


SPARQL_ENDPOINT = "https://query.wikidata.org/sparql"
REQUEST_TIMEOUT_SECONDS = 30

# Категории организаций (Wikidata QID) — каждая даёт свой SPARQL-запрос.
# Можно добавлять свои категории по тому же принципу.
ORGANIZATION_CATEGORIES = {
    "bank": "Q22687",
    "university": "Q3918",
    "newspaper": "Q11032",
    "government_agency": "Q327333",
    "airline": "Q46970",
    "television_station": "Q1616075",
    "public_company": "Q891723",
    "non_profit_organization": "Q163740",
    "insurance_company": "Q1327375",
    "social_networking_service": "Q3220391",
    "software_company": "Q1058914",
    "telecommunications_company": "Q1149954",
    "pharmaceutical_company": "Q507619",
    "automobile_manufacturer": "Q786820",
    "hospital": "Q16917",
    "research_institute": "Q31855",
}

# Тот же защитный keyword-фильтр, что и в build_seed_baseline.py —
# дешёвая подстраховка на случай, если в Wikidata попадётся что-то
# неуместное (маловероятно, но лучше перестраховаться).
SAFETY_EXCLUDED_KEYWORDS = [
    "bet", "casino", "poker", "gambl", "porn", "xxx", "adult",
]


def build_sparql_query(category_qid: str, limit: int) -> str:
    """Строит SPARQL-запрос для одной категории организаций."""
    return f"""
    SELECT DISTINCT ?org ?orgLabel ?website ?sitelinks WHERE {{
      ?org wdt:P31 wd:{category_qid} .
      ?org wdt:P856 ?website .
      ?org wikibase:sitelinks ?sitelinks .
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,ru" }}
    }}
    ORDER BY DESC(?sitelinks)
    LIMIT {limit}
    """


def extract_domain(url: str) -> str:
    """Достаёт домен из полного URL официального сайта (убирает www., путь и т.п.)."""
    parsed = urlparse(url)
    domain = parsed.netloc or parsed.path.split("/")[0]
    if domain.startswith("www."):
        domain = domain[4:]
    return domain.lower()


def is_safety_excluded(domain: str) -> bool:
    """Дешёвая защитная проверка — вряд ли сработает на Wikidata-данных,
    но лучше перестраховаться."""
    domain_lower = domain.lower()
    return any(keyword in domain_lower for keyword in SAFETY_EXCLUDED_KEYWORDS)


def query_category(category_qid: str, limit: int) -> list:
    """
    Выполняет один SPARQL-запрос к Wikidata для заданной категории.
    Возвращает список доменов. При ошибке сети/запроса — пустой список
    (не должно ронять весь сбор из-за одной неудавшейся категории).
    """
    query = build_sparql_query(category_qid, limit)

    try:
        response = requests.get(
            SPARQL_ENDPOINT,
            params={"query": query, "format": "json"},
            headers={"User-Agent": "browser-threat-detector-seed-collector/1.0"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as e:
        print(f"  Ошибка запроса к Wikidata для категории {category_qid}: {e}")
        return []

    return parse_sparql_response(data)


def parse_sparql_response(data: dict) -> list:
    """
    Разбирает JSON-ответ SPARQL-запроса в список доменов.
    Формат ответа Wikidata стандартный: data["results"]["bindings"] —
    список строк результата, каждая строка — словарь переменная->значение.
    """
    domains = []

    bindings = data.get("results", {}).get("bindings", [])
    for row in bindings:
        website_url = row.get("website", {}).get("value")
        if not website_url:
            continue

        domain = extract_domain(website_url)
        if not domain:
            continue

        if is_safety_excluded(domain):
            continue

        domains.append(domain)

    return domains


def fetch_trusted_organizations(limit_per_category: int = 100) -> list:
    """
    Запрашивает Wikidata по всем категориям организаций, объединяет
    результаты, убирает дубликаты доменов. Возвращает плоский список.
    """
    all_domains = []

    for category_name, category_qid in ORGANIZATION_CATEGORIES.items():
        print(f"Запрашиваю категорию '{category_name}' (Wikidata {category_qid})...")
        domains = query_category(category_qid, limit_per_category)
        print(f"  Получено доменов: {len(domains)}")
        all_domains.extend(domains)

    # Убираем дубликаты, сохраняя порядок первого появления
    seen = set()
    unique_domains = []
    for domain in all_domains:
        if domain not in seen:
            seen.add(domain)
            unique_domains.append(domain)

    return unique_domains


def main():
    parser = argparse.ArgumentParser(
        description="Систематический сбор доверенных организаций через Wikidata"
    )
    parser.add_argument("--limit-per-category", type=int, default=100,
                         help="Сколько организаций максимум запрашивать на каждую категорию")
    parser.add_argument("--output", type=str, default="data/external/trusted_organizations.json",
                         help="Куда сохранить итоговый список")
    args = parser.parse_args()

    domains = fetch_trusted_organizations(args.limit_per_category)

    print(f"\nВсего уникальных доменов доверенных организаций: {len(domains)}")

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(domains, f, ensure_ascii=False, indent=2)

    print(f"Сохранено в {output_path}")


if __name__ == "__main__":
    main()