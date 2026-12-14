# Devops_pro

[![CI](https://github.com/NordManul/Devops_pro/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/NordManul/Devops_pro/actions/workflows/ci.yml)

Локальный анализатор истории браузеров на Chromium. Он читает копию SQLite-файла
`History`, показывает историю по дням, группирует посещения по темам и доменам
и собирает отмеченные адреса для ручной проверки. Встроенное демо содержит
три вымышленных посещения.

[Быстрый старт](#быстрый-старт) · [API](#api) · [Настройки](#настройки) · [Тесты и CI](#тесты-и-ci)

## Быстрый старт

Склонируйте репозиторий и перейдите в его папку.

```bash
git clone https://github.com/NordManul/Devops_pro.git
cd Devops_pro
```

### Docker Compose

#### Полный стенд из четырёх контейнеров

Запустите Docker с плагином Compose и выполните из корня проекта:

```bash
docker compose up -d --wait
```

Compose собирает приложение из исходников и автоматически подключает
[конфигурацию OpenTelemetry и Jaeger](docker-compose.override.yml).
Флаг `-d` оставляет сервисы работать в фоне, а `--wait` ждёт их запуска
и прохождения настроенных проверок готовности.

| Контейнер | Что делает |
| --- | --- |
| `app` | Запускает FastAPI и интерфейс анализа истории |
| `prometheus` | Опрашивает `app:8000/metrics` и хранит метрики |
| `grafana` | Читает данные Prometheus и показывает их на дашборде |
| `jaeger` | Получает трассы от OpenTelemetry и показывает этапы отдельных запросов |

Выполните `docker compose ps`. В списке должны быть четыре сервиса,
а у `app` должен быть статус `healthy`. В ответе [`/health`](http://127.0.0.1:8000/health)
поле `model_loaded: true` подтверждает, что модель загружена. После загрузки
файла можно [проверить метрики](#мониторинг-и-нагрузочные-сценарии) и
[найти трассу запроса](#трассировка-в-jaeger).

Чтобы остановить стенд, выполните `docker compose down`.
Для отдельного запуска анализатора используйте
`docker compose -f docker-compose.yml up -d --build --wait app`.

Откройте [экран анализа](http://127.0.0.1:8000/) и нажмите **Открыть демо**
или **Загрузить историю**. После обработки доступен обзор за выбранный месяц.
Плитка темы открывает рейтинг доменов с нужным фильтром. Календарь показывает
посещения выбранного дня в часовом поясе браузера. Адреса для ручной проверки
доступны в отдельном разделе, откуда можно перейти к дате посещения.

Темы определяет [локальный справочник доменов](src/browser_threat_detector/analysis/data/NOTICE.md).
Посещения со статусом «Проверка пройдена» учитываются в рейтинге и счётчиках тем.

Для проверки API откройте [Swagger UI](http://127.0.0.1:8000/docs) и выполните `GET /api/demo`.
В ответе будет 3 посещения, 2 домена и 1 адрес для проверки.
В `POST /api/analyze` используйте тот же [синтетический файл](data/demo/demo_history.sqlite)
или копию своего `History`.

### Запуск опубликованного стенда с Jaeger

Для `v1.2.0` используйте [конфигурацию опубликованного стенда](docker-compose.release.yml).
Из корня клона репозитория выполните:

```bash
docker compose -f docker-compose.yml -f docker-compose.release.yml up -d --no-build --wait
```

Compose запускает образ приложения `ghcr.io/nordmanul/devops_pro:v1.2.0` вместе
с Prometheus, Grafana и Jaeger. Для запуска по digest можно передать полный адрес
образа через переменную `DEVOPS_PRO_IMAGE`. Порты и способ проверки совпадают
с [обычным стендом](#полный-стенд-из-четырёх-контейнеров).

Чтобы остановить опубликованный стенд, используйте:

```bash
docker compose -f docker-compose.yml -f docker-compose.release.yml down
```

### Как проверяется опубликованный образ

Образ `v1.2.0` содержит интерфейс, встроенную модель, API, метрики и OpenTelemetry.
Он собран из коммита `dfc426e`. Команды скачивания по digest и результаты проверки
приведены в [отчёте о релизе v1.2.0](REPORT.md#публичный-docker-образ-v120).

Для новых версий [workflow релиза](.github/workflows/release.yml) запускает полный
[CI](.github/workflows/ci.yml) на коммите релизного тега. Сборка начинается
после успешных проверок и сверяет коммит с результатом CI. Перед публикацией
JMeter загружает синтетическую историю из 1 000 посещений в локальный контейнер
одним потоком в течение 10 секунд. Для выпуска требуется хотя бы один ответ
HTTP 200, полная сводка из 1 000 посещений и отсутствие ошибок во всех запросах.
В артефакте `release-jmeter` сохраняются исходный JTL, журналы и `summary.json`.
До публикации workflow также проверяет экспорт трассы загрузки в Jaeger.
После публикации отдельный runner скачивает образ по digest и повторяет
проверки API и трассировки. В выпуске `v1.2.0` короткий тест JMeter выполнил
103 запроса без ошибок, p95 составил 97,9 мс.
[Запуск релиза в GitHub Actions](https://github.com/NordManul/Devops_pro/actions/runs/49291826609)

### Python и PyCharm

Выберите Python 3.13 в виртуальном окружении проекта. Команды для Windows PowerShell
после открытия папки `Devops_pro` в PyCharm приведены ниже.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

На Linux и macOS используйте `.venv/bin/python` вместо `.venv\Scripts\python.exe`.
В PyCharm интерпретатор проекта находится в этой же папке `.venv`.

![Swagger UI запущенного сервиса с проверкой готовности, загрузкой истории и демо](docs/assets/swagger-api.png)

## Архитектура

```mermaid
flowchart LR
    screen["Экран анализа"] --> api["FastAPI"]
    api --> save["Временная копия загруженного History"]
    api --> demo["Синтетическая демобаза"]
    save --> reader["SQLite в режиме read-only"]
    demo --> reader
    reader --> features["Признаки URL"]
    features --> answer["Сводка, временная шкала и события"]
    prometheus["Prometheus"] -->|сбор /metrics| api
    grafana["Grafana"] -->|запросы| prometheus
```

FastAPI обслуживает запросы, SQLite извлекает URL, заголовок и время посещения,
а анализатор собирает ответ. Встроенная [модель](models/README.md) оценивает
URL локально. Загруженная временная копия удаляется
после запроса. Для анализа своей истории сначала закройте браузер и сделайте
копию файла `History`.

## API

| Метод | Путь | Результат |
| --- | --- | --- |
| GET | `/health` | Готовность API и признак `model_loaded` |
| GET | `/api/demo` | Анализ встроенной синтетической базы |
| POST | `/api/analyze` | Анализ SQLite-файла в поле `file` запроса `multipart/form-data` |

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/demo
curl -fsS -F "file=@data/demo/demo_history.sqlite" http://127.0.0.1:8000/api/analyze
```

В Windows PowerShell используйте `curl.exe`. При стандартном запуске `/health`
возвращает `{"status":"ok","model_loaded":true}`, а в ответе `/api/demo`
поле `summary.visits_analyzed` равно `3`.

Ответ анализа содержит `source`, `summary`, `timeline` и `events`.
Поле `phishing_probability` содержит балл модели. При достижении порога
панель показывает «Требует проверки» (`phishing`), ниже порога —
«Проверка пройдена» (`safe`). Этот статус относится к проверке URL
моделью. Если артефакт недоступен, анализатор показывает признаки адреса
и возвращает `review` или `unscored` с баллом `null`.
В `events` поле `category` содержит ключ темы, например `education`.
При отсутствии однозначной темы используется `other`. Для `review`, `phishing`
и `unscored` значение равно `null`.
[Пример JSON](data/demo/example-response.json)

| Сценарий | HTTP | Поле `error` |
| --- | ---: | --- |
| Корректная база, в том числе без посещений | 200 | — |
| Повреждённая база или файл другого формата | 400 | `history_corrupted` |
| Файл нулевого размера | 400 | `history_empty` |
| SQLite с неподдерживаемой схемой | 400 | `unsupported_schema` |
| Некорректный multipart-запрос | 400 | `invalid_multipart` |
| Размер файла превышает лимит | 413 | `history_too_large` |
| Отсутствует файл в поле `file` | 422 | `file_required` |

## Настройки

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `HISTORY_MAX_BYTES` | `67108864` | Лимит загрузки, 64 МиБ |
| `HISTORY_MAX_ROWS` | `5000` | Максимум анализируемых посещений |
| `DEMO_HISTORY_PATH` | `data/demo/demo_history.sqlite` | Путь к демобазе при локальном запуске |
| `MODEL_PATH` | `models/url-phishing-v1.json.gz` | Путь к локальному артефакту классификатора |
| `PREDICTION_THRESHOLD` | 0,864 для встроенной модели | Переопределяет порог для отметки «Требует проверки» |

Docker Compose передаёт переменные `HISTORY_MAX_BYTES` и `HISTORY_MAX_ROWS`
в контейнер. Если лимит посещений достигнут и есть дополнительные записи,
ответ содержит `summary.truncated: true`. Встроенная модель входит в Docker-образ.
При выборе доверенного локального sklearn-артефакта через `MODEL_PATH` установите
`pandas` и `scikit-learn` версий, которые использовались при его обучении.

## Тесты и CI

CI настроен на пуши в `main` и pull request в `main`.

```bash
python -m pip install -r requirements-ci.txt
python -m pip check
python -m pytest -q
```

GitHub Actions запускает отдельные задания для Ruff, тестов с покрытием,
поиска секретов и анализа безопасности. Docker-стенд поднимается после
успеха Ruff, тестов и поиска секретов. Итоговое задание `checks` проверяет,
что все пять заданий завершились успешно.
Настройки покрытия находятся в [`.coveragerc`](.coveragerc). В логе шага
**Run tests with coverage** видны общий процент и непокрытые строки.
Прогон CI сохраняет артефакт **test-reports** на 14 дней. В разделе **Artifacts**
скачайте архив, распакуйте его и откройте `htmlcov/index.html`.
В архиве также есть `coverage.xml` для инструментов анализа и `junit.xml`
с результатами тестов.
Ruff проверяет код REST-сервиса, тесты и скрипт сквозной проверки Compose.
[Конфигурация](ruff.toml) задаёт список файлов и группы правил для импортов,
ошибок Python, потенциальных дефектов и упрощения кода. Локально запустите
`python -m ruff check .`. В GitHub Actions нарушения отображаются
как аннотации с указанием файла и строки.
Шаг **Check Python formatting** проверяет тот же набор файлов.
Локально выполните `python -m ruff format --check .` для проверки
или `python -m ruff format .` для применения форматирования.
В [демонстрационном PR](https://github.com/NordManul/Devops_pro/pull/1)
сохранены публичные запуски с воспроизведением ошибки multipart и её исправлением.
[Красный CI](https://github.com/NordManul/Devops_pro/actions/runs/48019604506) ·
[Зелёный CI](https://github.com/NordManul/Devops_pro/actions/runs/48019742804)

Проверки окружения исследовательского сборщика трафика запускаются отдельно.

```bash
python -m pip install playwright tranco
python -m playwright install chromium
python -m pytest -m collector_env tests/test_readiness.py -v
```

Отдельное задание `security` проверяет код API с помощью Bandit, а зависимости
из `requirements-ci.txt` и `requirements-api.txt` — с помощью `pip-audit`.
Файлы `bandit.json` и `pip-audit.json` доступны в артефакте `security-reports`.
Bandit блокирует CI при высокой серьёзности. `pip-audit` завершает проверку
ошибкой при обнаружении известной уязвимости. Внешний файл `MODEL_PATH` в
формате pickle допустим только из доверенного источника, встроенная модель
хранится в JSON. [Конфигурация проверки](.github/workflows/ci.yml)

## Мониторинг и нагрузочные сценарии

В Grafana автоматически доступны источник Prometheus и дашборд «Devops_pro — API».
Prometheus собирает метрики анализатора с `/metrics`. Откройте Prometheus и выполните
запрос `up{job="app"}`. Значение `1` означает, что Prometheus получает метрики API.
`api_http_request_duration_seconds` измеряет полный HTTP-запрос.
`api_history_analysis_duration_seconds` измеряет чтение SQLite и анализ без
приёма файла по HTTP. После загрузки через экран проверьте в Prometheus
`api_history_analysis_duration_seconds_count{job="app",mode="upload"}`.
Счётчик растёт после очередного сбора метрик. В Grafana откройте дашборд API
и проверьте доступность, интенсивность, p95 и ошибки запросов.
Остановить стенд можно командой `docker compose down`.

Назначение контейнеров описано в разделе [«Полный стенд из четырёх контейнеров»](#полный-стенд-из-четырёх-контейнеров).

`python load-tests/generate_fixtures.py` создаёт базы на 1 000 и 10 000 вымышленных
посещений в `data/raw`. В сценарии загрузки JMeter путь к базе задаётся параметром
`historyFile`, число пользователей — `users`. В репозитории есть также отдельный
сценарий проверки Prometheus.

Параметр `-Jduration` задаёт длительность нагрузочного теста в секундах.
Параметр `-JexpectedVisits=1000` включает проверку числа обработанных посещений
и флага `truncated=false`. Для проверки файла на 10 000 посещений запустите API
с `HISTORY_MAX_ROWS=10000` и передайте `-JexpectedVisits=10000`.

Стенд для замеров запускается отдельным проектом Compose. Он использует
опубликованный образ `v1.2.0` по digest и отправляет трассы в Jaeger.

```bash
docker compose -p devops-pro-bench -f docker-compose.yml -f load-tests/compose.benchmark.yml up -d --no-build --wait
```

В этом стенде API доступен на `18080`, Prometheus на `19091`, Grafana на `13000`
и Jaeger на `16687`.
В дашборде по умолчанию показаны последние 30 минут, обновление раз в 30 секунд.
Для сохранения доказательств выберите абсолютное время замера из `summary.json`.
Сценарию загрузки передайте `-Jport=18080`. Для остановки используйте те же
параметры `-p` и `-f` с командой `down`.

Полная серия запускается после генерации синтетических баз и старта стенда:

```bash
python load-tests/run_benchmark.py \
  --jmeter-home /path/to/apache-jmeter-5.6.3 \
  --out ../devops-pro-benchmark-v1.2.0
```

По умолчанию выполняются три раунда с нагрузкой 1, 5 и 10 потоков. Каждый замер
длится 60 секунд после 10 секунд разогрева. Каталог `--out` создаётся скриптом.
В нём сохраняются параметры стенда, JTL, сводка и ответы Prometheus для тех же
интервалов. Число завершённых запросов сравнивается по снимкам счётчика Prometheus
до и после измерения.

В полной серии на `v1.2.0` получено **3 390 ответов HTTP 200 и 0 ошибок**.
Счётчики JMeter и Prometheus совпали во всех девяти замерах. Наибольшая
медианная пропускная способность среди проверенных профилей была при 5 потоках,
**7,37 запроса/с** при медиане p95 **1 009,85 мс**.
[Таблица результатов](REPORT.md#полная-серия-на-v120) ·
[Скриншот Grafana и данные панелей](REPORT.md#мониторинг) ·
[Исходные измерения](load-tests/results/v1.2.0/)

Если Windows блокирует порт Prometheus `9090`, в Git Bash запустите стенд так:

```bash
PROMETHEUS_HOST_PORT=19090 docker compose up -d --build --wait
```

Откройте [Prometheus на порту 19090](http://127.0.0.1:19090) и передайте
`-JprometheusPort=19090` сценарию проверки Prometheus.

[Сценарии JMeter](load-tests/) · [Отчёт по DevOps](REPORT.md) · [Приёмка v1.2.0](REPORT.md#приёмка-v120)

### Проверка оповещения о сбое API

Поднимите Compose-стенд. Если Grafana уже запущена, выполните
`docker compose restart grafana`, чтобы загрузить правило из файла. В Grafana
откройте **Alerting → Alert rules** и
найдите **API недоступен** в папке **Devops_pro**. Правило проверяется каждые
10 секунд и срабатывает после 30 секунд непрерывной недоступности API.

1. Дождитесь состояния **Normal** и выполните `docker compose stop app`.
2. Обновляйте список правил в Grafana, пока не появится **Firing**.
3. Выполните `docker compose start app`. Когда API снова доступен для
   Prometheus, правило вернётся в **Normal**.

GitHub Actions автоматически проверяет срабатывание и закрытие оповещения
на отдельном Compose-стенде. [Правило Grafana](monitoring/grafana/provisioning/alerting/api-availability.yml)

## Трассировка в Jaeger

При [обычном запуске](#docker-compose) Compose собирает приложение с
OpenTelemetry и запускает Jaeger. Загрузите синтетическую историю через
интерфейс или из терминала:

```bash
curl -fsS -F "file=@data/demo/demo_history.sqlite" http://127.0.0.1:8000/api/analyze
```

Откройте [Jaeger](http://127.0.0.1:16686/), выберите сервис `devops-pro-api`
и нажмите **Find Traces**. После экспорта, который занимает несколько секунд,
откройте трассу `POST /api/analyze`. В ней видны участки
`history.copy_upload`, `history.read_sqlite` и `history.analyze`.

Для отдельного стенда есть [конфигурация](docker-compose.tracing.yml) с портами
`18081` для API, `19092` для Prometheus и `13001` для Grafana.
Оба способа запуска публикуют Jaeger на порту `16686`, поэтому для работы с
трассами выберите один стенд.

```bash
docker compose -p devops-pro-tracing -f docker-compose.yml -f docker-compose.tracing.yml up -d --build --wait
```

Для остановки обычного стенда используйте `docker compose down`.
Отдельный стенд останавливается командой ниже. Jaeger хранит трассы в памяти.
После остановки их можно воссоздать повторной загрузкой файла.

```bash
docker compose -p devops-pro-tracing -f docker-compose.yml -f docker-compose.tracing.yml down
```

## Сценарий показа

1. Откройте экран анализа и нажмите **Открыть демо**. В сводке будет 3 посещения,
   2 домена и 1 адрес для проверки.
2. Откройте **Требуют проверки** и выберите посещение `192.0.2.10`. В карточке
   видны URL, оценка модели и признак «IP-адрес вместо доменного имени».
   Перейдите из карточки к дате посещения в календаре.
3. Нажмите **Загрузить историю** и выберите [синтетическую базу](data/demo/demo_history.sqlite).
   Появится сообщение «История обработана» и снова будет видно 3 посещения.
4. Для проверки обработки ошибки загрузите обычный текстовый файл. Экран сообщит,
   что файл не является базой SQLite. Откройте демо снова, чтобы показать восстановление.

## Известные ограничения

- Для загрузки нужна копия базы Chromium `History`. Сервис принимает файлы до 64 МиБ
  и по умолчанию анализирует до 5 000 посещений. Оба лимита настраиваются.
- Общая таблица доменов показывает до 100 строк. При вводе фильтра таблица
  учитывает все подходящие посещения из проанализированной истории.
- В конфигурации без модели экран показывает лексические признаки адресов
  для проверки. Подключение оценок требует собственного проверенного артефакта.

## Документация проекта

- [Исследовательская архитектура и результаты экспериментов](docs/research.md)
- [Исходный черновик технического задания DevOps](docs/TZ_DevOps.md)
- [Чтение истории Chromium](src/browser_threat_detector/ingestion/history_reader.py)
- [Конфигурация Docker Compose](docker-compose.yml)
