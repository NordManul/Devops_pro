# Отчёт по DevOps-проекту Devops_pro

Devops_pro — локальный REST-сервис на Python и FastAPI для анализа копии истории Chromium. Пользователь загружает SQLite-файл `History` или открывает синтетическое демо и получает календарь посещений, категории доменов и список адресов для ручной проверки. Встроенная модель оценивает URL локально.

Полную нагрузочную серию выполнили на образе **`v1.1.1`**, собранном из коммита [`d6407ce`](https://github.com/NordManul/Devops_pro/commit/d6407ce90aa73f0697bf955f2137050fb73a4c66). [Релизный запуск GitHub Actions](https://github.com/NordManul/Devops_pro/actions/runs/48981522006) подтвердил полный CI, проверку нагрузки перед публикацией и запуск скачанного образа. [Полная серия JMeter на опубликованном образе](#полная-серия-на-v111) повторена отдельно.

## Обязательные требования ТЗ

| № | Требование | Результат и доказательства |
| ---: | --- | --- |
| 1 | Публичный Git-репозиторий | Исходный код, конфигурации и история изменений доступны в [репозитории](https://github.com/NordManul/Devops_pro). |
| 2 | Отсутствие секретов в репозитории | Gitleaks просканировал 56 коммитов и сообщил, что утечек не нашёл. [Лог сканирования](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655266996) · [Правила Git](.gitignore) · [Скриншот настроек Secrets](docs/screenshots/github-actions-secrets.png) |
| 3 | README с инструкцией запуска | Описаны клонирование, запуск стенда и проверка сервиса. [Быстрый старт](README.md#быстрый-старт) |
| 4 | Минимум два HTTP-эндпоинта, включая `/health` | Проверены `GET /health`, `GET /api/demo` и `POST /api/analyze`. [Примеры запросов](README.md#api) · [Тесты API](tests/test_history_api.py) · [Проверка образа](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656283270) |
| 5 | CI при push и PR в `main` | Успешные запуски [на PR №16](https://github.com/NordManul/Devops_pro/actions/runs/48980518613), [после слияния](https://github.com/NordManul/Devops_pro/actions/runs/48980847698) и [на релизном теге](https://github.com/NordManul/Devops_pro/actions/runs/48981522006). [Workflow](.github/workflows/ci.yml) |
| 6 | Статический анализ кода | Ruff проверяет код сервиса и тесты по расширенному набору правил. Отдельный шаг проверяет форматирование. [Настройки](ruff.toml) · [Code quality](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655266940) |
| 7 | Запуск через Docker Compose одной командой | Команда из README запускает API, Prometheus, Grafana и Jaeger. [Базовый Compose](docker-compose.yml) · [Трассировка по умолчанию](docker-compose.override.yml) · [Инструкция](README.md#docker-compose) · [Проверка стенда релиза v1.1.1](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655374869) |
| 8 | Версионированный образ контейнера | Образ `v1.1.1` и тег с SHA исходников опубликованы с одинаковым digest. [Реестр GHCR](https://github.com/NordManul/Devops_pro/pkgs/container/devops_pro) · [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656028144) · [Скачивание и запуск](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656283270) |
| 9 | Метрики Prometheus и дашборд Grafana | CI подтвердил появление счётчика и гистограммы после загрузки, наличие панелей Grafana и рабочий источник данных. [Prometheus](monitoring/prometheus.yml) · [Дашборд](monitoring/grafana/dashboards/api.json) · [Лог проверки](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655374869) · [Скриншот Grafana v1.1.1](docs/screenshots/grafana-api-dashboard-v1.1.1.png) |
| 10 | Нагрузочное тестирование с отчётом | Полная серия на v1.1.1 и короткая проверка перед публикацией. [Таблица и вывод](#полная-серия-на-v111) · [Измерения](load-tests/results/v1.1.1/) |

## Архитектура

Интерфейс обращается к FastAPI. Сервис читает временную копию SQLite в режиме только чтения и возвращает JSON. Prometheus опрашивает `/metrics`, Grafana получает данные из Prometheus. GitHub Actions проверяет изменения, Docker Compose запускает стенд, JMeter проверяет API под нагрузкой. [Диаграмма и описание](README.md#архитектура)

## Запуск и проверка API

Из корня репозитория запустите стенд:

```bash
docker compose up -d --wait
```

[Приложение](http://127.0.0.1:8000/) доступно на порту 8000, [Swagger UI](http://127.0.0.1:8000/docs) на `/docs`, [Prometheus](http://127.0.0.1:9090/) на 9090, [Grafana](http://127.0.0.1:3000/) на 3000 и [Jaeger](http://127.0.0.1:16686/) на 16686.

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/demo
curl -fsS -F "file=@data/demo/demo_history.sqlite" http://127.0.0.1:8000/api/analyze
```

`/health` возвращает `{"status":"ok","model_loaded":true}`. Демо и загрузка эталонного файла возвращают HTTP 200, три посещения и два уникальных домена. [Контракт API](README.md#api)

## CI, покрытие и безопасность

Отдельные задания проверяют качество кода и форматирование, тесты с покрытием, историю на секреты, безопасность зависимостей и Docker-стенд. Итоговый `checks` проверяет результаты всех пяти заданий. В CI релиза прошли **66 тестов**. Два теста исследовательского сборщика выполняются по отдельной команде. Покрытие с учётом ветвей условий составило **94,74%** для модулей, перечисленных в `.coveragerc`. В `test-reports` сохраняются HTML, Coverage XML и JUnit XML. [Настройки покрытия](.coveragerc) · [Лог тестов](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655266687) · [Артефакт test-reports](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/artifacts/16619950459)

Сбой автопроверки показан отдельной парой запусков с тестом multipart-загрузки. [Сбой](https://github.com/NordManul/Devops_pro/actions/runs/48019604506) · [Исправление](https://github.com/NordManul/Devops_pro/actions/runs/48019742804)

Gitleaks просматривает историю и маскирует возможные совпадения. Правила Git и Docker исключают локальные данные и известные шаблоны файлов с секретами. Bandit и `pip-audit` проверяют код и Python-зависимости. В запуске релиза Bandit сообщил об отсутствии замечаний высокой серьёзности, а `pip-audit` — об отсутствии известных уязвимостей в проверенных зависимостях. [Правила Git](.gitignore) · [Правила Docker](.dockerignore) · [Лог security](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655266923)

## Опубликованный стенд с трассировкой

Для версии `v1.2.0` релизный workflow собирает образ с OpenTelemetry. Перед
публикацией workflow проверяет загрузку истории с JMeter, затем поднимает
образ вместе с Jaeger и проверяет родительский спан HTTP-запроса и три
дочерних этапа анализа. После публикации эти этапы проверяются повторно
на образе, скачанном по digest. [Релизный workflow](.github/workflows/release.yml)

Из корня репозитория запустите приложение из GHCR вместе с мониторингом:

```bash
docker compose -f docker-compose.yml -f docker-compose.release.yml up -d --no-build --wait
```

[Инструкция](README.md#запуск-опубликованного-стенда-с-jaeger) ·
[Конфигурация Compose](docker-compose.release.yml)

## Публичный Docker-образ v1.1.1

Релизный workflow по тегу вызывает стандартный CI на том же коммите. После успеха `publish` сверяет проверенный SHA с исходниками образа, собирает его и проводит проверку JMeter. Только затем публикуются два тега с одним digest. Отдельное задание `verify-pull` скачивает образ по digest и проверяет версию, ревизию, запуск API, интерфейс, загрузку истории, метрики и UID `10001`. [Workflow](.github/workflows/release.yml) · [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656028144) · [Независимая проверка](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656283270)

| Тег | Digest образа |
| --- | --- |
| `ghcr.io/nordmanul/devops_pro:v1.1.1` | `sha256:749a1f4d27a93012c646a91c54985238609ed69c454bd3d6aa72f7880e004178` |
| `ghcr.io/nordmanul/devops_pro:sha-d6407ce90aa73f0697bf955f2137050fb73a4c66` | Тот же digest |

```bash
image=ghcr.io/nordmanul/devops_pro@sha256:749a1f4d27a93012c646a91c54985238609ed69c454bd3d6aa72f7880e004178
docker pull "$image"
docker run --rm -p 127.0.0.1:18080:8000 "$image"
```

Во втором терминале выполните `curl -fsS http://127.0.0.1:18080/health`. Для многосервисного запуска образа используйте стенд Compose с [закреплённым digest](load-tests/compose.benchmark.yml). [Инструкция](README.md#мониторинг-и-нагрузочные-сценарии)

## Мониторинг

После загрузки синтетической базы выполните `up{job="app"}` в Prometheus. Значение `1` означает, что опрос цели прошёл успешно. Счётчик `api_http_requests_total{job="app",route="/api/analyze",status="200"}` растёт после успешных загрузок. Grafana показывает доступность сбора, интенсивность, p95 и ошибки. В релизном CI проверено, что Grafana получает метрику через свой источник Prometheus. [Конфигурация Prometheus](monitoring/prometheus.yml) · [Панели Grafana](monitoring/grafana/dashboards/api.json) · [Лог интеграции](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655374869)

На скриншоте Grafana показан стенд **v1.1.1** во время нагрузки 12 декабря 2026 года с 17:19:09 до 17:34:24 МСК. Во всех **42 сохранённых точках** доступность равна `up=1`. В окно входит опрос Prometheus после последнего запроса JMeter. [Выгрузка данных панелей](load-tests/results/v1.1.1/grafana-panel-series.json)

![Дашборд Grafana во время нагрузочного теста v1.1.1](docs/screenshots/grafana-api-dashboard-v1.1.1.png)

## Нагрузочное тестирование

### Проверка JMeter перед публикацией v1.1.1

JMeter 5.6.3 в задании `publish` загрузил синтетическую базу из 1 000 посещений в `POST /api/analyze`. Один поток работал 10 секунд. Получено **83 запроса, 0 ошибок, p95 120,8 мс**. В проверке учитываются HTTP 200, 1 000 обработанных посещений и `truncated=false`. [Сценарий](load-tests/analyze-history.jmx) · [Код проверки](load-tests/run_release_smoke.py) · [Лог](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656028144) · [Артефакт release-jmeter](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/artifacts/16619564248)

### Полная серия на v1.1.1

12.12.2026 17:19:09 — 12.12.2026 17:34:09 МСК. На стенде Docker Compose использован образ v1.1.1 по digest. Docker было доступно 20 логических CPU и 7,62 ГиБ памяти. JMeter 5.6.3 загружал в `POST /api/analyze` синтетическую SQLite-базу с 1 000 посещений. Три раунда с профилями 1, 5 и 10 потоков. Каждый замер длился 60 секунд после 10 секунд разогрева. [Стенд](load-tests/compose.benchmark.yml) · [Скрипт](load-tests/run_benchmark.py) · [Окружение](load-tests/results/v1.1.1/environment.json)

| Потоков | Запросов за 3 прогона | Запросов/с, медиана (диапазон) | p95 JMeter, мс, медиана (диапазон) | p99 JMeter, мс, медиана | Ошибок |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 468 | 6,40 (5,59–12,51) | 182,70 (85,00–223,30) | 231,72 | 0 |
| 5 | 1 193 | 6,57 (6,41–6,81) | 1 178,40 (937,90–1 192,00) | 1 389,70 | 0 |
| 10 | 745 | 4,42 (3,02–4,66) | 3 855,00 (3 573,75–4 272,75) | 4 160,84 | 0 |

Зафиксировано **3 406 запросов**, из них 3 406 ответов HTTP 200. JMeter отметил **0 ошибок**. Число запросов и коды ответов совпали с данными Prometheus в **9 из 9 прогонов**. При переходе с 5 на 10 потоков медианная пропускная способность снизилась с 6,57 до 4,42 запроса/с, а медиана p95 выросла с 1 178,40 до 3 855,00 мс. Среди замеров с одним потоком разброс скорости оказался заметным, от 5,59 до 12,51 запроса/с. Поэтому в таблице показаны и медианы, и диапазоны. [Сводка](load-tests/results/v1.1.1/summary.json) · [JTL и выгрузки Prometheus](load-tests/results/v1.1.1/) · [Дашборд Grafana во время серии](#мониторинг)

## Приёмка v1.1.1

| Где | Что подтверждено |
| --- | --- |
| CI на PR №16 и после слияния | Прошли автоматические проверки ветки и основной линии. [PR №16](https://github.com/NordManul/Devops_pro/pull/16) · [CI на main](https://github.com/NordManul/Devops_pro/actions/runs/48980847698) |
| CI на релизном теге | Полный набор проверок исходников и Compose на ревизии релиза. [Релиз](https://github.com/NordManul/Devops_pro/actions/runs/48981522006) · [Итоговый checks](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656001716) |
| Релизный Docker-образ | 83 успешные загрузки перед публикацией и независимый запуск образа из GHCR. [Публикация](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656028144) · [Скачивание](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150656283270) |
| Локальный стенд на образе v1.1.1 | Девять полных замеров. 3 406 запросов, 0 ошибок. Сверка с Prometheus — 9/9. [Данные](load-tests/results/v1.1.1/) |

## Дополнительные проверки по ТЗ

- **§5.2. Автоматизация выпуска.** Пуш релизного Git-тега запускает проверку исходников, сборку, JMeter, публикацию и проверку скачанного образа. Опубликованный образ запускается по инструкции Compose. [Релизный запуск](https://github.com/NordManul/Devops_pro/actions/runs/48981522006)
- **§5.3. Безопасность.** Bandit и `pip-audit` сохраняют отчёты в `security-reports`. Замечания B403 и B301 относятся к импорту `pickle` и загрузке внешнего артефакта модели. Этот путь требует доверенного локального файла, который задаёт оператор. Встроенная модель хранится в JSON. [Лог security](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655266923) · [Артефакт security-reports](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/artifacts/16618919728)
- **§5.5. Оповещение и восстановление.** При остановке API Grafana перешла из Normal в Firing. После перезапуска `/health` подтвердил работу со встроенной моделью, а правило вернулось в Normal. Тесты API также покрывают отсутствующую и повреждённую модель. [Правило](monitoring/grafana/provisioning/alerting/api-availability.yml) · [Лог восстановления](https://github.com/NordManul/Devops_pro/actions/runs/48981522006/job/150655374869) · [Тесты API](tests/test_history_api.py)

## Трассировка запросов в Jaeger

Обычный запуск Docker Compose автоматически подхватывает [конфигурацию трассировки](docker-compose.override.yml)
и запускает Jaeger вместе с приложением, Prometheus и Grafana. При загрузке истории
OpenTelemetry создаёт трассу `POST /api/analyze` и отправляет её в Jaeger по OTLP/HTTP.
Локальный стенд собирается из исходников. Для полной серии замеров использован опубликованный `v1.1.1`.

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

1. Открыть PR №16, показать Jobs, лог Ruff и отчёт Coverage. Для демонстрации отказа использовать сохранённый падавший тест. [PR №16](https://github.com/NordManul/Devops_pro/pull/16) · [CI и отчёты](#ci-покрытие-и-безопасность)
2. Открыть релиз `v1.1.1`, показать сверку коммита, шаг JMeter, digest в логе публикации и независимый запуск образа. [Релиз](#публичный-docker-образ-v111)
3. Поднять стенд, открыть демо и загрузить синтетический файл. Проверить `/health`, `up{job="app"}` и увеличение счётчика загрузок после опроса Prometheus. [Команды запуска](#запуск-и-проверка-api) · [Сценарий интерфейса](README.md#сценарий-показа)
4. Показать таблицу полной серии и дашборд Grafana за тот же интервал, затем открыть пару JTL и Prometheus для одного измерения. [Пример прогона](load-tests/results/v1.1.1/round-01-users-01/) · [Все результаты](#полная-серия-на-v111)

5. Открыть Jaeger и показать, сколько заняли копирование файла, чтение SQLite и анализ. [Трассировка](#трассировка-запросов-в-jaeger)

## Условия воспроизведения

- При конфликте порта Prometheus `9090` поднимите обычный стенд с `PROMETHEUS_HOST_PORT=19090`. Для нагрузочной серии отдельный Compose-проект использует порты 18080, 19091 и 13000. [Инструкция](README.md#мониторинг-и-нагрузочные-сценарии)
- По умолчанию API анализирует до 5 000 посещений и сообщает об усечении через `summary.truncated`. [Настройки](README.md#настройки)
- Артефакты релизного workflow доступны 14 дней. Журналы заданий содержат результаты CI, JMeter и публикации. [Запуск релиза](https://github.com/NordManul/Devops_pro/actions/runs/48981522006)
