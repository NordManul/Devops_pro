# Отчёт по DevOps-проекту Devops_pro

Devops_pro — локальный REST-сервис на Python и FastAPI для анализа копии истории Chromium. Пользователь загружает SQLite-файл `History` или открывает синтетическое демо и получает календарь посещений, категории доменов и список адресов для ручной проверки. Встроенная модель оценивает URL локально.

Текущий релиз **`v1.2.0`** собран из коммита `dfc426e`. Для него прошли CI, короткий тест JMeter перед публикацией и проверка трассировки на образе, скачанном из GHCR. На опубликованном образе выполнили полную серию JMeter из девяти замеров. [Коммит релиза](https://github.com/NordManul/Devops_pro/commit/dfc426ed1500553eeec50452a9e8da0a13d090aa) · [Релизный запуск GitHub Actions](https://github.com/NordManul/Devops_pro/actions/runs/49291826609) · [Полная нагрузочная серия](#полная-серия-на-v120)

## Обязательные требования ТЗ

| № | Требование | Результат и доказательства |
| ---: | --- | --- |
| 1 | Публичный Git-репозиторий | Исходный код, конфигурации и история изменений доступны в [репозитории](https://github.com/NordManul/Devops_pro). |
| 2 | Отсутствие секретов в репозитории | Gitleaks просканировал 60 коммитов и сообщил, что утечек не нашёл. [Лог сканирования](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151660989765) · [Правила Git](.gitignore) · [Скриншот настроек Secrets](docs/screenshots/github-actions-secrets.png) |
| 3 | README с инструкцией запуска | Описаны клонирование, запуск стенда и проверка сервиса. [Быстрый старт](README.md#быстрый-старт) |
| 4 | Минимум два HTTP-эндпоинта, включая `/health` | Проверены `GET /health`, `GET /api/demo` и `POST /api/analyze`. [Примеры запросов](README.md#api) · [Тесты API](tests/test_history_api.py) · [Проверка образа](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151668874550) |
| 5 | CI при push и PR в `main` | Успешные запуски на PR выпуска, после слияния и на релизном теге. [CI в PR №20](https://github.com/NordManul/Devops_pro/actions/runs/49290741879) · [CI на main](https://github.com/NordManul/Devops_pro/actions/runs/49291784583) · [CI релиза](https://github.com/NordManul/Devops_pro/actions/runs/49291826609) · [Workflow](.github/workflows/ci.yml) |
| 6 | Статический анализ кода | Ruff проверяет код сервиса и тесты по расширенному набору правил. Отдельный шаг проверяет форматирование. [Настройки](ruff.toml) · [Code quality](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151660989836) |
| 7 | Запуск через Docker Compose одной командой | Compose запускает API, Prometheus, Grafana и Jaeger. [Конфигурация](docker-compose.release.yml) · [Инструкция](README.md#запуск-опубликованного-стенда-с-jaeger) · [Проверка опубликованного стенда](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151668874550) |
| 8 | Версионированный образ контейнера | Образ `v1.2.0` и тег с SHA исходников опубликованы с одинаковым digest. [Реестр GHCR](https://github.com/NordManul/Devops_pro/pkgs/container/devops_pro) · [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151662808241) · [Скачивание и запуск](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151668874550) |
| 9 | Метрики Prometheus и дашборд Grafana | CI подтвердил счётчик и гистограмму после загрузки и работу источника данных Grafana. Для полной серии сохранены скриншот и данные панелей. [Prometheus](monitoring/prometheus.yml) · [Лог проверки](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151661287821) · [Дашборд во время теста](#мониторинг) |
| 10 | Нагрузочное тестирование с отчётом | Короткая проверка перед публикацией и девять замеров на опубликованном v1.2.0. [Релизный тест](#проверка-jmeter-перед-публикацией-v120) · [Таблица и вывод](#полная-серия-на-v120) · [Измерения](load-tests/results/v1.2.0/) |

## Архитектура

Интерфейс обращается к FastAPI. Сервис читает временную копию SQLite в режиме только чтения и возвращает JSON. Prometheus опрашивает `/metrics`, Grafana получает данные из Prometheus. GitHub Actions проверяет изменения, Docker Compose запускает стенд, JMeter проверяет API под нагрузкой. [Диаграмма и описание](README.md#архитектура)

## Запуск и проверка API

Из корня репозитория запустите опубликованный стенд.

```bash
docker compose -f docker-compose.yml -f docker-compose.release.yml up -d --no-build --wait
```

[Приложение](http://127.0.0.1:8000/) доступно на порту 8000, [Swagger UI](http://127.0.0.1:8000/docs) на `/docs`, [Prometheus](http://127.0.0.1:9090/) на 9090, [Grafana](http://127.0.0.1:3000/) на 3000 и [Jaeger](http://127.0.0.1:16686/) на 16686.

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/demo
curl -fsS -F "file=@data/demo/demo_history.sqlite" http://127.0.0.1:8000/api/analyze
```

`/health` возвращает `{"status":"ok","model_loaded":true}`. Демо и загрузка эталонного файла возвращают HTTP 200, три посещения и два уникальных домена. [Контракт API](README.md#api)

## CI, покрытие и безопасность

Отдельные задания проверяют качество кода и форматирование, тесты с покрытием, историю на секреты, безопасность зависимостей и Docker-стенд. Итоговый `checks` проверяет результаты всех пяти заданий. В CI релиза прошли **66 тестов**. Два теста исследовательского сборщика выполняются по отдельной команде. Покрытие с учётом ветвей условий составило **94,24%** для модулей, перечисленных в `.coveragerc`. В `test-reports` сохраняются HTML, Coverage XML и JUnit XML. [Настройки покрытия](.coveragerc) · [Лог тестов](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151660989407) · [Артефакт test-reports](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/artifacts/16753892732)

Сбой автопроверки показан отдельной парой запусков с тестом multipart-загрузки. [Сбой](https://github.com/NordManul/Devops_pro/actions/runs/48019604506) · [Исправление](https://github.com/NordManul/Devops_pro/actions/runs/48019742804)

Gitleaks просматривает историю и маскирует возможные совпадения. Правила Git и Docker исключают локальные данные и известные шаблоны файлов с секретами. Bandit и `pip-audit` проверяют код и Python-зависимости. В запуске релиза Bandit сообщил об отсутствии замечаний высокой серьёзности, а `pip-audit` — об отсутствии известных уязвимостей в проверенных зависимостях. [Правила Git](.gitignore) · [Правила Docker](.dockerignore) · [Лог security](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151660989761)

## Публичный Docker-образ v1.2.0

Релизный workflow по тегу вызывает CI на том же коммите. Задание `publish` сверяет SHA исходников, собирает образ с OpenTelemetry и проверяет его с JMeter и Jaeger. После успешных проверок публикуются два тега с одним digest. Отдельное задание `verify-pull` скачивает образ по digest и проверяет версию, ревизию, API, интерфейс, метрики, UID `10001` и экспорт трассы с тремя этапами обработки истории. [Workflow](.github/workflows/release.yml) · [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151662808241) · [Независимая проверка](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151668874550)

| Тег | Digest образа |
| --- | --- |
| `ghcr.io/nordmanul/devops_pro:v1.2.0` | `sha256:d5ac9c9109ff0cd90cdf14c1107fcca65ba722083281bb2965a86b351357f9e2` |
| `ghcr.io/nordmanul/devops_pro:sha-dfc426ed1500553eeec50452a9e8da0a13d090aa` | Тот же digest |

```bash
image=ghcr.io/nordmanul/devops_pro@sha256:d5ac9c9109ff0cd90cdf14c1107fcca65ba722083281bb2965a86b351357f9e2
docker pull "$image"
docker run --rm -p 127.0.0.1:18080:8000 "$image"
```

Во втором терминале выполните `curl -fsS http://127.0.0.1:18080/health`. Для запуска вместе с Prometheus, Grafana и Jaeger используйте Compose. [Инструкция](README.md#запуск-опубликованного-стенда-с-jaeger)

## Мониторинг

После загрузки синтетической базы выполните `up{job="app"}` в Prometheus. Значение `1` означает, что опрос цели прошёл успешно. Счётчик `api_http_requests_total{job="app",route="/api/analyze",status="200"}` растёт после успешных загрузок. Grafana показывает доступность сбора, интенсивность, p95 и ошибки. В релизном CI проверено, что Grafana получает метрику через свой источник Prometheus. [Конфигурация Prometheus](monitoring/prometheus.yml) · [Панели Grafana](monitoring/grafana/dashboards/api.json) · [Лог интеграции](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151661287821)

На скриншоте Grafana показан стенд **v1.2.0** за 14 декабря 2026 года, 16:24:27–16:39:31 МСК. Интервал включает последний опрос Prometheus после окончания JMeter. Во всех **61 сохранённой точке** `up=1` и счётчик ошибок загрузки за 5 минут равен нулю. Для графиков интенсивности и p95 Grafana использует скользящее окно в две минуты. [Данные четырёх панелей](load-tests/results/v1.2.0/grafana-panel-series.json)

![Дашборд Grafana во время полной нагрузочной серии v1.2.0](docs/screenshots/grafana-api-dashboard-v1.2.0.png)

## Нагрузочное тестирование

### Проверка JMeter перед публикацией v1.2.0

JMeter 5.6.3 в задании `publish` загрузил синтетическую базу из 1 000 посещений в `POST /api/analyze`. Один поток работал 10 секунд. Получено **103 запроса, 0 ошибок, p95 97,9 мс**. В проверке учитываются HTTP 200, 1 000 обработанных посещений и `truncated=false`. [Сценарий](load-tests/analyze-history.jmx) · [Код проверки](load-tests/run_release_smoke.py) · [Лог](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151662808241) · [Артефакт release-jmeter](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/artifacts/16752959951)

### Полная серия на v1.2.0

14 декабря 2026 года, 16:24:27–16:39:27 МСК. В Docker Compose запустили опубликованный образ v1.2.0 по digest вместе с Prometheus, Grafana и Jaeger. Docker было доступно 20 логических CPU и 7,62 ГиБ памяти. JMeter 5.6.3 загружал синтетическую SQLite-базу с 1 000 посещений в `POST /api/analyze`. Выполнили три раунда с профилями 1, 5 и 10 потоков. На каждый замер отводилось 60 секунд после 10 секунд разогрева. В таблице приведены медианы трёх замеров для каждого профиля. [Стенд](load-tests/compose.benchmark.yml) · [Скрипт](load-tests/run_benchmark.py) · [Окружение](load-tests/results/v1.2.0/environment.json)

| Потоков | Запросов за 3 прогона | Запросов/с, медиана (диапазон) | p95 JMeter, мс, медиана (диапазон) | p99 JMeter, мс, медиана | Ошибок |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 210 | 6,70 (6,52–7,00) | 206,20 (198,30–207,00) | 243,00 | 0 |
| 5 | 1 372 | 7,37 (7,25–8,11) | 1 009,85 (898,55–1 042,45) | 1 236,81 | 0 |
| 10 | 808 | 4,58 (3,51–5,04) | 3 655,60 (2 658,30–4 130,80) | 3 895,80 | 0 |

Зафиксировано **3 390 запросов**, все завершились с HTTP 200. JMeter отметил **0 ошибок**. Число запросов и коды ответов совпали с Prometheus в **9 из 9 прогонов**. Среди проверенных профилей наибольшая медианная пропускная способность была при 5 потоках. При 10 потоках она снизилась с 7,37 до 4,58 запроса/с, а медиана p95 выросла с 1 009,85 до 3 655,60 мс. [Сводка](load-tests/results/v1.2.0/summary.json) · [JTL и выгрузки Prometheus](load-tests/results/v1.2.0/) · [Дашборд во время серии](#мониторинг)

## Приёмка v1.2.0

| Где | Что подтверждено |
| --- | --- |
| CI на PR №20 и после слияния | Прошли автоматические проверки ветки и основной линии. [PR №20](https://github.com/NordManul/Devops_pro/pull/20) · [CI на main](https://github.com/NordManul/Devops_pro/actions/runs/49291784583) |
| CI на релизном теге | Полный набор проверок исходников и Compose на ревизии релиза. [Релиз](https://github.com/NordManul/Devops_pro/actions/runs/49291826609) · [Итоговый checks](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151662748851) |
| Релизный Docker-образ | 103 успешные загрузки перед публикацией. Трассировка прошла проверку до публикации и после скачивания из GHCR. [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151662808241) · [Скачивание](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151668874550) |
| Нагрузочный стенд на образе v1.2.0 | Девять замеров, 3 390 ответов HTTP 200, 0 ошибок. Сверка с Prometheus прошла в каждом замере. [Данные](load-tests/results/v1.2.0/) · [Дашборд Grafana](#мониторинг) |

## Дополнительные проверки по ТЗ

- **§5.2. Автоматизация выпуска.** Пуш релизного Git-тега запускает проверку исходников, сборку, JMeter, проверку Jaeger, публикацию и проверку скачанного образа. Опубликованный образ запускается по инструкции Compose. [Релизный запуск](https://github.com/NordManul/Devops_pro/actions/runs/49291826609)
- **§5.3. Безопасность.** Bandit и `pip-audit` сохраняют отчёты в `security-reports`. Замечания B403 и B301 относятся к импорту `pickle` и загрузке внешнего артефакта модели. Этот путь требует доверенного локального файла, который задаёт оператор. Встроенная модель хранится в JSON. [Лог security](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151660989761) · [Артефакт security-reports](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/artifacts/16751893492)
- **§5.5. Оповещение и восстановление.** При остановке API Grafana перешла из Normal в Firing. После перезапуска `/health` подтвердил работу со встроенной моделью, а правило вернулось в Normal. Тесты API также покрывают отсутствующую и повреждённую модель. [Правило](monitoring/grafana/provisioning/alerting/api-availability.yml) · [Лог восстановления](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151661287821) · [Тесты API](tests/test_history_api.py)

## Трассировка запросов в Jaeger

Обычный запуск Docker Compose автоматически подхватывает [конфигурацию трассировки](docker-compose.override.yml)
и запускает Jaeger вместе с приложением, Prometheus и Grafana. При загрузке истории
OpenTelemetry создаёт трассу `POST /api/analyze` и отправляет её в Jaeger по OTLP/HTTP.
На скачанном образе `v1.2.0` CI подтвердил получение трассы
`4470542169654c68ab87de87aeac4221` с тремя спанами обработки истории.
[Проверка трассировки после скачивания](https://github.com/NordManul/Devops_pro/actions/runs/49291826609/job/151668874550)

**Проверка на отдельном стенде трассировки.** Jaeger получил трассу
`2d357e947e233ba1d1aeea2b3427c7f9` сервиса `devops-pro-api`
14 декабря 2026 года в 13:34:21 МСК. API вернул HTTP 200.
Перед проверкой `/health` на порту `18081` подтвердил, что модель загружена.

| Спан | Что измеряет | Длительность, мс |
| --- | --- | ---: |
| `POST /api/analyze` | Весь HTTP-запрос | 212,48 |
| `history.copy_upload` | Копирование загрузки во временный файл | 0,12 |
| `history.read_sqlite` | Проверка базы и чтение посещений | 0,77 |
| `history.analyze` | Анализ посещений, оценка URL и формирование сводки | 206,77 |

![Трасса POST /api/analyze со статусом HTTP 200 и тремя этапами анализа](docs/screenshots/jaeger-history-trace.png)

*Трасса `2d357e9` на временной шкале Jaeger. Интерфейс округляет общую длительность до 212 мс. Точные значения приведены в таблице.*

В этом запросе на `history.analyze` пришлось около **97%** времени. Служебные
спаны `http receive` и `http send` показывают чтение запроса и передачу ответа.
В атрибуты спанов этапов не добавляются адреса из истории, имя файла или его содержимое.

**Как повторить.** Запустите стенд из корня проекта и отправьте синтетическую базу.

```bash
docker compose up -d --wait
curl -fsS -F "file=@data/demo/demo_history.sqlite" http://127.0.0.1:8000/api/analyze
```

Откройте [Jaeger](http://127.0.0.1:16686/), выберите `devops-pro-api`
и нажмите **Find Traces**. В трассе `POST /api/analyze` откройте дочерние
спаны и сравните их длительности. [Инструкция в README](README.md#трассировка-в-jaeger)

## Сценарий защиты

1. Открыть PR №20, показать Jobs, лог Ruff и отчёт Coverage. Для демонстрации отказа использовать сохранённый падавший тест. [PR №20](https://github.com/NordManul/Devops_pro/pull/20) · [CI и отчёты](#ci-покрытие-и-безопасность)
2. Открыть релиз `v1.2.0`, показать сверку коммита, шаг JMeter, digest в логе публикации и независимую проверку API и трассы. [Релиз](#публичный-docker-образ-v120)
3. Поднять стенд, открыть демо и загрузить синтетический файл. Проверить `/health`, `up{job="app"}` и увеличение счётчика загрузок после опроса Prometheus. [Команды запуска](#запуск-и-проверка-api) · [Сценарий интерфейса](README.md#сценарий-показа)
4. Показать таблицу полной серии и дашборд Grafana за тот же интервал, затем открыть JTL и выгрузку Prometheus для одного измерения. [Пример прогона](load-tests/results/v1.2.0/round-01-users-01/) · [Все результаты](#полная-серия-на-v120)
5. Открыть Jaeger и показать, сколько заняли копирование файла, чтение SQLite и анализ. [Трассировка](#трассировка-запросов-в-jaeger)

## Условия воспроизведения

- При конфликте порта Prometheus `9090` поднимите обычный стенд с `PROMETHEUS_HOST_PORT=19090`. Для нагрузочной серии отдельный Compose-проект использует порты 18080, 19091, 13000 и 16687 для API, Prometheus, Grafana и Jaeger соответственно. [Инструкция](README.md#мониторинг-и-нагрузочные-сценарии)
- По умолчанию API анализирует до 5 000 посещений и сообщает об усечении через `summary.truncated`. [Настройки](README.md#настройки)
- Артефакты релизного workflow доступны 14 дней. Журналы заданий содержат результаты CI, JMeter и публикации. [Запуск релиза](https://github.com/NordManul/Devops_pro/actions/runs/49291826609)
