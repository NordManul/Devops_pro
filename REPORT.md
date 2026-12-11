# Отчёт по DevOps-проекту Devops_pro

Devops_pro — локальный REST-сервис на Python и FastAPI для анализа копии истории Chromium. Пользователь загружает SQLite-файл `History` или открывает синтетическое демо и получает обзор по месяцам, календарь, категории доменов и список адресов для ручной проверки. Встроенная модель оценивает URL локально.

Ревизия приложения для сдачи — [`31a969c`](https://github.com/NordManul/Devops_pro/commit/31a969cc4803370bbef0693cddf0b4e3151c965c). Для итоговых нагрузочных замеров использован [опубликованный образ `v1.1.0`](#публичный-docker-образ-v110).

## Обязательные требования ТЗ

| № | Требование | Результат и доказательства |
| ---: | --- | --- |
| 1 | Публичный Git-репозиторий | Выполнено. Исходный код и конфигурации доступны в основной ветке. [Репозиторий](https://github.com/NordManul/Devops_pro) |
| 2 | Отсутствие секретов в репозитории | Подтверждено проверкой. Gitleaks просканировал 49 коммитов в проверке `d97d6e4` и не нашёл совпадений. [Лог Gitleaks](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500) · [Правила исключения](.gitignore) · [Скриншот Settings → Secrets](docs/screenshots/github-actions-secrets.png) |
| 3 | README с инструкцией запуска | Выполнено. Описаны клонирование, запуск стенда и проверка сервиса. [Быстрый старт](README.md#быстрый-старт) |
| 4 | Минимум два HTTP-эндпоинта, включая `/health` | Выполнено. Проверены `GET /health`, `GET /api/demo` и `POST /api/analyze`. [Примеры curl и ожидаемые ответы](README.md#api) · [Автотесты API](tests/test_history_api.py) |
| 5 | CI при push в `main` и PR в `main` | Выполнено. GitHub Actions автоматически запустил проверки на PR и при push в `main`. [Настройки и история CI](https://github.com/NordManul/Devops_pro/actions/workflows/ci.yml) · [PR](https://github.com/NordManul/Devops_pro/actions/runs/48755098916) · [Push в `main`](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500) |
| 6 | Статический анализ кода | Выполнено. Ruff завершился успешно с правилами `I001` и `F401`. [Конфигурация Ruff](ruff.toml) · [Лог Run Ruff](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500) |
| 7 | Запуск через Docker Compose одной командой | Выполнено. Команда из README поднимает API, Prometheus и Grafana. [Docker Compose](docker-compose.yml) · [Команда запуска](README.md#docker-compose) · [Проверка стенда в CI](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500) |
| 8 | Версионированный образ контейнера | Выполнено. В GHCR опубликован один образ с тегами версии и SHA исходников. Скачивание по digest и запуск проверены на отдельном runner. [Пакет GHCR](https://github.com/NordManul/Devops_pro/pkgs/container/devops_pro) · [Публикация тегов](https://github.com/NordManul/Devops_pro/actions/runs/48773917818/job/149944768194) · [Команда скачивания](#публичный-docker-образ-v110) |
| 9 | Метрики Prometheus и дашборд Grafana | Выполнено. Есть панели доступности сбора, интенсивности, p95 и ошибок. [Prometheus](monitoring/prometheus.yml) · [Дашборд](monitoring/grafana/dashboards/api.json) · [Скриншот](docs/screenshots/grafana-api-dashboard-v1.1.0.jpg) · [Живая проверка в CI](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500) |
| 10 | Нагрузочное тестирование с отчётом | Выполнено. Девять замеров на `v1.1.0`, 3 138 запросов, 0 ошибок, счётчики Prometheus совпали во всех прогонах. [JMeter-сценарий](load-tests/analyze-history.jmx) · [Таблица результатов](#итоговая-серия-на-v110) · [Проверяемые исходные данные](load-tests/results/v1.1.0/) |

## Архитектура и инструменты

Интерфейс обращается к FastAPI. Сервис анализирует временную копию загруженного файла, читает SQLite в режиме только чтения и возвращает JSON. Prometheus опрашивает `/metrics`, Grafana получает данные из Prometheus. GitHub Actions проверяет изменения и публикует образ по Git-тегу. Docker Compose запускает стенд, JMeter проверяет API под нагрузкой. [Диаграмма и описание](README.md#архитектура)

## Запуск и проверка API

Из корня [свежего клона](README.md#быстрый-старт) запустите Docker Compose:

```bash
docker compose up -d --build --wait
```

Экран анализа доступен на [порту 8000](http://127.0.0.1:8000/), Swagger на [`/docs`](http://127.0.0.1:8000/docs), Prometheus на [9090](http://127.0.0.1:9090/) и Grafana на [3000](http://127.0.0.1:3000/). Ожидаемые ответы перечислены в [README](README.md#api).

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/demo
curl -fsS -F "file=@data/demo/demo_history.sqlite" http://127.0.0.1:8000/api/analyze
```

На стандартном стенде `/health` возвращает `{"status":"ok","model_loaded":true}`. Демо и загрузка эталонной базы возвращают HTTP 200, `summary.visits_analyzed: 3` и `summary.unique_domains: 2`.

## CI, статический анализ и секреты

CI коммита `d97d6e4` выполнил проверку зависимостей, Ruff, 25 тестов pytest без предупреждений, сквозную проверку Compose и запуск отдельного контейнера. Две проверки исследовательского сборщика запускаются отдельным профилем. Для проверки реакции CI на ошибку сохранена пара запусков с тестом multipart-загрузки. [Workflow](.github/workflows/ci.yml) · [Итоговый лог](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500) · [Упавший тест](https://github.com/NordManul/Devops_pro/actions/runs/48019604506) · [Успех после исправления](https://github.com/NordManul/Devops_pro/actions/runs/48019742804)

Gitleaks получает полную историю доступных веток и тегов, маскирует найденные значения и останавливает CI при обнаружении утечки. Правила `.gitignore` исключают локальные файлы с учётными данными и реальные истории браузера, а `.dockerignore` ограничивает состав Docker-контекста. На скриншоте в **Repository secrets** нет сохранённых секретов. Релиз использует временный `GITHUB_TOKEN` GitHub Actions. [Правила Git](.gitignore) · [Правила Docker](.dockerignore) · [Скриншот настроек Secrets](docs/screenshots/github-actions-secrets.png)

## Публичный Docker-образ v1.1.0

Workflow собирает образ по Git-тегу, запускает проверочный контейнер, публикует два тега и сравнивает их digest. Отдельный runner скачивает образ по digest и проверяет интерфейс, демо, загрузку, метрики и UID `10001`. Оба тега связаны с коммитом [`31a969c`](https://github.com/NordManul/Devops_pro/commit/31a969cc4803370bbef0693cddf0b4e3151c965c). [Dockerfile](Dockerfile) · [Workflow релиза](.github/workflows/release.yml) · [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/48773917818/job/149944768194) · [Проверка скачанного образа](https://github.com/NordManul/Devops_pro/actions/runs/48773917818/job/149945036775)

| Тег | Digest образа |
| --- | --- |
| `ghcr.io/nordmanul/devops_pro:v1.1.0` | `sha256:ba1ddab4e501ce1f16e125e06b63f82ece0ca949e40fa2b30052c2179107aaa3` |
| `ghcr.io/nordmanul/devops_pro:sha-31a969cc4803370bbef0693cddf0b4e3151c965c` | Тот же digest, подтверждённый в логе публикации |

```bash
image=ghcr.io/nordmanul/devops_pro@sha256:ba1ddab4e501ce1f16e125e06b63f82ece0ca949e40fa2b30052c2179107aaa3
docker pull "$image"
docker run --rm -p 127.0.0.1:18080:8000 "$image"
```

Во втором терминале выполните `curl -fsS http://127.0.0.1:18080/health` или откройте [экран анализа](http://127.0.0.1:18080/). При запуске Compose отдельно собирается образ из текущих исходников. [Запуск через Compose](#запуск-и-проверка-api)

## Мониторинг

После загрузки демобазы выполните `up{job="app"}` в Prometheus. Значение `1` подтверждает сбор метрик API. Запрос `api_http_requests_total{job="app",route="/api/analyze",status="200"}` показывает счётчик успешных загрузок, а `api_history_analysis_duration_seconds_count{job="app",mode="upload"}` — число замеров чтения и анализа базы. CI проверяет появление метрик и доступность источника данных из Grafana. [Конфигурация Prometheus](monitoring/prometheus.yml) · [Источник Grafana](monitoring/grafana/provisioning/datasources/prometheus.yml) · [Проверка цепочки](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500)

![Grafana на стенде v1.1.0 во время нагрузочной серии 11 декабря 2026 года](docs/screenshots/grafana-api-dashboard-v1.1.0.jpg)

Окно дашборда охватывает итоговую серию 11 декабря, 14:42–14:57 МСК. Панель интенсивности показывает среднее за 2 минуты. Панель p95 использует серверную гистограмму Prometheus.

Для серии на `v1.1.0` сохранены ответы Prometheus с временными границами каждого замера. Все 43 сохранённые точки `up{job="app"}` равны `1`. [Измерения Prometheus по каждому прогону](load-tests/results/v1.1.0/)

## Нагрузочное тестирование

### Итоговая серия на v1.1.0

11 декабря 2026 года, 14:42:09–14:57:09 МСК, JMeter 5.6.3 отправлял синтетическую базу на 1 000 посещений в `POST /api/analyze`. Стенд использовал опубликованный образ `v1.1.0` со встроенной моделью и новым интерфейсом. Docker было доступно 20 логических CPU и 7,62 ГиБ памяти. Каждый из трёх профилей выполнен трижды, по 60 секунд после 10 секунд разогрева. JMeter проверял `summary.visits_analyzed=1000` и `summary.truncated=false`. [Конфигурация Compose](load-tests/compose.benchmark.yml) · [Сценарий JMeter](load-tests/analyze-history.jmx) · [Скрипт серии](load-tests/run_benchmark.py) · [Окружение](load-tests/results/v1.1.0/environment.json)

| Потоков | Запросов за 3 прогона | Запросов/с, медиана (диапазон) | p95 JMeter, мс, медиана (диапазон) | p99 JMeter, мс, медиана | Ошибок |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 069 | 6,00 (5,22–6,61) | 215,20 (197,00–233,40) | 258,84 | 0 |
| 5 | 1 267 | 6,97 (6,59–7,41) | 1 123,90 (1 058,40–1 151,45) | 1 302,08 | 0 |
| 10 | 802 | 4,15 (3,73–5,12) | 3 836,25 (2 794,40–4 112,00) | 4 107,95 | 0 |

![Пропускная способность и p95 для трёх профилей нагрузки на v1.1.0](load-tests/results/v1.1.0/throughput-latency.png)

Всего получено **3 138 HTTP 200 и 0 ошибок**. Прирост счётчика Prometheus совпал с числом успешных запросов JMeter в каждом из девяти прогонов. При пяти потоках получена наибольшая медианная пропускная способность среди трёх профилей, **6,97 запроса/с**. При десяти потоках она снизилась до **4,15 запроса/с**, а медиана p95 достигла **3 836,25 мс**. [Сводка](load-tests/results/v1.1.0/summary.json) · [JTL и выгрузки Prometheus](load-tests/results/v1.1.0/)

## Приёмка v1.1.0

| Где проверили | Что проверили | Результат |
| --- | --- | --- |
| Участник 1 · PR №15 | Демо, загрузка истории, обработка ошибочного файла, навигация, фильтры и адаптивный интерфейс | Браузерная проверка описана в PR. Автоматические проверки прошли. [PR №15](https://github.com/NordManul/Devops_pro/pull/15) · [CI в PR](https://github.com/NordManul/Devops_pro/actions/runs/48755098916) |
| Отдельный runner · опубликованный образ | Скачивание по digest, интерфейс, `/health`, демо, загрузка эталонной базы и метрики | Образ запустился, демо вернуло три посещения, загрузка отразилась в `/metrics`. [Проверка образа](https://github.com/NordManul/Devops_pro/actions/runs/48773917818/job/149945036775) |
| Участник 2 · локальный Docker Compose на Windows · образ `v1.1.0` | Девять нагрузочных прогонов JMeter и сверка ответов с Prometheus | Получено 3 138 успешных ответов. Ошибок нет, счётчики совпали во всех прогонах. [Замеры](#итоговая-серия-на-v110) · [Дашборд Grafana](#мониторинг) |

## Дополнительные проверки по ТЗ

- **§5.3. Анализ безопасности.** CI проверяет код с помощью Bandit и зависимости с помощью `pip-audit`. JSON-отчёты сохраняются в артефакте `security-reports`. Bandit отметил импорт `pickle` (`B403`) и загрузку модели (`B301`). Этот путь доступен при настройке `MODEL_PATH` оператором и требует доверенного локального файла. Встроенная модель загружается из JSON. В CI Bandit не нашёл замечаний высокой серьёзности, а `pip-audit` не нашёл известных уязвимостей. [Лог задания security](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982448940) · [Артефакт security-reports](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/artifacts/16523320173)
- **§5.5. Оповещение и восстановление.** Правило **API недоступен** создаётся при запуске Grafana. В проверке на Compose-стенде Grafana показала Normal при рабочем API и Firing после его остановки. После запуска API вернул `/health` со встроенной моделью, а правило перешло в Normal. Отдельный тест подтверждает, что при недоступном файле модели API продолжает анализ по правилам и сообщает `model_loaded:false`. [Правило Grafana](monitoring/grafana/provisioning/alerting/api-availability.yml) · [Лог полного цикла](https://github.com/NordManul/Devops_pro/actions/runs/48784855837/job/149982449500) · [Код проверки](scripts/ci/smoke_compose.py) · [Ручная проверка](README.md#проверка-оповещения-о-сбое-api) · [Тест недоступности модели](tests/test_history_api.py)

## Сценарий защиты

1. Показать изменение в PR, автоматическую проверку и пример исправления падавшего теста. [Изменение интерфейса](https://github.com/NordManul/Devops_pro/pull/15) · [Падение и исправление CI](#ci-статический-анализ-и-секреты)
2. Показать сборку по тегу, опубликованный digest и запуск образа. [Релиз](#публичный-docker-образ-v110)
3. Поднять стенд, открыть демо и загрузить синтетическую базу. В Prometheus выполнить `up{job="app"}` и показать появление счётчика загрузок. Открыть дашборд Grafana. [Команды запуска](#запуск-и-проверка-api) · [Сценарий показа интерфейса](README.md#сценарий-показа)
4. Показать таблицу и график итоговых замеров, затем открыть один JTL и соответствующую выгрузку Prometheus. [Пара исходных файлов одного прогона](load-tests/results/v1.1.0/round-01-users-01/)

## Известные ограничения и готовность к защите

- При конфликте порта `9090` на Windows запускать стенд с `PROMETHEUS_HOST_PORT=19090`. При отсутствии точек сразу после старта дождаться сбора метрик и выполнить запрос к API. [Инструкция по мониторингу](README.md#мониторинг-и-нагрузочные-сценарии)
- По умолчанию API анализирует до 5 000 посещений и указывает усечение в `summary.truncated`. Для синтетической базы на 10 000 посещений задайте `HISTORY_MAX_ROWS=10000`. Настройки размера файла и режима модели описаны в [README](README.md#настройки).

Все десять обязательных пунктов подтверждены для `v1.1.0`. На защите остаётся провести живой показ по сценарию выше. Проверка безопасности и демонстрация восстановления подтверждены отдельными заданиями GitHub Actions.
