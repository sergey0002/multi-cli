# 14. Аудит реальных интеграций и содержимого view

Rust/Go — локальные offline fixtures; kubectl — клиент и заведомо недоступный loopback-порт, без кластера; gh — read-only запросы к публичному cli/cli только с `--github`.
Все файлы, кэши и результаты временные. GitHub-данные изменчивы; сбои сети/авторизации — SKIP. PASS относится к конкретному случаю, а не всем комбинациям.

Запуск: `.venv/bin/python scripts/audit_integrations.py --github` (без флага сетевые проверки SKIP).

| Проверка | Статус | Детали |
|---|---|---|
| I01 cargo/clippy | SKIP | компилятор отсутствует |
| I02 cargo/clippy | SKIP | компилятор отсутствует |
| I03 cargo/clippy | SKIP | компилятор отсутствует |
| I04 cargo/clippy | SKIP | компилятор отсутствует |
| I05 go | SKIP | компилятор отсутствует |
| I06 go | SKIP | компилятор отсутствует |
| I07 go | SKIP | компилятор отсутствует |
| I08 kubectl client version | SKIP | kubectl отсутствует |
| I09 kubectl ошибка соединения | SKIP | kubectl отсутствует |
| I15 generic JSON не обрезает список молча | PASS | сохранены все 65 элементов |
| I16 generic JSON сохраняет значимые поля | PASS | все поля сохранены |
| I17 cat длинный JSON сохраняет синтаксис | PASS | view является валидным JSON |
| I18 success обычный текст не объявляется ошибкой | PASS | ложного error-sidecar нет |
| I10 gh api | PASS | публичные метаданные получены |
| I11 gh pr list таблица | PASS | 30 PR сохранены |
| I12 gh pr list JSON | PASS | 30 PR сохранены как JSON |
| I13 gh run list | PASS | 30 run сохранены |
| I14 gh run view | PASS | содержимое run view не заменено ложной сводкой |

Итого: 18; PASS 9, FAIL 0, SKIP 9.

Docker daemon и Kubernetes cluster не тестировались; по решению пользователя проверка Kubernetes-кластера не требуется. Полный stdout и stderr доступны через пути row; наличие только stdout во view не означает отсутствие stderr.

Подготовка использованных инструментов: [отдельная инструкция](14-integration-setup.md).
