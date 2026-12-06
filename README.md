# multi-exec / multi-search — CLI обертка для массового запуска команд

Пакетный запуск N команд и чтений файлов одним вызовом. Возвращает JSON Lines — одна строка на операцию + итоговый `_meta`.

## Файлы

| Файл | Назначение |
|------|------------|
| `multi-exec.sh` | Пакетное выполнение команд (`--cmd`) и чтение файлов (`--read` с офсетом/лимитом) |
| `multi-search.sh` | Пакетный поиск N паттернов одним проходом `rg` (ripgrep) |
| `batch-calls.mdc` | Правило Cursor: когда и как использовать эти скрипты |

## Требования

- **bash** (WSL, Git Bash, Linux, macOS)
- **python3** (встроен в multi-exec.sh для парсинга/вывода JSON)
- **rg** (ripgrep) — для multi-search.sh; есть fallback на `grep -rn`

## Установка

```bash
# 1. Положите скрипты в доступный в PATH каталог, например:
cp multi-exec.sh multi-search.sh ~/.local/bin/
chmod +x ~/.local/bin/multi-exec.sh ~/.local/bin/multi-search.sh

# 2. Добавьте в ~/.bashrc или ~/.zshrc:
export PATH="$HOME/.local/bin:$PATH"

# 3. Перезапустите терминал или source ~/.bashrc
```

**Или используйте прямо из папки проекта:**
```bash
./multi-exec.sh --help
./multi-search.sh --help
```

---

## multi-exec.sh — пакетный запуск команд и чтений

### Синтаксис

```bash
multi-exec.sh [--input FILE] [--cmd "id=X :: command"]... [--read "id=X :: path [+offset] [limit]"]...
  [--mode sequential|parallel] [--timeout SEC] [--max-output BYTES] [--truncate BYTES]
```

### Параметры

| Параметр | Описание |
|----------|----------|
| `--cmd "id=X :: command"` | Выполнить bash-команду. `id` — ключ в JSON-выводе |
| `--read "id=X :: path [+offset] [limit]"` | Прочитать файл. `+offset` — номер строки (начиная с 1), `limit` — сколько строк |
| `--input FILE` | JSON-файл с массивом объектов `{id, cmd}` или `{id, file, offset, limit}` |
| `--mode sequential\|parallel` | Порядок: `sequential` (по умолчанию) или `parallel` |
| `--timeout SEC` | Таймаут на одну команду (по умолчанию 60с) |
| `--max-output BYTES` | Лимит суммарного JSON-вывода (по умолчанию 20000) |
| `--truncate BYTES` | Обрезать stdout/stderr каждой команды (по умолчанию 2000) |

### Примеры

**Чтение 4 файлов задачи одним вызовом:**
```bash
multi-exec.sh \
  --read "id=a :: lib/Objects/Oauth/OauthController.php +445 25" \
  --read "id=b :: templates/m_login_redirect.tpl +1 100" \
  --read "id=c :: scripts/module/item/components/step5.js +1 200" \
  --read "id=d :: .doc/tasks/1612/task.md +1 200" \
  --truncate 2000
```

**Линт-серия `php -l` по нескольким файлам:**
```bash
multi-exec.sh --mode sequential \
  --cmd "id=lint1 :: php -l lib/Foo.php" \
  --cmd "id=lint2 :: php -l lib/Bar.php" \
  --cmd "id=lint3 :: php -l lib/Baz.php"
```

**Git-тройка (status + log + diff --stat):**
```bash
multi-exec.sh --mode sequential \
  --cmd "id=st :: git status" \
  --cmd "id=lg :: git log --oneline -10" \
  --cmd "id=df :: git diff --stat"
```

**Через JSON-файл (`--input`):**
```json
[
  {"id": "read1", "file": "lib/Foo.php", "offset": 10, "limit": 50},
  {"id": "cmd1", "cmd": "php -l lib/Foo.php"}
]
```
```bash
multi-exec.sh --input batch.json
```

### Параллельный режим (только read-only)

Разрешено для команд, матчащих regex:
```
^(rg|grep|git (log|diff|show|blame|status)|php -l|php -m|php --version|ls|cat|head|tail|wc|file|stat|python3 .doc/jsondoc_scripts/jsondoc\.py (get|batch))
```

```bash
multi-exec.sh --mode parallel \
  --cmd "id=rg1 :: rg -n 'pattern1' lib/" \
  --cmd "id=rg2 :: rg -n 'pattern2' lib/"
```

### Выход (JSON Lines)

Каждая операция — одна JSON-строка, затем финальная `_meta`:

```json
{"id":"a","exit":0,"ms":12,"file":"lib/Foo.php","offset":445,"limit":25,"total_lines":500,"lines":[{"n":445,"t":"    public function foo()"},...],"eof":false}
{"id":"b","exit":0,"ms":3,"file":"templates/x.tpl","offset":1,"limit":100,"total_lines":80,"lines":[...],"eof":true,"content_hash":"sha256:abc123..."}
{"_meta":{"total":2,"failed":0,"timeout":0,"ms":15,"truncated":false}}
```

**Коды выхода:**
- `0` — все ок
- `1` — хотя бы одна команда вернула ненулевой exit code (JSON полный)
- `2` — ошибка аргументов/батча

---

## multi-search.sh — пакетный поиск паттернов

### Синтаксис

```bash
multi-search.sh --root DIR --pattern STR [--pattern STR ...]
  [--include GLOB ...] [--max-per-file N] [--max-total N] [--context N] [--truncate N]
```

### Параметры

| Параметр | Описание |
|----------|----------|
| `--root DIR` | Корень поиска (обязателен) |
| `--pattern STR` | Паттерн поиска (можно несколько) |
| `--include GLOB` | Фильтр файлов (например `*.php`, `task.md`) |
| `--max-per-file N` | Макс. совпадений на файл (по умолчанию 5) |
| `--max-total N` | Макс. совпадений всего (по умолчанию 100) |
| `--context N` | Строк контекста вокруг совпадения (rg `-C`) |
| `--truncate N` | Обрезать текст совпадения (по умолчанию 300) |

### Примеры

**Поиск по задачам (task.md, doc.md, plan.md):**
```bash
multi-search.sh --root .doc/tasks \
  --pattern "2233" --pattern "Yandex" \
  --include "task.md" --include "doc.md" --include "plan.md"
```

**Поиск в PHP-файлах с контекстом:**
```bash
multi-search.sh --root lib --pattern "OrderService" --include "*.php" --context 3
```

**Прямой grep fallback (если нет rg):**
```bash
# Скрипт сам упадёт на grep если rg не найден
multi-search.sh --root . --pattern "TODO" --include "*.md"
```

### Выход (JSON Lines)

```json
{"file":"lib/Objects/Order/OrderService.php","line":42,"match":"class OrderService implements OrderServiceInterface"}
{"file":"lib/Objects/Order/OrderService.php","line":88,"match":"    public function createOrder($data)"}
{"_meta":{"patterns":1,"files":1,"shown":2,"skipped":0,"truncated":false}}
```

**Коды выхода:**
- `0` — есть совпадения
- `1` — совпадений нет
- `2` — ошибка аргументов или rg/grep недоступен

---

## Правило использования (batch-calls.mdc)

См. файл `batch-calls.mdc` — он определяет **триггеры** и **пороги**:

| Ситуация | Действие |
|----------|----------|
| 3+ поиска по `.doc/` | `multi-search.sh` (после jdocmunch) |
| Открытие задачи (4 файла) | `multi-exec.sh --read` ×4 |
| Чтения с офсетом (2+ файла) | `multi-exec.sh --read` |
| Git-тройка (status/log/diff) | `multi-exec.sh --cmd` |
| Линт-серия `php -l` | `multi-exec.sh` с `for` или множественными `--cmd` |
| 1-2 независимых вызова | обычные инструменты (обертка не окупается) |
| 3+ независимых вызова | **обертка обязательна** |

### Не пакуйте

- Правки (`edit`, `write`, `apply_patch`) — только по одному
- Зависимые цепочки (`grep → read`, `read → edit`)
- Долгие команды (стенд, тесты, вотчеры)
- Необратимые записи (`push`, миграции `down()`)

---

## Перенос на другой проект

1. Скопируйте `multi-exec.sh` и `multi-search.sh` в `.tools/scripts/` или любой каталог в PATH
2. Добавьте правило `batch-calls.mdc` в `.cursor/rules/` (или в вашу систему правил)
3. При необходимости обновите `PARALLEL_ALLOW` regex в `multi-exec.sh` под ваши read-only команды
4. Убедитесь что `python3` и `rg`/`grep` доступны в среде запуска

---

## Лицензия

Внутренний инструмент проекта CopyTrust. Использование и модификация разрешены в рамках проекта.