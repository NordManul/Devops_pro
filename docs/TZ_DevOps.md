# Техническое задание

> Исходный черновик. Актуальные команды и контракт API описаны в [README](../README.md).
## Итоговый проект по дисциплине «DevOps»: DevOps-процесс для REST-сервиса «Browser Threat Detector API»

| | |
|---|---|
| **Репозиторий** | `github.com/участник проекта/ML-Project-Logs` (сейчас приватный, к сдаче должен стать публичным) |
| **Локальная копия** | `<корень-репозитория>` |
| **Исполнитель** | участник проекта (индивидуально) |
| **Язык / стек** | Python 3.13, scikit-learn, FastAPI, Docker, GitHub Actions, Prometheus, Grafana, JMeter |
| **Версия ТЗ** | 1.0 от 02.11.2026 |

---

## 1. Цель

Превратить существующий исследовательский ML-проект по детекции угроз в браузерном трафике в **REST-сервис проверки ссылок на фишинг** и построить вокруг него полный DevOps-процесс:

> изменение кода → CI (линтер + тесты) → сборка и публикация версионированного Docker-образа → запуск через Docker Compose → мониторинг в Prometheus/Grafana → нагрузочное тестирование.

Основная оценка идёт за DevOps-часть. ML-часть уже готова и в рамках курса не дорабатывается, а только упаковывается в сервис.

**Практическая ценность сервиса:** пользователь (или другое приложение, например бот, почтовый фильтр, расширение браузера) отправляет ссылку и мгновенно получает оценку вероятности фишинга. Проверка идёт только по тексту URL, без перехода по ссылке, поэтому она безопасна и не требует сети.

---

## 2. Что имеем: исходное состояние проекта

### 2.1. Суть проекта

`ML-Project-Logs` (пакет `browser_threat_detector`) — система детекции угроз в трафике браузера, которая сочетает детерминированные правила и обучаемые модели. Детекция идёт в три слоя:

| Слой | Что делает | Технология | Состояние | Метрики |
|---|---|---|---|---|
| **1. Ссылка** | Классифицирует URL как фишинг или легитимный по тексту ссылки: тайпсквоттинг, маркеры `login/verify/secure`, DGA-домены, IP вместо домена, сокращатели | Random Forest (200 деревьев, `max_depth=20`), 18 лексических признаков + one-hot по TLD | ✅ Работает, модель обучена | ROC-AUC 0.9988, Precision/Recall ≈ 0.99–1.00, FPR ≈ 0.56% (test 47 159 URL) |
| **2. IP / сертификат** | Сверяет IP и TLS-сертификат домена с накопленным профилем и детектирует MITM | Детерминированные правила, RDAP | ✅ Работает на личном трафике | 0 high-срабатываний на 263 288 реальных событиях после калибровки |
| **3. Поведение** | Детектирует всплески и маячки (beaconing), статистически нетипичные сессии | Правило burst/beacon + Isolation Forest | ✅ Правило работает в real-time, модель только в batch-режиме | Правило: 0 FP на реальном трафике, 100% на синтетике |

**Для REST-сервиса используется Слой 1.** Это единственный слой, который:
- работает по одной строке URL без истории пользователя;
- **полностью офлайн**: `tldextract` настроен без загрузки списка зон из сети;
- не требует личных данных (история браузера, прокси-лог).

Слои 2 и 3 остаются исследовательской частью проекта и в сервис не входят (см. раздел 4).

### 2.2. Ключевые компоненты Слоя 1, на которых строится сервис

| Файл | Роль | Готовность для API |
|---|---|---|
| `src/browser_threat_detector/features/url_features.py` | `extract_url_features(url) -> dict`: 18 признаков + `tld`. Работает без сети | ✅ Используется как есть |
| `src/browser_threat_detector/rules/predict_url.py` | `load_model()`, `predict_url(url, pipeline) -> {"url", "label", "phishing_probability"}` | ⚠️ Порог 0.5 зашит в коде, не берётся из `config.yaml` |
| `src/browser_threat_detector/rules/train_url_classifier.py` | Обучение на PhiUSIIL с аугментацией (Wikidata + whitelist), сохранение `models/model.pkl` через `pickle` | ⚠️ Датасет скачивается вручную с Kaggle |
| `src/browser_threat_detector/rules/augment_dataset.py` | Аугментация легитимных доменов против ложных срабатываний на крупных брендах | ✅ |
| `src/browser_threat_detector/utils/io.py` | `load_config("config/config.yaml")`: путь относительно текущей директории | ⚠️ Нужен override через переменную окружения |
| `config/config.yaml` | Пути, пороги, параметры моделей | ✅ |
| `models/model.pkl` | Обученный pipeline (ColumnTransformer + RandomForest), **21 МБ** | ⚠️ Не в git (в `.gitignore`), нужно решить, как доставлять в CI и Docker |

### 2.3. Данные

| Данные | Размер | В git | Комментарий |
|---|---|---|---|
| `data/external/malicious_urls.csv` (PhiUSIIL) | 54 МБ | нет | Публичный датасет, 235 795 URL; скачивается вручную с Kaggle |
| `data/external/trusted_organizations.json` | 20 КБ | нет | Нужен для аугментации при обучении |
| `data/external/ru_mobile_whitelist.txt` | 16 КБ | нет | Нужен для аугментации при обучении |
| `data/raw/history_copy*.sqlite` | до 42 МБ | нет | **Личная история браузеров**, публиковать нельзя |
| `data/raw/proxy_log.jsonl` | 296 МБ | нет | **Личный трафик**, публиковать нельзя |
| `data/processed/*` | до 69 МБ | нет | Производные от личных данных |
| `.tranco_cache/` | 2 × 22 МБ | ⚠️ **не исключён** | Кеш рейтинга доменов Tranco, нужно добавить в `.gitignore` |

### 2.4. Инфраструктура и качество кода сейчас

| Аспект | Состояние |
|---|---|
| Git | ✅ Есть, ветка и коммиты. Репозиторий на GitHub приватный |
| `README.md` | ✅ Подробное описание ML-части (24 КБ) + `docs/readme_layer1..3.md`, SVG-схемы архитектуры |
| `.gitignore` | ✅ Хороший: исключены данные, модели, `venv`, `.env`, сертификаты mitmproxy. ⚠️ Не исключены `.tranco_cache/` и `.pytest_cache/` |
| `requirements.txt` | ⚠️ Одна общая «тяжёлая» сборка (mitmproxy, streamlit, xgboost, plotly…), версии через `>=`. Для pickle-модели это риск: при другой версии scikit-learn модель может не загрузиться |
| Упаковка | ⚠️ Нет `pyproject.toml`; импорты через `sys.path.insert(...)` в каждом скрипте |
| Тесты | ⚠️ `test_features.py`, `test_detection.py`, `test_ingestion.py` **пустые**. `test_readiness.py` требует Playwright + Chromium, `test_collect_seed_traffic.py` относится к сбору трафика: в CI они не подходят. `interactive_layer1_test.py` — интерактивный скрипт, а не тест |
| Пустые заглушки | `detection/rules.py`, `features/domain_features.py`, `ingestion/parse_proxy_log.py`, `models/predict.py`, `models/train.py`, `dashboard/app.py`, `scripts/run_pipeline.ps1`: 0 байт |
| REST API | ❌ Нет. Только CLI-скрипты и аддон mitmproxy |
| Статический анализ | ❌ Нет |
| CI | ❌ Нет |
| Docker / Compose | ❌ Нет |
| Версионирование образов | ❌ Нет |
| Prometheus / Grafana | ❌ Нет |
| Нагрузочное тестирование | ❌ Нет |
| `REPORT.md` | ❌ Нет |

### 2.5. Происхождение кода (для отчёта)

ML-часть (слои 1–3, обучение, признаки, документация) разработана исполнителем ранее как самостоятельный проект. **В рамках курса DevOps** добавляются: REST API, упаковка пакета, тесты, статический анализ, CI/CD, контейнеризация, версионирование, мониторинг, нагрузочное тестирование и отчётность. В `REPORT.md` это разделение указывается явно, как требует методичка.

---

## 3. Gap-анализ по порогу сдачи (раздел 7 методички)

| № | Обязательное требование | Сейчас | Что сделать |
|---|---|---|---|
| 1 | Публичный Git-репозиторий | ⚠️ Приватный | Проверить историю на личные данные (раздел 12), затем сделать публичным |
| 2 | Нет секретов | ✅ По `.gitignore` | Проверить историю коммитов; `.env.example` вместо `.env`; токены только в GitHub Secrets |
| 3 | README с инструкцией запуска | ⚠️ Только ML-часть | Добавить раздел «Быстрый старт» (Docker Compose), API, мониторинг |
| 4 | ≥ 2 HTTP-эндпоинта, включая `/health` | ❌ | FastAPI-сервис (раздел 5) |
| 5 | CI на push/PR в `main` | ❌ | GitHub Actions `ci.yml` |
| 6 | Статический анализатор в CI | ❌ | Ruff (lint + format check) |
| 7 | Запуск одной командой `docker compose up` | ❌ | `Dockerfile` + `docker-compose.yml` (API + Prometheus + Grafana) |
| 8 | Версионированный опубликованный образ | ❌ | GHCR, теги SemVer + SHA, workflow `release.yml` |
| 9 | Метрики + дашборд Grafana | ❌ | `prometheus-client`, provisioning Grafana |
| 10 | Нагрузочный тест с отчётом | ❌ | JMeter `loadtest/load_test.jmx` + `loadtest/README.md` с таблицей |

---

## 4. Границы проекта

### Входит в сервис (`api`)
- Слой 1: классификация URL моделью Random Forest.
- Эндпоинты проверки, health, информация о модели, метрики.
- Только офлайн-инференс: **никаких сетевых запросов наружу** во время обработки запроса.

### Не входит в сервис, остаётся в репозитории как исследовательская часть
- Перехват трафика (mitmproxy-аддоны), сбор seed-трафика (Playwright), разбор истории браузеров.
- Слой 2 (baseline IP/сертификатов): требует личного профиля трафика.
- Слой 3 (burst-правило, Isolation Forest): требует истории сессии.
- Обучение модели: выполняется вне CI (локально), результат публикуется как артефакт (раздел 7).

Эти модули проверяются линтером, но их тесты помечаются маркером `integration` и в CI не запускаются.

---

## 5. Функциональные требования к API

Фреймворк: **FastAPI** + **Uvicorn**. Модель загружается **один раз при старте** приложения (lifespan), а не на каждый запрос.

### 5.1. Эндпоинты

| Метод | Путь | Назначение | Успешный ответ |
|---|---|---|---|
| `GET` | `/health` | Проверка работоспособности (liveness + готовность модели) | `200` / `503`, если модель не загружена |
| `POST` | `/check-url` | Проверка одной ссылки | `200` |
| `POST` | `/check-urls` | Пакетная проверка (до 100 ссылок) | `200` |
| `GET` | `/model/info` | Версия модели, версия scikit-learn, дата обучения, порог, метрики качества | `200` |
| `GET` | `/metrics` | Метрики в формате Prometheus | `200`, `text/plain` |
| `GET` | `/docs` | Swagger UI (автоматически FastAPI) | `200` |

### 5.2. Контракты

**`GET /health`**
```json
{"status": "ok", "model_loaded": true, "model_version": "1.0.0", "app_version": "1.0.0"}
```

**`POST /check-url`**
```json
// запрос
{"url": "http://paypa1-secure-login.ru/verify?user=admin"}
// ответ
{"url": "http://paypa1-secure-login.ru/verify?user=admin",
 "label": "phishing",
 "phishing_probability": 0.9987,
 "threshold": 0.5,
 "model_version": "1.0.0"}
```

**`POST /check-urls`**
```json
// запрос
{"urls": ["github.com", "http://192.0.2.1/login/verify"]}
// ответ
{"results": [ {"url": "github.com", "label": "safe", "phishing_probability": 0.0012, ...},
              {"url": "http://192.0.2.1/login/verify", "label": "phishing", ...} ],
 "count": 2, "phishing_count": 1}
```

**`GET /model/info`**
```json
{"model_version": "1.0.0", "algorithm": "RandomForestClassifier",
 "sklearn_version": "1.x.y", "trained_at": "2026-10-...", "dataset": "PhiUSIIL (UCI id=967) + augmentation",
 "metrics": {"roc_auc": 0.9988, "fpr": 0.0056}, "threshold": 0.5}
```

### 5.3. Валидация и ошибки

| Ситуация | Код | Ответ |
|---|---|---|
| Пустой URL, URL длиннее 2048 символов, не строка | `422` | Стандартная ошибка валидации FastAPI/Pydantic |
| В пакете 0 или больше 100 URL | `422` | То же |
| Модель не загружена | `503` | `{"detail": "model not loaded"}` |
| Непредвиденная ошибка | `500` | `{"detail": "internal error"}`, подробности только в логе |

### 5.4. Конфигурация через переменные окружения

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `MODEL_PATH` | `models/model.pkl` | Путь к модели |
| `MODEL_META_PATH` | `models/model_meta.json` | Метаданные модели |
| `PREDICTION_THRESHOLD` | `0.5` | Порог вердикта `phishing` (сейчас зашит в `predict_url.py`, вынести) |
| `CONFIG_PATH` | `config/config.yaml` | Путь к конфигу (доработать `load_config`) |
| `LOG_LEVEL` | `INFO` | Уровень логирования |
| `MAX_BATCH_SIZE` | `100` | Максимум URL в пакетном запросе |

---

## 6. Нефункциональные требования

| Требование | Значение |
|---|---|
| Время ответа `/check-url` (локально, без нагрузки) | p95 ≤ 50 мс |
| Внешние сетевые вызовы при обработке запроса | Нет |
| Состояние | Stateless: можно запускать несколько реплик |
| Логи | В stdout, по одной строке на запрос: метод, путь, код, длительность |
| Безопасность контейнера | Запуск не от root, slim-образ, без dev-зависимостей |
| Приватность | В логах и метриках **не хранить сами URL** (только вердикт и вероятность): ссылки пользователей могут содержать токены |
| Воспроизводимость | Точные версии зависимостей в `requirements-api.txt`; сервис поднимается по README на чистой машине с Docker |

---

## 7. Модель как артефакт

**Проблема:** `model.pkl` (21 МБ) не хранится в git, датасет для обучения скачивается вручную с Kaggle, а pickle-модели scikit-learn привязаны к версии библиотеки.

**Решение:**
1. Модель обучается локально (`train_url_classifier.py`), рядом создаётся `models/model_meta.json`: версия модели, версия scikit-learn, дата, метрики, SHA-256 файла.
2. `model.pkl` и `model_meta.json` публикуются как **ассеты GitHub Release** с тегом вида `model-v1.0.0`.
3. При сборке Docker-образа модель скачивается по `ARG MODEL_VERSION`, сверяется SHA-256 и запекается в образ. Так образ содержит и код, и конкретную версию модели.
4. Версия scikit-learn в `requirements-api.txt` **совпадает** с той, на которой обучена модель (взять из `pip freeze` в локальном `venv`). При старте сервис сверяет версию с `model_meta.json` и пишет предупреждение при расхождении.
5. **Тесты CI не зависят от реальной модели:** в `tests/conftest.py` создаётся маленькая модель с тем же pipeline на синтетических URL. Тесты быстрые и детерминированные.

Альтернатива, которую стоит отметить в отчёте: дообучение в CI через Kaggle API с ключом в GitHub Secrets. Это вынесено в расширения (раздел 14).

---

## 8. Целевая структура репозитория

```
ML-Project-Logs/
├── .github/workflows/
│   ├── ci.yml                    # lint + tests + docker build + smoke test (push/PR в main)
│   └── release.yml               # сборка и публикация образа в GHCR по тегу v*
├── api/                          # НОВОЕ: REST-сервис
│   ├── __init__.py
│   ├── main.py                   # FastAPI app, lifespan, роуты
│   ├── schemas.py                # Pydantic-модели запросов/ответов
│   ├── model_service.py          # загрузка модели, предсказание, порог
│   ├── metrics.py                # метрики Prometheus + middleware
│   └── settings.py               # конфигурация из env
├── src/browser_threat_detector/  # существующий ML-код (без изменения логики)
├── tests/
│   ├── conftest.py               # фикстура: маленькая тестовая модель, TestClient
│   ├── test_url_features.py      # юнит-тесты признаков
│   ├── test_predict.py           # юнит-тесты предсказания и порога
│   ├── test_api.py               # тесты эндпоинтов, валидации, ошибок
│   ├── test_metrics.py           # /metrics отдаёт ожидаемые метрики
│   └── integration/              # test_readiness.py, test_collect_seed_traffic.py (маркер integration)
├── monitoring/
│   ├── prometheus/prometheus.yml
│   └── grafana/
│       ├── provisioning/datasources/prometheus.yml
│       ├── provisioning/dashboards/dashboards.yml
│       └── dashboards/threat-detector.json
├── loadtest/
│   ├── load_test.jmx             # сценарий JMeter
│   ├── urls.csv                  # тестовые URL (из публичного датасета)
│   ├── results/                  # summary-отчёт, HTML-отчёт JMeter
│   └── README.md                 # параметры, результаты, анализ
├── scripts/
│   ├── download_model.sh         # скачивание модели из GitHub Release + проверка SHA-256
│   └── ...                       # существующие скрипты
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
├── .env.example                  # GRAFANA_ADMIN_PASSWORD=change_me и т.п.
├── pyproject.toml                # пакет + настройки ruff и pytest
├── requirements-api.txt          # НОВОЕ: точные версии только для сервиса
├── requirements-dev.txt          # НОВОЕ: pytest, httpx, ruff, pytest-cov
├── requirements.txt              # существующий: полная исследовательская сборка
├── README.md                     # + Быстрый старт, API, мониторинг, CI
├── REPORT.md                     # НОВОЕ: доказательства по 10 пунктам
└── CHANGELOG.md                  # история версий
```

Пустые файлы-заглушки (раздел 2.4) удалить или наполнить.

---

## 9. Этапы работ и критерии приёмки

### Этап 1. Подготовка репозитория и Git
- [ ] Проверить историю коммитов на личные данные и секреты (раздел 12); при необходимости очистить
- [ ] Добавить в `.gitignore`: `.tranco_cache/`, `.pytest_cache/`, `loadtest/results/*.jtl` (сырые логи), `.env`
- [ ] Создать `pyproject.toml`, установить пакет через `pip install -e .`, убрать `sys.path.insert` хотя бы из модулей, которые использует API
- [ ] Удалить пустые заглушки
- [ ] Работа через ветки: `feature/api`, `feature/ci`, `feature/docker`, `feature/monitoring`, `feature/loadtest`; слияние в `main` через Pull Request
- [ ] README: раздел «Быстрый старт» в начале, ML-описание ниже
- [ ] Сделать репозиторий публичным

**Приёмка:** чистая история без личных данных; публичный репозиторий; PR-история видна.

### Этап 2. REST API, сборка и тесты, CI
- [ ] Реализовать сервис по разделу 5
- [ ] Вынести порог в конфигурацию
- [ ] `requirements-api.txt` с точными версиями
- [ ] Тесты: признаки (IP вместо домена, энтропия, сокращатели, ключевые слова, пустой URL, длинный хвост), API (все эндпоинты, 422, 503), метрики. Цель — покрытие модуля `api/` ≥ 80%
- [ ] `ci.yml`: триггеры `push` и `pull_request` в `main`; шаги: checkout → setup-python (кеш pip) → установка зависимостей → `ruff check` → `ruff format --check` → `pytest --cov` → загрузка отчёта покрытия как артефакта
- [ ] Демонстрация: PR с намеренно сломанным тестом → CI красный (скриншот + ссылка), исправление → зелёный

**Приёмка:** `pytest` локально и в CI зелёный; ссылка на красный и зелёный прогоны.

### Этап 3. Статический анализ
- [ ] Ruff, правила `E, F, W, I, B, UP, S` (S — проверки безопасности bandit) в `pyproject.toml`
- [ ] Прогнать по всему проекту, исправить найденное
- [ ] Оставшиеся замечания объяснить: например, `S301` (`pickle.load`) допустим, потому что модель грузится только из собственного проверенного артефакта с контролем SHA-256
- [ ] Вывод Ruff в формате GitHub-аннотаций (`--output-format=github`), чтобы замечания были видны прямо в PR

**Приёмка:** Ruff в CI; ссылка на PR с аннотациями; список оставленных исключений с обоснованием.

### Этап 4. Контейнеризация
- [ ] `Dockerfile`: multi-stage, `python:3.13-slim`, non-root пользователь, `HEALTHCHECK` на `/health`, OCI-метки (`org.opencontainers.image.source`, `.revision`, `.version`)
- [ ] `.dockerignore`: `venv/`, `data/`, `.git/`, `.tranco_cache/`, `notebooks/`, `tests/`
- [ ] `docker-compose.yml`: сервисы `api` (8000), `prometheus` (9090), `grafana` (3000); переменные из `.env`; `depends_on` с условием `service_healthy`; volumes для данных Prometheus и Grafana; лимит ресурсов `api` (например, 1 CPU, 512 МБ) для воспроизводимости нагрузочного теста
- [ ] В CI добавить job: сборка образа + smoke-тест (поднять контейнер, `curl /health`, `curl -X POST /check-url`)

**Приёмка:** `docker compose up -d` на чистой машине поднимает все три сервиса; эндпоинты отвечают; README содержит команды.

### Этап 5. Версионирование и публикация
- [ ] Схема: **SemVer** для приложения (`v1.0.0`), отдельно версия модели (`model-v1.0.0`)
- [ ] `release.yml` по тегу `v*`: сборка образа → публикация в `ghcr.io/участник проекта/ml-project-logs` с тегами `1.0.0`, `1.0`, `latest`, `sha-<короткий хеш>`; создание GitHub Release с changelog
- [ ] Связь образа с кодом: тег `sha-…` + OCI-метка `org.opencontainers.image.revision` = SHA коммита; `/health` и `/model/info` возвращают версии
- [ ] Проверка: `docker pull` опубликованного образа и запуск с чистой машины
- [ ] Резервный вариант по методичке: `docker save` / `docker load` (описать в README)

**Приёмка:** страница пакета в GHCR с тегами; `docker pull` работает; `docker inspect` показывает SHA коммита.

### Этап 6. Мониторинг
- [ ] Метрики приложения (раздел 10)
- [ ] `prometheus.yml`: scrape `api:8000/metrics` каждые 5 с
- [ ] Grafana provisioning: источник данных и дашборд из файлов поднимаются автоматически, без ручной настройки
- [ ] Дашборд (раздел 10.2)
- [ ] Документировать: где открыть, логин (из `.env`), как проверить поступление метрик

**Приёмка:** после `docker compose up` дашборд доступен на `localhost:3000` и показывает данные; скриншот в `docs/screenshots/`.

### Этап 7. Проверка API и нагрузочное тестирование
- [ ] Ручная проверка всех эндпоинтов: `curl`-примеры с ожидаемыми ответами в README
- [ ] Нагрузочный тест по разделу 11
- [ ] Отчёт: таблица результатов + скриншот Grafana во время теста + анализ

**Приёмка:** `loadtest/load_test.jmx`, результаты и `loadtest/README.md` в репозитории.

### Этап 8. Документация и демонстрация
- [ ] README: архитектура (схема: клиент → API → модель; Prometheus → Grafana; GitHub → Actions → GHCR), инструменты, команды
- [ ] `REPORT.md` по чек-листу (раздел 15)
- [ ] Раздел «Известные проблемы и решения» (раздел 13)
- [ ] Сценарий демонстрации: правка кода (например, новый признак или порог) → PR → CI зелёный → merge → тег `v1.1.0` → образ в GHCR → `docker compose pull && up` → видно новую версию в `/health` и Grafana

---

## 10. Мониторинг

### 10.1. Метрики приложения (`prometheus-client`)

| Метрика | Тип | Метки | Смысл |
|---|---|---|---|
| `http_requests_total` | Counter | `method`, `path`, `status` | Количество запросов |
| `http_request_duration_seconds` | Histogram | `method`, `path` | Время ответа |
| `http_requests_in_progress` | Gauge | `path` | Текущая нагрузка |
| `url_checks_total` | Counter | `verdict` (`phishing`/`safe`) | Сколько ссылок проверено и с каким итогом |
| `url_phishing_probability` | Histogram | — | Распределение вероятностей (бакеты 0.1…1.0) |
| `model_inference_duration_seconds` | Histogram | `mode` (`single`/`batch`) | Время работы самой модели (без HTTP) |
| `batch_size` | Histogram | — | Размер пакетных запросов |
| `model_info` | Gauge (=1) | `model_version`, `sklearn_version`, `app_version` | Какая версия сейчас развёрнута |
| `up` | (Prometheus) | `job` | Доступность сервиса |

Метка `path` берётся из шаблона роута, а не из фактического URL: иначе вырастет кардинальность метрик.

### 10.2. Дашборд Grafana «Browser Threat Detector»

| Панель | Запрос (PromQL, кратко) |
|---|---|
| Доступность (Stat, зелёный/красный) | `up{job="api"}` |
| Запросы в секунду по эндпоинтам | `sum by (path) (rate(http_requests_total[1m]))` |
| Время ответа p50 / p95 / p99 | `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))` |
| Доля ошибок 5xx и 4xx | `sum(rate(http_requests_total{status=~"5.."}[1m])) / sum(rate(http_requests_total[1m]))` |
| Вердикты: фишинг vs безопасно | `sum by (verdict) (rate(url_checks_total[5m]))` |
| Доля фишинга среди проверок | отношение `verdict="phishing"` ко всем |
| Распределение вероятностей (heatmap) | `url_phishing_probability_bucket` |
| Время инференса модели | `histogram_quantile(0.95, ... model_inference_duration_seconds_bucket ...)` |
| Развёрнутая версия | `model_info` (таблица меток) |

---

## 11. Нагрузочное тестирование

**Инструмент:** Apache JMeter (CLI-режим: `jmeter -n -t loadtest/load_test.jmx -l results.jtl -e -o loadtest/results/html`).

**Цель нагрузки:** только локальный сервис из Docker Compose (`localhost:8000`). Внешние сайты не затрагиваются: сервис не ходит в сеть, проверяется лишь текст URL.

| Параметр | Значение |
|---|---|
| Сценарий A (70%) | `POST /check-url`, URL берутся из `urls.csv` (смесь легитимных и фишинговых из публичного датасета) |
| Сценарий B (20%) | `POST /check-urls`, пакет из 10 URL |
| Сценарий C (10%) | `GET /health` |
| Профиль | Прогрев 1 мин × 10 потоков → основная фаза 5 мин × 50 потоков (разгон 30 с) → (опционально) стресс-ступень 100 потоков до деградации |
| Ресурсы `api` | Лимит из compose (1 CPU, 512 МБ), фиксируется в отчёте |
| Проверки (assertions) | Код 200, в ответе есть поле `label` |

**Фиксируется в отчёте:** длительность, число потоков, RPS, p50/p95/p99, max, процент ошибок по каждому сценарию; конфигурация машины; скриншот Grafana за период теста; сравнение p95 из JMeter с p95 из Prometheus; выводы (узкое место: CPU на инференсе Random Forest; что даст увеличение числа воркеров uvicorn или реплик).

---

## 12. Безопасность и приватность (обязательно до публикации)

1. Проверить, не попадали ли личные данные в историю коммитов:
   ```bash
   git log --all --stat -- data/ models/ .tranco_cache/
   git rev-list --objects --all | git cat-file --batch-check='%(objecttype) %(objectname) %(objectsize) %(rest)' | sort -k3 -n -r | head -20
   ```
   Если там есть `history_copy*.sqlite`, `proxy_log*`, `security_alerts.jsonl` и т.п., очистить историю (`git filter-repo --path data/raw --invert-paths`) **до** смены видимости репозитория.
2. Проверить отсутствие секретов (можно прогнать `gitleaks detect`).
3. Секреты: только GitHub Secrets (`GITHUB_TOKEN` для GHCR встроен; пароль Grafana — через `.env`, в репозитории только `.env.example`).
4. Сертификаты mitmproxy (`*.pem`, `mitmproxy-ca*`) уже в `.gitignore`, проверить, что их нет в истории.
5. `pickle.load` выполняется только для собственной модели с проверкой SHA-256.

---

## 13. Известные ограничения и риски

| Риск / ограничение | Влияние | Мера |
|---|---|---|
| Ложные срабатывания на легитимных URL с длинными query-параметрами (зафиксирован `calendar.google.com` → 97%) | Ложная тревога | Описать в README; порог настраивается через `PREDICTION_THRESHOLD` |
| Несовместимость pickle при смене версии scikit-learn | Сервис не стартует | Точные версии; проверка версии при старте; модель привязана к образу |
| Датасет PhiUSIIL скачивается вручную (UCI отдаёт истёкший сертификат) | Обучение не автоматизировано в CI | Модель как артефакт Release; дообучение в CI — расширение |
| Модель анализирует только текст URL | Не видит скомпрометированный легитимный домен | Указать в README; слои 2–3 вне сервиса |
| Обучающие данные 2024–2025 гг. | Деградация на новых техниках обфускации | Версионирование модели позволяет выкатывать новые версии |
| Инференс Random Forest нагружает CPU | Ограничение RPS | Измерить в нагрузочном тесте; масштабирование воркерами/репликами |

---

## 14. Необязательные расширения (на выбор после основной части)

| Направление методички | Что сделать в этом проекте | Ценность |
|---|---|---|
| **5.2 Расширение CI/CD** | Публикация образа по тегу (уже в этапе 5) + автоматический деплой в тестовое окружение (compose на self-hosted runner) | Высокая, мало работы |
| **5.3 Безопасность** | `pip-audit` (уязвимости зависимостей) и `Trivy` (сканирование образа) в CI; `gitleaks` | Высокая, логично для security-проекта |
| **5.5 Мониторинг и отказоустойчивость** | Alertmanager: алерты «сервис недоступен», «p95 > 200 мс», «доля 5xx > 1%», «всплеск доли фишинга» | Средняя |
| **5.1 Kubernetes** | Манифесты Deployment/Service/ConfigMap, kind, rolling update с `v1.0.0` на `v1.1.0` | Средняя, больше работы |
| **5.6 Логирование** | Loki + Promtail (проще ELK), JSON-логи | Средняя |
| Дообучение модели в CI | Workflow `train.yml` (ручной запуск): Kaggle API (ключ в Secrets) → обучение → публикация `model-vX` | Связь MLOps и DevOps |

---

## 15. Чек-лист `REPORT.md`

| № | Требование | Доказательство |
|---|---|---|
| 1 | Код в публичном Git | Ссылка на репозиторий |
| 2 | Нет секретов | Ссылка на `.gitignore`, `.env.example`; скриншот Settings → Secrets (без значений); вывод `gitleaks` |
| 3 | Документация | Ссылка на раздел README «Быстрый старт» |
| 4 | ≥ 2 эндпоинта + `/health` | `curl`-примеры с ответами в README; ссылка на `/docs` |
| 5 | CI | Ссылка на вкладку Actions (зелёные прогоны) + ссылка на красный прогон со сломанным тестом |
| 6 | Статический анализ | Ссылка на PR с аннотациями Ruff + `pyproject.toml` (секция `[tool.ruff]`) |
| 7 | Docker Compose | Ссылка на `docker-compose.yml`, команда `docker compose up -d` |
| 8 | Версионирование | Ссылка на пакет в GHCR с тегами; ссылка на GitHub Release; вывод `docker inspect` с SHA |
| 9 | Мониторинг | Ссылки на `monitoring/prometheus/prometheus.yml`, `monitoring/grafana/dashboards/`; скриншот дашборда |
| 10 | Нагрузочный тест | Ссылка на `loadtest/load_test.jmx`, таблица результатов, скриншот Grafana во время теста |
| — | Происхождение кода | Что было до курса (ML-часть) и что сделано в рамках курса (раздел 2.5) |
| — | Расширения | Что выбрано и ссылки на доказательства |

---

## 16. Порядок выполнения

| Шаг | Работа | Ветка / PR |
|---|---|---|
| 1 | Проверка и очистка истории, `.gitignore`, `pyproject.toml`, удаление заглушек | `chore/repo-cleanup` |
| 2 | FastAPI-сервис + тесты | `feature/api` |
| 3 | Ruff + CI | `feature/ci` |
| 4 | Модель как Release-артефакт (`model-v1.0.0`) + `download_model.sh` | `feature/model-artifact` |
| 5 | Dockerfile + compose + smoke-тест в CI | `feature/docker` |
| 6 | Prometheus + Grafana | `feature/monitoring` |
| 7 | Release workflow → тег `v1.0.0` → GHCR | `feature/release` |
| 8 | JMeter, отчёт | `feature/loadtest` |
| 9 | README, REPORT.md, скриншоты; репозиторий публичный | `docs/report` |
| 10 | Расширения (по желанию): `pip-audit` + Trivy, алерты | `feature/security-scan` |
