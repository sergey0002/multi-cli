# multi-cli — CLI обёртка для пакетного запуска команд и поиска

Пакетный запуск N команд и чтений одним вызовом. Цель — экономия контекста: N вызовов агента → 1 вызов bash. Вывод — JSON Lines, полный вывод всегда в spill-файлах (`cli-results/`), inline только метаданные + `cmd` + статус.

## Принципы

1. **Минимальный inline-вывод** — в JSON только `cmd`, статус, пути, размеры. Полный вывод — по ссылке в `tmp/`.
2. **Ссылка на файл всегда** — каждый stdout/stderr/срез имеет путь в JSON. Агент читает по необходимости.
3. **Структурированный результат каждой команды** — `cmd` цитируется, статус `ok`/`error`/`timeout`, при ошибке — хвост stderr.
4. **Stateless** — индекс BM25 строится на лету за прогон.
5. **Конфиг вместо архаизмов** — настройки вывода в `multi-cli.json`, не в CLI-флагах.

## Структура

```
multi-cli/
├── multi-exec.sh        # обёртка → python3 -m multi_cli.exec
├── multi-search.sh      # обёртка → python3 -m multi_cli.search
├── multi-cli.json       # конфиг (tail_lines_error, tail_lines_ok, keep_days, ...)
├── batch-calls.mdc      # правило Cursor: триггеры/пороги
├── multi_cli/           # Python-пакет
│   ├── __init__.py      # версия, константы
│   ├── cli.py           # парсер аргументов, JSON-Lines writer
│   ├── config.py        # загрузка конфига multi-cli.json
│   ├── hints.py         # загрузка подсказок для агентов
│   ├── hints.yml        # тексты подсказок (самодокументирование)
│   ├── errlog.py        # журнал ошибок обёртки (cli-results/errors.log)
│   ├── exec.py          # multi-exec: команды + чтения + spill
│   ├── search.py        # multi-search: rg/grep + дерево + BM25 реранк
│   ├── rerank.py        # BM25 реранкер строк-совпадений
│   └── store.py         # spill-хранилище tmp/ + cleanup
├── tests/               # pytest + coverage (100%)
│   ├── test_cli.py
│   ├── test_config.py
│   ├── test_exec.py
│   ├── test_hints.py
│   ├── test_errlog.py
│   ├── test_search.py
│   ├── test_store.py
│   └── test_rerank.py
└── cli-results/         # (runtime) spill-файлы YYYY-MM-DD/<id>.<channel>
```

## Требования

- **bash** (WSL, Git Bash, Linux, macOS)
- **python3**
- **rg** (ripgrep) — для multi-search; есть fallback на `grep -rn`

## Установка

```bash
# 1. Положите скрипты в доступный каталог, например:
cp -r multi-exec.sh multi-search.sh multi_cli multi-cli.json ~/.local/bin/
chmod +x ~/.local/bin/multi-exec.sh ~/.local/bin/multi-search.sh

# 2. Добавьте в ~/.bashrc или ~/.zshrc:
export PATH="$HOME/.local/bin:$PATH"
```

Или используйте прямо из папки проекта:
```bash
./multi-exec.sh --help
./multi-search.sh --help
```

---

## Конфигурация (multi-cli.json)

Настройки вывода — в конфиг-файле, не в CLI-флагах. Приоритет поиска:
`MULTI_CLI_CONFIG` env → `./multi-cli.json` → `~/.config/multi-cli/config.json` → дефолты.

```json
{
  "tail_lines_error": 5,
  "tail_lines_ok": 0,
  "keep_days": 1,
  "truncate_line": 300,
  "timeout": 60,
  "max_output": 500000,
  "max_files_per_dir": 10
}
```

| Параметр | По умолчанию | Описание |
|----------|-------------|----------|
| `tail_lines_error` | `5` | Кол-во строк хвоста stderr при ошибке |
| `tail_lines_ok` | `0` | Кол-во строк хвоста stdout при успехе (`0` = не показывать) |
| `keep_days` | `1` | Сколько дней хранить spill-файлы |
| `truncate_line` | `300` | Обрезка строки в хвосте (маркер `...[cut]`) |
| `timeout` | `60` | Таймаут на одну команду (сек) |
| `max_files_per_dir` | `10` | Сколько файлов показывать в папке дерева; остальное — в `overflow_file` |
| `parallel_workers` | `8` | Число потоков в `--mode parallel` |
| `max_output` | `500000` | Лимит суммарного JSON-вывода (safety net) |

Spill-каталог: `MULTI_CLI_RESULTS` env или `./cli-results/`.

## Убранные архаизмы

| Архаизм v2 | Почему убран |
|-----------|--------------|
| `--truncate` (обрезка stdout/stderr) | stdout/stderr всегда в spill-файлах, inline не показывается |
| `--max-output` (глобальный лимит) | вывод метаданный, лимит в конфиге как safety net |
| `--tail-lines` (CLI-флаг) | перенесён в конфиг `tail_lines_error` |
| `--keep-days` (CLI-флаг) | перенесён в конфиг `keep_days` |

---

## multi-exec — пакетный запуск команд и чтений

### Синтаксис

```bash
multi-exec [--input FILE] [--cmd "id=X :: command"]...
  [--read "id=X :: path [+offset] [limit]"]...
  [--mode sequential|parallel] [--timeout SEC]
```

### Формат результата (каждая команда)

```json
{
  "id": "lint2",
  "cmd": "php -l lib/Bar.php",
  "status": "error",
  "exit": 255,
  "ms": 8,
  "stdout": {"path": "/abs/cli-results/2026-12-07/lint2.stdout", "bytes": 0, "lines": 0, "sha256": "..."},
  "stderr": {"path": "/abs/cli-results/2026-12-07/lint2.stderr", "bytes": 187, "lines": 3, "sha256": "...", "tail": "Parse error: ... line 42\n"},
  "timeout": false
}
```

Каждая строка JSON содержит:
- `cmd` — цитата команды
- `status` — `ok` | `error` | `timeout`
- `stdout`/`stderr`/`read` — `{path, bytes, lines, sha256}` (+ `tail` при ошибке/успехе с конфигом)
- `_meta` — статистика прогона

### Детекция успеха/ошибки

| Условие | `status` | inline |
|---------|----------|--------|
| `exit == 0` | `"ok"` | метаданные (+ `stdout.tail` если `tail_lines_ok > 0`) |
| `exit != 0` | `"error"` | метаданные + `stderr.tail` (последние `tail_lines_error` строк) |
| timeout (exit 124) | `"timeout"` | метаданные + `stderr.tail` |

### Примеры

**Git-тройка:**
```bash
multi-exec --mode sequential \
  --cmd "id=st :: git status" \
  --cmd "id=lg :: git log --oneline -10" \
  --cmd "id=df :: git diff --stat"
```

**Чтение 4 файлов задачи:**
```bash
multi-exec \
  --read "id=a :: lib/Objects/Oauth/OauthController.php +445 25" \
  --read "id=b :: templates/m_login_redirect.tpl +1 100" \
  --read "id=c :: .doc/tasks/1612/task.md +1 200"
```

**Параллельный режим (только read-only, реально конкурентный):**
```bash
multi-exec --mode parallel \
  --cmd "id=rg1 :: rg -n 'pattern1' lib/" \
  --cmd "id=rg2 :: rg -n 'pattern2' lib/"
```
Команды в `--mode parallel` выполняются конкурентно через `ThreadPoolExecutor` (subprocess I/O-bound, stdlib — без внешних пакетов). Порядок результатов сохраняется. Число потоков — `parallel_workers` в конфиге (по умолч. 8).

**Коды выхода:** `0` — все ok, `1` — хотя бы одна упала (JSON полный), `2` — ошибка аргументов.

---

## multi-search — пакетный поиск с BM25 реранком

### Синтаксис

```bash
multi-search --root DIR --pattern STR [--pattern STR ...]
  [--include GLOB ...] [--max-per-file N] [--max-total N]
  [--context N] [--truncate N] [--rank {bm25|none}]
  [--tokenizer {word|code}] [--top-score] [--flat] [--output FILE]
```

### Паттерны (regex)

Паттерны трактуются как ERE/regex в **обоих** движках (rg и grep-fallback):
- `--pattern "foo|bar"` — альтернация (OR) в одном паттерне
- `--pattern foo --pattern bar` — тоже OR (несколько паттернов)
- `--pattern "get.+"` — regex-конструкции

Движки дают идентичный результат: rg — нативно, grep-fallback — `grep -E` с группировкой `(p1)|(p2)`.

### Дерево по умолчанию

По умолчанию вывод — **дерево папки→файлы** со счётчиками совпадений на каждом уровне. Это «карта» результата: агент видит структуру за пару строк и решает, куда нырнуть. Полные совпадения пишутся в `matches_file`.

Каждый узел содержит `count` совпадений; папка — сумму по файлам. Если файлов в папке больше `max_files_per_dir` (по умолч. 10), в дереве остаются первые N (по count desc), остальные — в `overflow_file`, а у папки появляется `files_overflow`.

```bash
multi-search --root lib --pattern "order" --include "*.php" --tokenizer code --top-score
```
```json
{"_meta":{
  "total":7,"files":4,"dirs":3,"rank":"bm25",
  "tree":{"total":7,"dirs":{
    "lib/Order":{"count":5,"files_total":2,"files":{
      "lib/Order/OrderService.php":{"count":3,"best_score":0.98},
      "lib/Order/OrderRepo.php":{"count":2,"best_score":0.82}}},
    "lib/User":{"count":1,"files_total":1,"files":{
      "lib/User/UserService.php":{"count":1}}},
    "app":{"count":1,"files_total":1,"files":{
      "app/main.py":{"count":1}}}}},
  "matches_file":{"path":".../matches.jsonl","bytes":664,"lines":7,"sha256":"..."},
  "hint":"7 hits / 4 files / 3 dirs. tree.dirs[].count = hits per dir: SKIP low-count dirs, search only needed ones (re-run --root <dir>). Full hits: matches_file.path. Narrow: --include/--pattern. Inspect any output file: `tail -n 20 F` ..."}}
```

### Плоский список (`--flat`)

`--flat` возвращает плоский список совпадений inline (старое поведение), с лимитами `--max-per-file`/`--max-total`. Полный список всё равно пишется в `matches_file`.

### Детали в файл (`--output FILE`)

`--output` переопределяет путь для `matches_file` (по умолчанию — `cli-results/<day>/matches.jsonl`). Детальные совпадения в JSON-Lines, inline остаётся дерево/сводка + путь.

```bash
multi-search --root lib --pattern "order" --include "*.php" --output /tmp/matches.jsonl
```

### Подсказка агенту (`hint`)

Каждый вывод содержит обязательное поле `_meta.hint` — сжатую (English, agent-facing) подсказку по дальнейшим действиям: на успехе — команды просмотра вывода (`tail`, `grep`, `grep -v`, `grep -c`, `sed -n`), при ошибке — корректные атрибуты, при таймауте — «удвой `--timeout`», при пустом поиске — что попробовать. Ошибки возвращают `{error, hint}` в stdout, где `hint` перечисляет допустимые атрибуты. Тексты — в `multi_cli/hints.yml` (override: `MULTI_CLI_HINTS` env или `./hints.yml`).

### Журнал ошибок (`errlog`)

Ошибки уровня обёртки пишутся в `cli-results/errors.log` (JSON-Lines, переживает cleanup дней): неверные атрибуты (`usage_error`), таймауты (`timeout`), битые read-спеки (`read_error`), пустой поиск (`no_matches`). По этому логу дорабатываются хелперы и `hints.yml`. Путь override: `MULTI_CLI_ERROR_LOG` env.

```json
{"ts":"2026-12-06T17:43:55Z","tool":"exec","kind":"timeout","message":"id slow timed out","id":"slow","cmd":"sleep 60","timeout":1}
```

### BM25 реранкер

- **Документ** = одна строка-совпадение (`{file, line, match}`)
- **Корпус** = все совпадения за прогон (stateless, на лету)
- **Запрос** = паттерны из `--pattern` после токенизации
- Совпадения сортируются по убыванию BM25-скора

Токенизация:
- `word` (по умолчанию) — split по `\W+`, lowercase
- `code` — camelCase/snake_case split: `OrderService` → `order`, `service`

### Пример

```bash
multi-search --root lib --pattern "OrderService" --pattern "create" --include "*.php" --top-score
```

```json
{"file":"lib/Order/OrderService.php","line":42,"match":"class OrderService implements OrderServiceInterface","score":3.81}
{"_meta":{"patterns":2,"files":2,"shown":5,"skipped":0,"truncated":false,"rank":"bm25","scores":{"min":1.2,"mean":2.5,"max":3.81}}}
```

**Коды выхода:** `0` — есть совпадения, `1` — нет, `2` — ошибка аргументов.

---

## Тесты

```bash
python3 -m pytest tests/
```

235 тестов, 100% coverage (statements + branches). Настройки в `pyproject.toml`:
- `pytest-cov` с `--cov-fail-under=100`
- branch coverage включён

---

## Правило использования (batch-calls.mdc)

| Ситуация | Действие |
|----------|----------|
| 3+ поиска по `.doc/` | `multi-search` |
| Открытие задачи (4 файла) | `multi-exec --read` ×4 |
| Чтения с офсетом (2+ файла) | `multi-exec --read` |
| Git-тройка (status/log/diff) | `multi-exec --cmd` |
| Линт-серия `php -l` | `multi-exec` с множественными `--cmd` |
| 1-2 независимых вызова | обычные инструменты |
| 3+ независимых вызова | **обёртка обязательна** |

### Не пакуйте

- Правки (`edit`, `write`, `apply_patch`) — только по одному
- Зависимые цепочки (`grep → read`, `read → edit`)
- Долгие команды (стенд, тесты, вотчеры)
- Необратимые записи (`push`, миграции `down()`)

---

## Перенос на другой проект

1. Скопируйте `multi-exec.sh`, `multi-search.sh`, каталог `multi_cli/` и `multi-cli.json`
2. Добавьте правило `batch-calls.mdc` в `.cursor/rules/`
3. При необходимости обновите `PARALLEL_ALLOW` regex в `multi_cli/exec.py`
4. Убедитесь что `python3` и `rg`/`grep` доступны
5. Spill-файлы создаются в `./cli-results/` (или `MULTI_CLI_RESULTS` env)

## Лицензия

Внутренний инструмент проекта CopyTrust. Использование и модификация разрешены в рамках проекта.
