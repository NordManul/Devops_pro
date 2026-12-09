# Отчёт по DevOps-проекту Devops_pro

Devops_pro — локальный анализатор истории браузера Chrome.
Пользователь загружает файл истории или открывает демо и получает сводку по посещениям и доменам.

[Публичный репозиторий](https://github.com/NordManul/Devops_pro) · [Инструкция по запуску](README.md#быстрый-старт) · [Примеры запросов и ответов API](README.md#api)

## Перекрёстная проверка Дня 3

Проверка участника 1 от 9 декабря 2026 года выполнена для коммита
[`214765e`](https://github.com/NordManul/Devops_pro/commit/214765ee3a440f2c0b3d1f45f706d7e63a5f5df8).
Интерфейс и API проверены в свежем публичном клоне под Windows. Docker Compose и
отдельный контейнер из того же коммита проверены на runner GitHub Actions.

| Кто проверял | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| Участник 1 | Демо и загрузка эталонной базы показывают одинаковую сводку. Карточка открывается с клавиатуры | По 3 посещения и 2 домена. У визита `192.0.2.10` видны время UTC и признак IP вместо домена. Мобильный экран помещается по ширине | Пройдено |
| Участник 1 | Фильтр находит домен за пределами первых 100 строк общей таблицы | Ошибка воспроизведена на 105 обработанных доменах. После исправления `d100.test` виден и в таблице, и во временной шкале | Пройдено |
| Участник 1 | Пустая база возвращает пустую сводку. Пустой и повреждённый файлы дают HTTP 400, превышение лимита даёт 413 | Все ответы совпали. Экран показывает причину отказа и позволяет снова открыть демо. SHA-256 исходной демобазы сохранился | Пройдено |
| Участник 1 | Синтетические базы JMeter загружаются через API, лимит посещений виден в ответе | Файл на 1 000 визитов, 106 496 байт, обработан целиком. Файл на 10 000 визитов, 929 792 байта, дал 5 000 визитов по умолчанию и 10 000 при `HISTORY_MAX_ROWS=10000`. Все три запроса вернули HTTP 200 | Пройдено |
| CI · участник 1 | Свежая сборка отвечает на `/health`. Prometheus собирает метрики успешной загрузки и анализа, Grafana видит источник данных и дашборд | Compose и запуск отдельного контейнера прошли. Проверены экран, демо, загрузка, `/metrics` и UID `10001`. Ruff и 21 тест прошли. 2 проверки исследовательского сборщика исключены профилем обычного CI. [Запуск в main](https://github.com/NordManul/Devops_pro/actions/runs/48320805731) | Пройдено |
| Участник 1 | Публичный образ `v1.0.1` доступен по документированному digest | Анонимно сверены digest, конфигурация linux/amd64, версия `1.0.1` и ревизия `4024d16`. Запуск скачанного образа подтверждён [релизным CI](https://github.com/NordManul/Devops_pro/actions/runs/48313686132/job/148346320588) | Пройдено для опубликованной версии |
| Участник 2 | В свежем клоне самостоятельно подтвердить демо, карточку и ошибки загрузки, затем выполнить замеры на выбранном релизном коммите | Самостоятельная приёмка и замеры на коммите с экраном ещё ожидаются | Ожидается |

Для итоговой приёмки опубликован [образ `v1.0.2`](#публичный-docker-образ-v102) с экраном анализа. Серия нагрузочных замеров будет привязана к этому образу и его релизному коммиту.

## CI и статический анализ

В GitHub Actions выполняются проверка зависимостей, Ruff, автоматические тесты pytest и проверка запуска Docker Compose. Правила Ruff `I001` и `F401` проверяют порядок импортов и неиспользуемые импорты. Охват проверки указан в шаге `Run Ruff`.

- [Workflow CI](.github/workflows/ci.yml) · [Конфигурация Ruff](ruff.toml)
- [Красный CI с упавшим тестом](https://github.com/NordManul/Devops_pro/actions/runs/48019604506)
- [Зелёный CI после исправления](https://github.com/NordManul/Devops_pro/actions/runs/48019742804)
- [Успешный автоматический запуск CI для PR № 3](https://github.com/NordManul/Devops_pro/actions/runs/48033747006)
- [Успешный автоматический запуск CI после push в `main`](https://github.com/NordManul/Devops_pro/actions/runs/48034398354) · [Лог проверок, включая Ruff](https://github.com/NordManul/Devops_pro/actions/runs/48034398354/job/147367331506)
- [Сквозная проверка API, Prometheus и Grafana после слияния PR № 5](https://github.com/NordManul/Devops_pro/actions/runs/48311670443)

## Docker

- [Dockerfile](Dockerfile)
- [Конфигурация Docker Compose](docker-compose.yml)
- [Workflow публикации в GHCR и проверки скачанного образа](.github/workflows/release.yml)

### Публичный Docker-образ v1.0.2

9 декабря 2026 года workflow опубликовал один образ под двумя тегами:

- `ghcr.io/nordmanul/devops_pro:v1.0.2`
- `ghcr.io/nordmanul/devops_pro:sha-76e38662a4bacc2add2dbfc4ac0408c6b83cf57a`

Оба тега указывают на один digest. [Git-тег `v1.0.2`](https://github.com/NordManul/Devops_pro/tree/v1.0.2) привязан к [коммиту `76e3866`](https://github.com/NordManul/Devops_pro/commit/76e38662a4bacc2add2dbfc4ac0408c6b83cf57a). Отдельный runner скачал образ по digest и проверил экран, `/health`, демо, загрузку файла, метрики и UID `10001`. [Публикация обоих тегов](https://github.com/NordManul/Devops_pro/actions/runs/48325940422/job/148380919262) · [Проверка скачанного образа](https://github.com/NordManul/Devops_pro/actions/runs/48325940422/job/148381358649)

```bash
image=ghcr.io/nordmanul/devops_pro@sha256:b8b1dc4e2f3dbdc03faec63101de3a8e94a2e4f56a5867a8441e79ec7d385bbe
docker pull "$image"
docker run --rm -p 127.0.0.1:18080:8000 "$image"
```

Откройте [экран анализа](http://127.0.0.1:18080/) или проверьте готовность API из второго терминала:

```bash
curl -fsS --retry 10 --retry-all-errors --retry-delay 2 http://127.0.0.1:18080/health
curl -fsS http://127.0.0.1:18080/api/demo
```

Для `/health` ожидается `{"status":"ok","model_loaded":false}`, для `/api/demo` — `summary.visits_analyzed: 3`.

### Публичный Docker-образ v1.0.1

Релиз от 9 декабря 2026 года опубликован как `ghcr.io/nordmanul/devops_pro:v1.0.1`. [Git-тег `v1.0.1`](https://github.com/NordManul/Devops_pro/tree/v1.0.1) указывает на [коммит `4024d165`](https://github.com/NordManul/Devops_pro/commit/4024d165c7f8ea62accf36effc43057392942659).

GitHub Actions проверил образ перед публикацией. Отдельный runner скачал его по digest, сверил метки версии и коммита и подтвердил работу `/health` и `/api/demo` с UID `10001`. На Windows дополнительно проверено скачивание с отдельной чистой конфигурацией Docker. [Публикация образа](https://github.com/NordManul/Devops_pro/actions/runs/48313686132/job/148346041058) · [Проверка скачанного образа](https://github.com/NordManul/Devops_pro/actions/runs/48313686132/job/148346320588)

```bash
image=ghcr.io/nordmanul/devops_pro@sha256:487fc4fb4fb87004c31f2c2cd880995557e01d6ffa28b067d607169ac9b90253
docker pull "$image"
docker run --rm -p 127.0.0.1:18080:8000 "$image"
```

В другом терминале проверьте API:

```bash
curl -fsS --retry 10 --retry-all-errors --retry-delay 2 http://127.0.0.1:18080/health
curl -fsS http://127.0.0.1:18080/api/demo
```

Ожидаемые результаты — `{"status":"ok","model_loaded":false}` для `/health` и `summary.visits_analyzed: 3` для `/api/demo`.

### Локальное сохранение и загрузка образа v1.0.0

8 декабря 2026 года собран образ `devops-pro:1.0.0` из [коммита `00709d2d`](https://github.com/NordManul/Devops_pro/commit/00709d2d8a02272252def0e00943da91c5f827da). Полный SHA записан в метку образа `org.opencontainers.image.revision`.

```bash
revision=00709d2d8a02272252def0e00943da91c5f827da
image=devops-pro:1.0.0
archive=../devops-pro-release/devops-pro-1.0.0-00709d2.tar
mkdir -p ../devops-pro-release

git archive --format=tar "$revision" |
  docker build --load --label "org.opencontainers.image.revision=$revision" -t "$image" -
docker image save -o "$archive" "$image"
```

После сохранения образ удалён из локального хранилища Docker и восстановлен из архива командой `docker image load -i "$archive"`. Затем образ запущен на `127.0.0.1:18080`.

```text
Loaded image: devops-pro:1.0.0
IMAGE              ID
devops-pro:1.0.0   c6201ae77caf
Исходный коммит: 00709d2d8a02272252def0e00943da91c5f827da
GET /health: {"status":"ok","model_loaded":false}
```

Для проверки сохранённого архива из корня репозитория запустите:

```bash
docker image load -i ../devops-pro-release/devops-pro-1.0.0-00709d2.tar
docker run --rm -p 127.0.0.1:18080:8000 devops-pro:1.0.0
```

В другом терминале проверьте готовность API:

```bash
curl -fsS --retry 10 --retry-all-errors --retry-delay 2 http://127.0.0.1:18080/health
```

Архив сохранён локально рядом с репозиторием. Размер — 54 105 088 байт. SHA-256 этого архива — `7d056462e33387595a1e5310e12b2c62134ec9b1796bf1fe61bb95522ab715cf`.

## Мониторинг

- [Конфигурация Prometheus](monitoring/prometheus.yml)
- [Настройка источника данных Grafana](monitoring/grafana/provisioning/datasources/prometheus.yml)
- [Дашборд метрик API](monitoring/grafana/dashboards/api.json)

На исходном локальном стенде Prometheus и Grafana были запущены через Docker Compose. В Grafana запрос `up{job="prometheus"}` вернул `1`, что подтверждает сбор и отображение метрик Prometheus.

![Grafana получает метрики Prometheus](docs/screenshots/grafana-prometheus.png)

![Дашборд API во время нагрузки в Devops_pro](docs/screenshots/grafana-api-dashboard.png)

## JMeter

- [Проверка готовности Prometheus](load-tests/prometheus-smoke.jmx)
- [Сценарий загрузки истории](load-tests/analyze-history.jmx)
- [Генератор синтетических файлов](load-tests/generate_fixtures.py)

Проверочный запуск JMeter из командной строки выполнил 1 запрос к Prometheus без ошибок. Подготовлены тестовые файлы на 1 000 и 10 000 посещений. Результаты базового нагрузочного теста приведены ниже.

## Проверка секретов и данных

В [workflow CI](.github/workflows/ci.yml) Gitleaks проверяет историю доступных веток и тегов при push и PR. Checkout получает полную историю Git. Образ сканера зафиксирован по digest, значения совпадений маскируются, а найденный секрет приводит к падению проверки.

8 декабря 2026 года выполнен поиск по шаблонам токенов, паролей и приватных ключей в текстовых файлах проекта и истории шести опубликованных веток `Devops_pro`, включая `main`. Проверено 112 уникальных текстовых объектов из истории Git. Совпадений не найдено.

Правила исключения локальных данных и файлов с учётными данными заданы в [.gitignore](.gitignore). Состав файлов, передаваемых в Docker при сборке, ограничен через [.dockerignore](.dockerignore).

В разделе **Settings → Secrets and variables → Actions** список **Repository secrets** пуст. Текущий workflow CI не обращается к пользовательским секретам репозитория.

![Настройки GitHub Actions для Devops_pro: список Repository secrets пуст](docs/screenshots/github-actions-secrets.png)

## Нагрузочный тест API

### Прогон на Devops_pro

8 декабря 2026 года с 12:47:03 до 12:48:33 МСК выполнен прогон на локальном стенде Docker Compose из `Devops_pro`. JMeter отправлял синтетическую SQLite-базу на 1 000 посещений в `POST /api/analyze`. Параметры прогона — 5 одновременных пользователей и 90 секунд.

| Пользователей | Запросов | Запросов/с | Среднее, мс | p50, мс | p95, мс | Ошибки |
|---:|---:|---:|---:|---:|---:|---:|
| 5 | 1 703 | 18,93 | 262,84 | 256 | 287 | 0 из 1 703 (0%) |

Все 1 703 запроса получили HTTP 200. Пропускная способность рассчитана за 89,981 секунды от начала первого запроса до конца последнего. Перцентили рассчитаны по столбцу `elapsed` исходного CSV. [Исходный JTL](load-tests/results/2026-12-08/devops-pro-5-users.jtl) · [Сценарий JMeter](load-tests/analyze-history.jmx)

На [снимке Grafana за время прогона](docs/screenshots/grafana-api-dashboard.png) доступность API равна `1`, счётчик ошибок остаётся на нуле, а интенсивность растёт примерно до 14,5 запроса/с на видимом участке. Grafana показывает интенсивность в скользящем окне 2 минуты, а 18,93 запроса/с — среднее JMeter за весь прогон. Серверный p95 на снимке составляет примерно 92–99 мс и вычисляется из гистограммы Prometheus. p95 JMeter в 287 мс отражает полное время запроса со стороны клиента.
