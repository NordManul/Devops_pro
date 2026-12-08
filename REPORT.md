# Отчёт по DevOps-проекту Devops_pro

Devops_pro — локальный анализатор истории браузера Chrome.
Пользователь загружает файл истории или открывает демо и получает сводку по посещениям и доменам.

## CI и статический анализ

В GitHub Actions выполняются проверка зависимостей, Ruff и автоматические тесты pytest.

- [Красный CI с упавшим тестом](https://github.com/NordManul/Devops_pro/actions/runs/48019604506)
- [Зелёный CI после исправления](https://github.com/NordManul/Devops_pro/actions/runs/48019742804)
- [Успешный запуск CI на main](https://github.com/NordManul/Devops_pro/actions/runs/48022175611)

## Docker

- [Dockerfile](Dockerfile)
- [Конфигурация Docker Compose](docker-compose.yml)

Образ приложения собран локально. Проверочный запуск анализа URL внутри контейнера завершился сообщением `URL analysis OK`.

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

При переносе исключены локальные файлы браузерной истории, ключи, настройки IDE и виртуальное окружение. Правила исключения описаны в [.gitignore](.gitignore) и [.dockerignore](.dockerignore). Для итоговой сдачи добавить результат проверки истории Devops_pro и скриншот Repository secrets этого репозитория.

## Нагрузочный тест API

Ниже приведён базовый прогон на локальной копии ML-Project-Logs до переноса конфигурации в Devops_pro. Перед сдачей проверить сценарий в свежем клоне Devops_pro и сопоставить результаты с метриками API в Grafana.

Тест выполнен 8 декабря 2026 года на локальном стенде Docker Compose. JMeter отправлял синтетический SQLite-файл на 1 000 посещений в `POST /api/analyze`. Проведены три прогона с заданной длительностью 60 секунд и 1, 5 и 10 одновременными пользователями.

| Пользователей | Запросов | Запросов/с | Среднее, мс | p50, мс | p95, мс | Ошибки |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 251 | 4,19 | 238 | 234 | 286 | 0% |
| 5 | 740 | 12,31 | 403 | 393 | 533 | 0% |
| 10 | 279 | 4,58 | 2 162 | 2 158 | 3 426 | 0% |

На этом стенде наибольшая пропускная способность получена при 5 пользователях. При увеличении нагрузки до 10 пользователей она снизилась с 12,31 до 4,58 запроса/с, а p95 вырос с 533 мс до 3,43 с. JMeter не зафиксировал ошибок ни в одном прогоне.

[Исходные результаты и сводки JMeter](load-tests/results/2026-12-08/)
