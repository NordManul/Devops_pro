# Отчёт по DevOps-проекту Devops_pro

Devops_pro — локальный REST-сервис на Python и FastAPI для анализа копии истории Chromium. Пользователь загружает SQLite-файл `History` или открывает синтетическое демо и получает сводку посещений, временную шкалу и признаки адресов для ручной проверки.

Проверенная ревизия `main` — [`4e66fa9`](https://github.com/NordManul/Devops_pro/commit/4e66fa9ec509104ce1601b108c5ce140c44b19a0). Опубликованный образ, использованный при приёмке и нагрузочных замерах, — [`v1.0.2`](#публичный-docker-образ-v102).

## Обязательные требования ТЗ

| № | Требование | Результат и доказательства |
| ---: | --- | --- |
| 1 | Публичный Git-репозиторий | Выполнено. Исходный код и конфигурации доступны в основной ветке. [Репозиторий](https://github.com/NordManul/Devops_pro) |
| 2 | Отсутствие секретов в репозитории | Подтверждено проверкой. Gitleaks просканировал 41 коммит в итоговом CI и не нашёл совпадений. [Лог Gitleaks](https://github.com/NordManul/Devops_pro/actions/runs/48354142871/job/148482546037) · [Правила исключения](.gitignore) · [Скриншот Settings → Secrets](docs/screenshots/github-actions-secrets.png) |
| 3 | README с инструкцией запуска | Выполнено. Описаны клонирование, запуск стенда и проверка сервиса. [Быстрый старт](README.md#быстрый-старт) |
| 4 | Минимум два HTTP-эндпоинта, включая `/health` | Выполнено. Проверены `GET /health`, `GET /api/demo` и `POST /api/analyze`. [Примеры curl и ожидаемые ответы](README.md#api) · [Автотесты API](tests/test_history_api.py) |
| 5 | CI при push в `main` и PR в `main` | Выполнено. GitHub Actions автоматически запустил проверки на последнем PR и после его слияния. [Настройки и история CI](https://github.com/NordManul/Devops_pro/actions/workflows/ci.yml) · [PR](https://github.com/NordManul/Devops_pro/actions/runs/48352855210) · [Push в `main`](https://github.com/NordManul/Devops_pro/actions/runs/48354142871) |
| 6 | Статический анализ кода | Выполнено. Ruff завершился успешно с правилами `I001` и `F401`. [Конфигурация Ruff](ruff.toml) · [Лог Run Ruff](https://github.com/NordManul/Devops_pro/actions/runs/48354142871/job/148482546037) |
| 7 | Запуск через Docker Compose одной командой | Выполнено. Команда из README поднимает API, Prometheus и Grafana. [Docker Compose](docker-compose.yml) · [Команда запуска](README.md#docker-compose) · [Проверка стенда в CI](https://github.com/NordManul/Devops_pro/actions/runs/48354142871/job/148482546037) |
| 8 | Версионированный образ контейнера | Выполнено. В GHCR опубликован один образ с тегами версии и SHA исходников. Скачивание по digest и запуск проверены на отдельном runner. [Пакет GHCR](https://github.com/NordManul/Devops_pro/pkgs/container/devops_pro) · [Публикация тегов](https://github.com/NordManul/Devops_pro/actions/runs/48325940422/job/148380919262) · [Команда скачивания](#публичный-docker-образ-v102) |
| 9 | Метрики Prometheus и дашборд Grafana | Выполнено. Есть панели доступности сбора, интенсивности, p95 и ошибок. [Prometheus](monitoring/prometheus.yml) · [Дашборд](monitoring/grafana/dashboards/api.json) · [Скриншот](docs/screenshots/grafana-api-dashboard.png) · [Живая проверка в CI](https://github.com/NordManul/Devops_pro/actions/runs/48354142871/job/148482546037) |
| 10 | Нагрузочное тестирование с отчётом | Выполнено. Девять замеров, 6 130 запросов, 0 ошибок, счётчики Prometheus совпали во всех прогонах. [JMeter-сценарий](load-tests/analyze-history.jmx) · [Таблица результатов](#итоговая-серия-на-v102) · [Проверяемые исходные данные](load-tests/results/v1.0.2/) |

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

На стандартном стенде `/health` возвращает `{"status":"ok","model_loaded":false}`. Демо и загрузка эталонной базы возвращают HTTP 200, `summary.visits_analyzed: 3` и `summary.unique_domains: 2`.

## CI, статический анализ и секреты

Итоговый CI выполнил проверку зависимостей, Ruff, 21 тест pytest, сквозную проверку Compose и запуск отдельного контейнера. Две проверки исследовательского сборщика запускаются отдельным профилем. Для проверки реакции CI на ошибку сохранена пара запусков с тестом multipart-загрузки. [Workflow](.github/workflows/ci.yml) · [Итоговый лог](https://github.com/NordManul/Devops_pro/actions/runs/48354142871/job/148482546037) · [Упавший тест](https://github.com/NordManul/Devops_pro/actions/runs/48019604506) · [Успех после исправления](https://github.com/NordManul/Devops_pro/actions/runs/48019742804)

Gitleaks получает полную историю доступных веток и тегов, маскирует найденные значения и останавливает CI при обнаружении утечки. Правила `.gitignore` исключают локальные файлы с учётными данными и реальные истории браузера, а `.dockerignore` ограничивает состав Docker-контекста. На скриншоте в **Repository secrets** нет сохранённых секретов. Релиз использует временный `GITHUB_TOKEN` GitHub Actions. [Правила Git](.gitignore) · [Правила Docker](.dockerignore) · [Скриншот настроек Secrets](docs/screenshots/github-actions-secrets.png)

## Публичный Docker-образ v1.0.2

Workflow собирает образ по Git-тегу, запускает проверочный контейнер, публикует два тега и сравнивает их digest. Отдельный runner скачивает образ по digest и проверяет интерфейс, демо, загрузку, метрики и UID `10001`. Оба тега связаны с коммитом [`76e3866`](https://github.com/NordManul/Devops_pro/commit/76e38662a4bacc2add2dbfc4ac0408c6b83cf57a). [Dockerfile](Dockerfile) · [Workflow релиза](.github/workflows/release.yml) · [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/48325940422/job/148380919262) · [Проверка скачанного образа](https://github.com/NordManul/Devops_pro/actions/runs/48325940422/job/148381358649)

| Тег | Digest образа |
| --- | --- |
| `ghcr.io/nordmanul/devops_pro:v1.0.2` | `sha256:b8b1dc4e2f3dbdc03faec63101de3a8e94a2e4f56a5867a8441e79ec7d385bbe` |
| `ghcr.io/nordmanul/devops_pro:sha-76e38662a4bacc2add2dbfc4ac0408c6b83cf57a` | Тот же digest, подтверждённый в логе публикации |

```bash
image=ghcr.io/nordmanul/devops_pro@sha256:b8b1dc4e2f3dbdc03faec63101de3a8e94a2e4f56a5867a8441e79ec7d385bbe
docker pull "$image"
docker run --rm -p 127.0.0.1:18080:8000 "$image"
```

Во втором терминале выполните `curl -fsS http://127.0.0.1:18080/health` или откройте [экран анализа](http://127.0.0.1:18080/). При запуске Compose отдельно собирается образ из текущих исходников. [Запуск через Compose](#запуск-и-проверка-api)

## Мониторинг

После загрузки демобазы выполните `up{job="app"}` в Prometheus. Значение `1` подтверждает сбор метрик API. Запрос `api_http_requests_total{job="app",route="/api/analyze",status="200"}` показывает счётчик успешных загрузок, а `api_history_analysis_duration_seconds_count{job="app",mode="upload"}` — число замеров чтения и анализа базы. CI проверяет появление метрик и доступность источника данных из Grafana. [Конфигурация Prometheus](monitoring/prometheus.yml) · [Источник Grafana](monitoring/grafana/provisioning/datasources/prometheus.yml) · [Проверка цепочки](https://github.com/NordManul/Devops_pro/actions/runs/48354142871/job/148482546037)

![Рабочий дашборд Grafana во время предварительного прогона 8 декабря](docs/screenshots/grafana-api-dashboard.png)

Для итоговой серии отдельно сохранены ответы Prometheus с совпадающими временными границами. Все 42 сохранённые точки `up{job="app"}` равны `1`. [Измерения Prometheus по каждому прогону](load-tests/results/v1.0.2/)

## Нагрузочное тестирование

### Итоговая серия на v1.0.2

9 декабря 2026 года, 18:08:36–18:23:38 МСК, JMeter 5.6.3 отправлял синтетическую базу на 1 000 посещений в `POST /api/analyze`. Измерения выполнены на локальном Docker Compose с опубликованным образом по digest. Docker было доступно 20 логических CPU и 7,62 ГиБ памяти. Каждый из трёх профилей выполнен трижды, по 60 секунд после 10 секунд разогрева. Проверялось совпадение количества посещений и `truncated=false`. [Конфигурация стенда](load-tests/compose.benchmark.yml) · [Сценарий JMeter](load-tests/analyze-history.jmx) · [Скрипт серии](load-tests/run_benchmark.py) · [Параметры стенда](load-tests/results/v1.0.2/environment.json)

| Потоков | Запросов за 3 прогона | Запросов/с, медиана (диапазон) | p95 JMeter, мс, медиана (диапазон) | p99 JMeter, мс, медиана | Ошибок |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3 324 | 18,90 (17,26–19,35) | 56 (55–66) | 70 | 0 |
| 5 | 1 743 | 10,49 (7,91–10,54) | 636 (630–801) | 680 | 0 |
| 10 | 1 063 | 5,58 (5,35–6,55) | 2 049 (1 783–2 191) | 2 266 | 0 |

![Пропускная способность и p95 для 1, 5 и 10 потоков](load-tests/results/v1.0.2/throughput-latency.png)

Всего получено **6 130 HTTP 200**. Прирост счётчика успешных загрузок Prometheus совпал с результатом JMeter в каждом прогоне. На проверенном стенде при переходе от 1 к 10 потокам медианная интенсивность снизилась с 18,90 до 5,58 запроса/с, а медиана p95 выросла с 56 до 2 049 мс. Для сравнения профилей использован клиентский p95 JMeter. Серверный p95 Prometheus оценивается по интервалам гистограммы, поэтому широкие интервалы снижают точность оценки. [Сводка](load-tests/results/v1.0.2/summary.json) · [Девять JTL и девять выгрузок Prometheus](load-tests/results/v1.0.2/) · [Метод расчёта Prometheus](https://prometheus.io/docs/prometheus/latest/querying/functions/#histogram_quantile)

## Перекрёстная проверка Дня 3

| Кто и какая версия | Что проверено | Результат |
| --- | --- | --- |
| Участник 1 · Windows · [`214765e`](https://github.com/NordManul/Devops_pro/commit/214765ee3a440f2c0b3d1f45f706d7e63a5f5df8) | Демо и эталонная база, карточка с клавиатуры, мобильный вид, поиск домена за пределами первых 100 строк. Пустая база, повреждённый файл, лимиты загрузки и посещений | Пройдено. Фильтр нашёл `d100.test` в наборе на 105 доменов. При лимите 5 000 файл на 10 000 посещений обработан частично, при `HISTORY_MAX_ROWS=10000` — целиком. [CI этого коммита](https://github.com/NordManul/Devops_pro/actions/runs/48320805731) |
| Участник 2 · Windows · [свежий клон `767783f`](https://github.com/NordManul/Devops_pro/commit/767783fbad3b411f842ae598202d10634a72aa44) · образ `v1.0.2` | Демо, карточка события, загрузка эталонной и повреждённой базы, возврат к демо после ошибки. Нагрузочная серия по digest | Пройдено. Демо и загрузка дали по 3 посещения и 2 домена. Карточка `192.0.2.10` открылась. Ошибка повреждённого файла отображалась на экране, повторное демо сработало. Все девять прогонов завершились без ошибок. [Нагрузочная серия](#итоговая-серия-на-v102) |

## Сценарий защиты

1. Показать изменение в PR, автоматическую проверку и пример исправления падавшего теста. [Изменение интерфейса и метрик](https://github.com/NordManul/Devops_pro/pull/7) · [Падение и исправление CI](#ci-статический-анализ-и-секреты)
2. Показать сборку по тегу, опубликованный digest и запуск образа. [Релиз](#публичный-docker-образ-v102)
3. Поднять стенд, открыть демо и загрузить синтетическую базу. В Prometheus выполнить `up{job="app"}` и показать появление счётчика загрузок. Открыть дашборд Grafana. [Команды запуска](#запуск-и-проверка-api) · [Сценарий показа интерфейса](README.md#сценарий-показа)
4. Показать таблицу и график итоговых замеров, затем открыть один JTL и соответствующую выгрузку Prometheus. [Пара исходных файлов одного прогона](load-tests/results/v1.0.2/round-01-users-01/)

## Известные ограничения и готовность к защите

- При конфликте порта `9090` на Windows запускать стенд с `PROMETHEUS_HOST_PORT=19090`. При отсутствии точек сразу после старта дождаться сбора метрик и выполнить запрос к API. [Инструкция по мониторингу](README.md#мониторинг-и-нагрузочные-сценарии)
- По умолчанию API анализирует до 5 000 посещений и указывает усечение в `summary.truncated`. Для синтетической базы на 10 000 посещений задайте `HISTORY_MAX_ROWS=10000`. Настройки размера файла и режима модели описаны в [README](README.md#настройки).
- В итоговом CI остаются предупреждения о версии `actions/setup-python` и об использовании `httpx` со Starlette TestClient. Итоговый прогон завершился успешно. [Лог CI](https://github.com/NordManul/Devops_pro/actions/runs/48354142871/job/148482546037)

Все десять обязательных пунктов подтверждены. Дополнительно реализованы публикация проверенного образа по тегу и поиск секретов в CI. На защите остаётся провести живой показ по сценарию выше.
