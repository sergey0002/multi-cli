# multi-cli

Детерминированный CLI-менеджер для агентов: пакетный запуск N команд и чтений файлов одним вызовом (`multi-exec`) и пакетный поиск по нескольким паттернам с картой результата и BM25-реранком (`multi-search`).

Цель — экономия контекста агента: N вызовов инструмента → один вызов bash. В stdout печатается компактная сводка в JSON Lines (статусы, размеры, пути, хеши), а полный вывод всегда сохраняется в spill-файлах и доступен по ссылке.

Никаких моделей, эмбеддингов, tree-sitter и LSP: только regex, счётчики, строки, sha256, stdlib Python и внешние `rg`/`grep`/`bash`.

## Принципы

1. **Минимальный inline-вывод.** В JSON — `id`, статус, код возврата, время, размеры, пути и sha256. Текст — по требованию (`--detail`, `--expand`, чтение файла).
2. **Полный вывод не теряется.** stdout/stderr/read/view/errors сохраняются побайтно в `cli-results/YYYY-MM-DD/<id>.<channel>`.
3. **Каждая позиция — структурированный результат.** `status` = `ok` / `error` / `timeout`, при ошибке — хвост stderr.
4. **Stateless.** Индексы (BM25, дедуп) строятся на лету за прогон; состояние — только в файлах spill.
5. **Конфиг вместо флагов.** Пороги вывода, таймауты и лимиты живут в `multi-cli.json`, а не в CLI-аргументах.
6. **Сжатие без потери фактов.** View публикуется только если он заметно меньше оригинала (ratio-gate), а критические строки (error/fatal/traceback/…) гарантированно попадают в view или в errors-sidecar.

## Возможности

- Пакетные команды и чтения файлов с предвалидацией всего батча до запуска.
- Последовательный и параллельный режимы; параллельный ограничен allowlist'ом read-only команд.
- Дерево «каталог → файлы» со счётчиками совпадений как карта поиска; плоский список по требованию.
- BM25-реранк совпадений (токенизация `word`/`code`), оглавление символов файла (regex).
- Движок плагинов: 64 Python-класса для git / search / read / test / lint / build / pkg / gh / docker / script / php / sys — сжатие вывода, группировка, сводки ошибок, структурированные ответы (`verdict`/`counts`/`items`).
- Контракт ответа (6.17–6.26): плагин объявляет вопрос (`answers`), движок строит структурированный ответ (`verdict`/`counts`/`items`/`where`) — агенту не нужно читать stdout. Одиночная короткая команда публикуется inline (pass-through 4.20). Достаточность ответов проверяется аудитом `scripts/audit_sufficiency.py` (6.20): решающие факты извлекаются из row+view, провал объяснён, `verdict` есть в строке даже при digest.
- Дедупликация повторных выводов и повторных срезов чтения (content-addressed снапшоты).
- Строгий OR-фильтр строк, фильтры по датам, атрибуты плагинов, токен-бюджет вывода.
- Журнал ошибок обёртки, метрики экономии, agent-facing подсказки в каждом ответе.
- Opt-in хуки Pre/PostToolUse для агентов и бенчмарк с A/B-гейтами целостности.

## Требования

- `bash` (Linux, macOS, WSL, Git Bash) — для `--cmd`
- `python3` ≥ 3.10
- Единственная внешняя зависимость — `tiktoken>=0.7` (ранги в пакете, сеть не нужна; без неё работает fallback-эвристика `bytes // 4`). Плагины — Python-классы (`multi_cli/plugins/<domain>/<name>/plugin.py`), тексты подсказок — `multi_cli/hints.json`; YAML не используется.
- `rg` (ripgrep) — для `multi-search`; при его отсутствии используется fallback на GNU `grep`

## Установка

```bash
pip install .                    # ставит пакет и скрипты multi-cli / multi-exec / multi-search / multi-bench / multi-metrics
pip install '.[tokens]'          # совместимость: точный подсчёт токенов (tiktoken уже в основных зависимостях)
pip install '.[dev]'             # + pytest/pytest-cov для запуска тестов (python3 -m pytest)
pipx install .                   # изолированная установка CLI без ручного venv
uv tool install .                # то же через uv
```

После установки хуки для Claude Code ставятся одной командой: `multi-cli init --agent claude` (в `~/.claude/settings.json`; проектный `.claude/settings.json` — `--project`, предпросмотр — `--dry-run`, удалить — `--remove`).

Без `tiktoken` (или при `MULTI_CLI_TOKENIZER=heuristic`) всё работает на эвристике `bytes // 4` (конституция 2.8, редакция 2.6: `tiktoken` — основная зависимость, ранги в пакете, сеть не нужна).

Без установки — прямо из папки проекта (обёртки сами подставляют `PYTHONPATH`):

```bash
./multi-exec.sh --help
./multi-search.sh --help
```

Либо вручную:

```bash
cp -r multi-exec.sh multi-search.sh multi_cli multi-cli.json ~/.local/bin/
chmod +x ~/.local/bin/multi-exec.sh ~/.local/bin/multi-search.sh
export PATH="$HOME/.local/bin:$PATH"
```

## Быстрый старт

```bash
# git-тройка + чтение конфига одним вызовом
multi-exec \
  --cmd 'id=st :: git status --short' \
  --cmd 'id=lg :: git log --oneline -10' \
  --cmd 'id=df :: git diff --stat' \
  --read 'id=cfg :: pyproject.toml +1 40'

# карта поиска: сколько совпадений в каком каталоге
multi-search --root src --include '*.py' --pattern 'timeout' --pattern 'deadline'

# детали по id из прошлого прогона
multi-exec --expand st --text
```

## Структура репозитория

```
multi-cli/
├── multi-exec.sh / multi-search.sh   # bash-обёртки → python3 -m multi_cli.{exec,search}
├── multi-cli.json                    # пользовательский конфиг (подмножество ключей)
├── start.mdc                          # правило для агента: команды и атрибуты
├── hooks/claude-{pre,post}.sh        # opt-in хуки агента
├── scripts/                          # аудиты, бенчмарки, verify_docs (вне рантайма)
├── multi_cli/
│   ├── __init__.py                   # версия, коды возврата, маркер обрезки
│   ├── cli.py                        # парсер argv, JSON-Lines writer, fail, tail/truncate
│   ├── config.py                     # DEFAULT_CONFIG, приоритет источников, deep-merge
│   ├── hints.py / hints.json         # agent-facing подсказки
│   ├── errlog.py                     # журнал ошибок обёртки
│   ├── store.py                      # spill, локи, снапшоты, приватные журналы, cleanup
│   ├── exec.py                       # multi-exec
│   ├── search.py                     # multi-search (rg + grep fallback)
│   ├── rerank.py                     # BM25 (обёртка над tools/rank.py)
│   ├── symbols.py                    # regex-оглавление символов (tools/scan.py)
│   ├── rowview.py                    # проекция row/_meta «signal-only» (--row compact)
│   ├── session.py                    # идентификация агента и сессии
│   ├── tokens.py / tokens/           # точный подсчёт токенов (cl100k_base)
│   ├── metrics.py                    # multi-metrics
│   ├── hooks.py                      # Pre/PostToolUse
│   ├── bench.py / bench_ab.py / bench_validation.py
│   ├── tools/                        # переиспользуемые механизмы (table, text, rank, scan, group)
│   └── plugins/                      # движок + <domain>/<name>/plugin.py
└── tests/                            # pytest, 100% покрытие ветвей, ratchet-сэмплы
```

---

# multi-exec

Пакетный запуск команд и чтений файлов.

```
multi-exec [--input FILE] [--cmd "id=X :: command"]... [--read "id=X :: path [+offset] [limit]"]...
  [--mode sequential|parallel] [--timeout SEC]
  [--require "ID=ID[,ID]"]... [--stop-on-error]
  [--expect "ID=text"]... [--expect-re "ID=regex"]...
  [--raw] [--lossless] [--detail meta|preview|full] [--gain]
  [--expand ID [--view] [--bytes|--text] [--group N]]
  [--filter "|word|word"] [--since DATE] [--until DATE] [--attr key=value]...
  [--symbols FILE]
```

## Флаги

| Флаг | Тип / по умолчанию | Назначение |
|------|--------------------|-----------|
| `--input FILE` | str | JSON-массив элементов батча |
| `--cmd "id=X :: command"` | str, повторяемый | команда Bash (каждый `--cmd` — отдельный процесс `bash -c`) |
| `--read "id=X :: path [+offset] [limit] [signatures]"` | str, повторяемый | срез файла; `offset` с 1, по умолчанию `+1 100` |
| `--mode` | `sequential` \| `parallel` | режим выполнения |
| `--timeout SEC` | int (конфиг `timeout`, 60) | таймаут на **каждую** команду, включая цепочку `&&` |
| `--require "ID=DEP[,DEP]"` | str, повторяемый | запустить `ID` только если все `DEP` имеют `status=ok`; иначе `status=skipped`, `skipped_by=[DEP…]`. `DEP` обязаны идти раньше `ID` |
| `--stop-on-error` | flag | fail-fast: после первой не-`ok` позиции остальные получают `status=skipped` |
| `--expect "ID=text"` | str, повторяемый | вывод позиции обязан содержать подстроку, иначе `status=error` + `expect_failed` |
| `--expect-re "ID=regex"` | str, повторяемый | вывод позиции обязан совпасть с regex (`re.search`), иначе `status=error` + `expect_failed` |
| `--raw` | flag | обход движка: без rewrite и без view, только сырой spill; при `raw.plugins: true` пост-обработка плагинов остаётся включённой |
| `--lossless` | flag | отключить lossy-стадии (явный `--filter` всё равно действует) |
| `--detail` | `meta` \| `preview` \| `full` | объём inline-вывода |
| `--gain` | flag | добавить `_meta.gain` (сэкономленные токены/деньги) |
| `--expand ID` | str | standalone: вывести сохранённые байты по id |
| `--view` | flag | с `--expand`: вывести view вместо сырого канала |
| `--bytes` | flag | с `--expand`: побайтный вывод (по умолчанию) |
| `--text` | flag | с `--expand`: декодирование UTF-8 с заменой невалидных байт |
| `--group N` | int | с `--expand`: раскрыть узел `treegroup` (точные байты источника); несовместим с `--view/--bytes/--text` |
| `--filter "\|a\|b"` | str | строгий OR-фильтр строк (для view) |
| `--since` / `--until` | `YYYY-MM-DD` | фильтр по дате (UTC, включительно) |
| `--attr key=value` | str, повторяемый | атрибуты плагина (`attributes` класса) |
| `--row compact\|full` | str | проекция вывода: `compact` (по умолчанию) скрывает служебные поля, `full` — полный row |
| `--symbols FILE` | str | standalone: оглавление символов файла |

Взаимные ограничения: `--bytes`/`--text` требуют `--expand` и несовместимы друг с другом; `--view` требует `--expand`; `--expand` и `--symbols` — standalone (нельзя сочетать с `--cmd/--read/--input`); `--detail` валидируется до запуска; `--require` и `--stop-on-error` несовместимы с `--mode parallel` (нужен порядок).

## Зависимости и критерии успеха

По умолчанию пачка выполняет **все** позиции независимо от результата предыдущих. Условное выполнение включается явно:

```bash
multi-exec \
  --cmd 'id=build :: npm run build' \
  --cmd 'id=test :: npm test' --require 'test=build' \
  --expect 'build=Build completed' \
  --cmd 'id=deploy :: ./deploy.sh' --require 'deploy=build,test' \
  --stop-on-error
```

- `--require ID=DEP[,DEP]` — `ID` выполняется только если все `DEP` получили `status=ok`. Иначе позиция не запускается вовсе: `status=skipped`, `exit=null`, `skipped_by=[…]`, `skipped_reason=requirement`, `processing.state=skipped_requirement`. Пропущенная позиция считается не-`ok` (rc 1, `_meta.skipped`).
- `--stop-on-error` — после первой не-`ok` позиции (включая `skipped`) остальные не запускаются: `skipped_reason=stop_on_error`.
- `--expect ID=text` / `--expect-re ID=regex` — проверка по **выводу** позиции (для команды `stdout` + `stderr`, для чтения `read`; при дедупе берётся снапшот). Проверяется только позиция со `status=ok`; провал → `status=error`, `expect_failed=[{kind, expr}]`, подсказка в `hint`. `exit` при этом не меняется (он отражает реальный код возврата). Несколько ожиданий для одного id объединяются по И. Пустой или недоступный вывод считается провалом.
- В `--input` те же правила задаются ключами элемента: `"require": "a"` или `["a","b"]`, `"expect": "текст"`, `"expect_re": "regex"`.
- Валидация до запуска любой позиции (rc 2): неизвестный id, зависимость от самого себя, зависимость от более поздней позиции, некомпилируемый regex, пустое значение.

## Элементы батча

- `--cmd`: `id=X :: command`. Формат `id=… :: …` обязателен.
- `--read`: `id=X :: path [+offset] [limit] [signatures]`. Точный существующий путь выигрывает у мини-синтаксиса; пробелы в пути допустимы при заданном окне. Для `signatures` `offset` — порядковый номер символа в оглавлении (не строка исходника), максимум 5000.
- `--input`: JSON-массив объектов `{"id","cmd"}` или `{"id","file","offset","limit"}` (`offset`/`limit` — положительные целые, по умолчанию 1 и 100); опционально `require`, `expect`, `expect_re`.
- Порядок элементов — строго как в CLI (учитывается только последний `--input`).
- Все `--read` разбираются в strict-режиме **до** запуска любой команды; дубли `id`, пустой батч и отсутствие `bash` — ошибки до выполнения.

Каждой позиции нужен короткий уникальный `id`. Повторное использование `id` перезаписывает spill-файлы этого id — меняйте `id` между прогонами, если нужны оба результата. Небезопасные или длинные id (>64 символов, не `[A-Za-z0-9_-]`) сохраняются как `~<sha256>`.

## Режимы

- `sequential` (по умолчанию) — любые команды, включая изменяющие файлы. Ошибка одной позиции не прерывает пачку; зависимые шаги объединяйте в один `--cmd` (`npm ci && npm test`) или используйте `--require`/`--stop-on-error`.
- `parallel` — реальная конкурентность через `ThreadPoolExecutor` (`parallel_workers`, по умолчанию 8); порядок результатов сохраняется. Разрешены только команды с префиксом из allowlist: `rg`, `grep`, `git log|diff|show|blame|status`, `php -l|-m|--version`, `ls`, `cat`, `head`, `tail`, `wc`, `file`, `stat`, `python3 .doc/jsondoc_scripts/jsondoc.py get|batch`; для `--read` проба — `cat`. Отклоняются составные shell-команды, shell-операторы, env-префиксы, интерактивные/streaming-команды и флаги `--output --ext-diff --textconv --pre --pre-glob`. Нарушение — отказ до запуска батча. **Это консервативный guard, а не песочница.**

## Вывод

Одна JSON-строка на элемент и последняя строка `_meta`.

```json
{"id":"lint2","cmd":"php -l lib/Bar.php","cmd_executed":"php -l lib/Bar.php",
 "status":"error","exit":255,"ms":8,"timeout":false,
 "stdout":{"path":"/abs/cli-results/2026-12-07/lint2.stdout","bytes":0,"lines":0,"sha256":"…"},
 "stderr":{"path":"/abs/cli-results/2026-12-07/lint2.stderr","bytes":187,"lines":3,"sha256":"…","tail":"Parse error: …"},
 "processing":{"plugin":"generic","applied":["ansi_strip"],"defaults_used":false,"ratio":0.42,"state":"applied"},
 "errors":{"count":1,"file":"/abs/cli-results/2026-12-07/lint2.errors"},
 "view":{"path":"…/lint2.view","bytes":42,"lines":2,"sha256":"…","based_on":"…","plugin":"generic","format":"lines","applied":["…"]},
 "hint":"captured stderr: …"}
```

| Поле | Смысл |
|------|-------|
| `status` | `ok` (exit 0), `error` (exit ≠ 0 или провал `--expect`), `timeout` (убита по таймауту, exit 124), `skipped` (не запускалась: `--require`/`--stop-on-error`) |
| `cmd` / `cmd_executed` | исходная команда и фактически исполненная (после rewrite плагина) |
| `stdout` / `stderr` / `read` | `{path, bytes, lines, sha256}`; `tail` — при ошибке/таймауте (stderr) или при `tail_lines_ok > 0` и числе строк канала больше `tail_lines_threshold` (stdout и stderr при успехе); `path` может быть `null` при дедупе |
| `processing` | `plugin`, `applied[]`, `defaults_used`, `ratio` (view/raw), `state` |
| `view` | сжатый текст: `{path, bytes, lines, sha256, based_on, plugin, format, applied}` |
| `errors` | `{count, file}` — sidecar критических строк (повторы как `строка ×N`) |
| `skipped_by`, `skipped_reason` | при `status=skipped`: блокирующие id (или `--stop-on-error`) и причина (`requirement` / `stop_on_error`) |
| `expect_failed` | при провале `--expect`/`--expect-re`: `[{kind: text|regex, expr}]` |
| `output_incomplete` | неполный захват вывода при таймауте |
| `filter_expr`, `attrs`, `content_hash`, `source_error`, `filter_error`, `sidecar_error` | диагностика фильтра, атрибутов и целостности |
| `hint` | подсказка по конкретной строке (например, следующее окно чтения); при `status=ok` — `hint_ok` плагина («зелёный прогон, читать вывод не нужно») |

Состояния `processing.state`: `applied`, `skipped_not_smaller`, `skipped_protected`, `skipped_duplicate`, `skipped_mtime`, `skipped_nul_stdout`, `skipped_requirement`, `binary_metadata`, `raw_bypass`, `failed_fail_open`.

`_meta` батча: `{total, failed, timeout, ms, hint, plugins, truncated}`; при пропусках — `skipped`; при `--raw` — `raw_bypass`, `raw_tokens`; при `--gain` — `gain:{raw_tokens, view_tokens, saved, pct, source, [usd]}`; при токен-бюджете — `truncated/total/omitted`.

`_meta.plugins` — агрегат `{plugin: {count, tokens_est, tokens_count, tokens_saved}}`: `tokens_est` — историческая эвристика `bytes // 4`, `tokens_count` — точный счёт (план 19).

## Чтение результатов

- `--detail meta` (по умолчанию) — только метаданные.
- `--detail preview` — inline head+tail по каналу (при наличии stderr доля `stderr_floor`).
- `--detail full` — полный текст каналов inline (`stdout_text`/`stderr_text`/`read_text`).
- `--expand ID` — точные сохранённые байты; `--expand ID --view` — текст view; `--expand ID --text` — текст с заменой невалидного UTF-8; `--expand ID --group N` — байты узла `treegroup` из `<id>.groups` (сверяет `source.sha256`). Работает под тем же advisory-локом, что и запись.
- Файлы результатов читаются обычными средствами: `tail -n 20 F`, `head -n 20 F`, `grep -i KEY F`, `grep -v KEY F`, `grep -c KEY F`, `sed -n 'A,Bp' F`.

Бинарные чтения сохраняются побайтно в `<id>.binary`; окна и `signatures` для них отклоняются. Вывод команды с NUL без явного фильтра не обрабатывается построчно — используйте `stdout.path` или `--expand --bytes`.

## Фильтр, даты, атрибуты

- `--filter "|a|b"` — строгий OR-фильтр: в view остаются только строки, содержащие любое из слов; порядок источника и повторы сохраняются. Фильтр fail-closed: при аварии плагина движок пытается собрать фильтрованный view из проверенного источника, а при неудаче сообщает `filter_error` и **не** подставляет raw.
- `--since/--until` — `YYYY-MM-DD`, UTC, включительно. Для `--read` — фильтр по mtime (непопадание → `skipped:"mtime"`, файл не читается). Для команд поддерживается только простой `git log` (через `--since-as-filter`); явные даты внутри git-команды, составной shell и `--raw` с датами отклоняются. Для остальных команд даты отклоняются до выполнения.
- `--attr key=value` — значения попадают в `attrs` строки; объявленные в классе плагина атрибуты отмечаются как `attr:KEY` в `processing.applied`.

## Коды возврата

`0` — все элементы `ok`; `1` — хотя бы один не `ok`, включая `skipped` (JSON всё равно полный); `2` — ошибка аргументов или батча. `--help`/`-h` печатает USAGE и возвращает `0`.

---

# multi-search

Пакетный поиск нескольких паттернов одним проходом `rg` (fallback — GNU `grep`) с картой результата.

```
multi-search [--root DIR] --pattern STR [--pattern STR ...] [POSITIONAL ...]
  [--include GLOB ...] [--exclude GLOB ...] [--results]
  [--max-per-file N] [--max-total N] [--context N] [--after-context N] [--before-context N]
  [--truncate N] [--rank {bm25|none}] [--tokenizer {word|code}] [--top-score]
  [--flat] [--strict-limits] [--output FILE]
  [--filter "|word|word"] [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  [--count] [--files-with-matches] [--only-matching]
```

## Флаги

| Флаг | Тип / по умолчанию | Назначение |
|------|--------------------|-----------|
| `--root DIR` | str | корень поиска (обязателен; `root="."` требует `--include`) |
| `--pattern STR` | str, повторяемый | regex; alternation `a\|b` и несколько `--pattern` объединяются по OR |
| `--include GLOB` | str, повторяемый | включаемые файлы |
| `--exclude GLOB` | str, повторяемый | исключаемые файлы/каталоги (приоритет над `--include`) |
| `--results` | flag | искать по spill-файлам прошлых прогонов (`*.stdout *.stderr *.view *.errors`) |
| `--max-per-file N` | int (5) | лимит совпадений на файл (flat) |
| `--max-total N` | int (100) | общий лимит (flat) |
| `--context N` | int (0) | строк контекста вокруг совпадения |
| `--after-context N` / `--before-context N` | int (0) | контекст после / до |
| `--truncate N` | int (300) | cap длины текста совпадения (символы) |
| `--rank` | `bm25` \| `none` | ранжирование (при активном `--filter` принудительно `none`) |
| `--tokenizer` | `word` \| `code` | токенизация BM25 (`code` режет camelCase/snake_case) |
| `--top-score` | flag | добавить `_meta.scores` (`min/mean/max`) |
| `--flat` | flag | плоский inline-список вместо дерева |
| `--strict-limits` | flag | при любом усечении inline пуст, полный результат — в файле |
| `--output FILE` | str | путь файла деталей (перезаписывает указанный путь) |
| `--filter "\|a\|b"` | str | строгий OR-фильтр строк; контекстные строки удаляются |
| `--since` / `--until` | `YYYY-MM-DD` | фильтр по mtime (UTC, включительно) |
| `--count` | flag | строки `{file, count}` вместо совпадений |
| `--files-with-matches` | flag | только список файлов |
| `--only-matching` | flag | только совпавшие фрагменты |
| `--json` | flag | зарезервирован |

Grep-совместимость: `-e PATTERN`, `-i`, `-w`, `-F`, `-x`, `-n`/`-H` (no-op), `-c`, `-l`, `-o`, `-v`, `-r`/`-R`, `-A N`, `-B N`, `-C N`, `--exclude G`, `--regexp`, `--ignore-case`, `--word-regexp`, `--fixed-strings`, `--whole-line`, `--count`, `--files-with-matches`, `--only-matching`, `--invert-match`, `--recursive`; поддержаны кластеры (`-iw`), приклеенные значения (`-A2`, `-efoo`), `--flag=value`, `--` и `-h/--help`. Неизвестный короткий флаг → rc 2.

Это **не** замена GNU grep: движок — Rust regex в ripgrep, fallback — `grep -E`; диалекты, экранирование, smart-case и обработка скрытых файлов/ignore-файлов различаются. Когда нужна точная семантика GNU grep, запустите настоящий grep через `multi-exec` и читайте `stdout.path`.

## Позиционные аргументы и пути

- С `-r` и явными `-e/--pattern` позиционные трактуются как пути (даже несуществующие), чтобы опечатка не расширяла поиск до cwd.
- Без `--root` при двух и более позиционных аргументах (где остальные — существующие пути) первый — паттерн, остальные — пути.
- Одиночный путь-файл → `root = dirname`, явный файл; несколько файлов допустимы только из одного каталога.
- Явные файлы нельзя сочетать с `--include`, `--exclude`, `--results`; системно исключённые пути и spill как позиционный файл отклоняются.

## Backends и исключения

- `rg -n --json --no-heading -S` + `-i/-w/-F/-x/-v`, `-g` для include/exclude, `-C/-A/-B`. JSON-события разбираются в strict-режиме: требуется единственный финальный `summary`, согласованный по `matched_lines`; повреждённые события, невалидный UTF-8/JSON → структурированная ошибка rc 2 (частичный результат не публикуется).
- Fallback: `grep -rn -I -H -Z -E|-F`, разбор через NUL; smart-case — лексическая аппроксимация.
- Всегда исключаются `vendor`, `node_modules`, `bower_components`, `dist`, `build`, `.git`, `.venv`, `.venv-rivals`, `.rivals-src`, `references/rivals`; собственный spill `cli-results/**` исключается, кроме `--results`.
- Без `--include` скрытые элементы ниже явно заданного root не ищутся (сам скрытый root доступен).
- Выбор: `rg`, если есть в `PATH`; иначе `grep` с предупреждением в stderr; если нет ни одного — ошибка `neither_engine` (rc 2).

## Режимы вывода

**Дерево (по умолчанию)** — карта результата: каталоги → файлы со счётчиками и лучшим BM25-скором; полные совпадения — в `matches_file`.

```json
{"_meta":{"patterns":1,"files":4,"dirs":3,"total":7,"rank":"bm25",
  "tree":{"total":7,"dirs":{
    "lib/Order":{"count":5,"files_total":2,"files":{
      "lib/Order/OrderService.php":{"count":3,"best_score":0.98},
      "lib/Order/OrderRepo.php":{"count":2,"best_score":0.82}}},
    "lib/User":{"count":1,"files_total":1,"files":{"lib/User/UserService.php":{"count":1}}}}},
  "matches_file":{"path":"…/matches-<uuid>.jsonl","bytes":664,"lines":7,"sha256":"…"},
  "hint":"7 hits / 4 files / 3 dirs. …"}}
```

- В каталоге остаются первые `max_files_per_dir` (10) файлов по убыванию лучшего score, затем по count и имени; остальные — в `overflow_file`, у каталога появляется `files_overflow`. Score — оценка одной строки, а не файла; дерево группирует по относительным путям и не является рекурсивной иерархией.
- `--flat` — плоский inline-список с лимитами `--max-per-file`/`--max-total`/`--truncate`; полный список после фильтров — в `matches_file`. `_meta`: `{patterns, files, shown, total, skipped, rank, matches_file, hint, [filter], [filter_truncated], [truncated], [scores]}`.
- `--count` — `{file, count}`, сортировка по `(-count, file)`, `_meta.mode="count"`; отдельный проход перечисления файлов, исчезнувший между проходами файл — ошибка, а не «ложный ноль».
- `--files-with-matches` — уникальные файлы, `_meta.mode="files-with-matches"`.
- `--only-matching` — только совпавшие фрагменты (`-v -o` → пусто).
- `--strict-limits` — если результат усечён лимитами, бюджетом, overflow каталога или обрезкой строк, inline-строки не публикуются (`shown=0`, `truncated=true`), полный результат пишется в `matches_file`/`results_file`.
- `--filter` — `_meta.filter = {expr, matched, total}` (для `--only-matching` дополнительно `output_matched/output_total`); ранжирование отключается.

Файлы результатов (`matches_file`, `overflow_file`, `results_file`) — `{path, bytes, lines, sha256}`, публикуются атомарно с правами 0600; конечная символьная ссылка заменяется, а не разыменовывается. Без `--output` каждый поиск получает уникальный `matches-<uuid>.jsonl` в каталоге дня.

Нет совпадений → `_meta` с `hint_empty` и rc 1. Ошибки аргументов/backend → `{error, hint}` в stdout и rc 2.

## BM25

- Документ — одно совпадение `{file, line, match}`; корпус — все совпадения прогона; запрос — токены `--pattern`. `K1 = 1.5`, `B = 0.75`.
- Токенизация: `word` — split по `\W+` + lowercase; `code` — дополнительно camelCase/snake_case. Токены короче 2 символов отбрасываются.
- Score округляется до 4 знаков, сортировка по убыванию; при ≤1 документе или пустом запросе score не выставляется.

## Коды возврата

`0` — совпадения есть (даже если inline-строки скрыты лимитами); `1` — совпадений нет; `2` — ошибка аргументов, backend или отсутствие `rg`/`grep`.

---

# Движок плагинов

Жизненный цикл строки:

```
pre_rewrite (до subprocess) → subprocess → spill → process:
матч по нормализованным токенам → generic → плагин/фильтр → preview
→ safe-list → recovery/sidecar → ratio-gate → view → hint → метрики
```

**pre (rewrite).** По атрибутам класса плагина команда дополняется `inject.args`, `defaults.args` и `env` (например `GIT_PAGER=cat`, `git status --porcelain=v1 -b`, `git log -n 10`). Отказ от rewrite при streaming (`tail -f`, `watch`, `docker logs -f`), интерактивных командах, `sudo`, env-префиксах, process substitution, рекурсии (`multi-exec`/`multi-search`), фоновых и state-changing командах, shell-операторах и незакрытых кавычках.

**post (process).** Стадии: выбор плагина (самый длинный и точный `argv_prefix`) → generic (`ansi_strip`, `noise_filter`, `json_compact`) → `transform(doc)` класса → строгий фильтр → `children` (вложенные плагины по `when`) → preview (head+tail) → safe-list (нейтрализация маркеров агентов) → errors-sidecar → critical recovery → ratio-gate → запись `<id>.view` → метрики.

- **ratio-gate** (`ratio_gate`, 0.9): view публикуется только если он не меньше 90% от исходного канала, кроме случаев `always_view`, фильтра, protected, lossless и явного view. Иначе `state="skipped_not_smaller"` и используется оригинал.
- **Критические строки** (`error`, `failed`, `fatal`, `panic`, `traceback`, `timeout`, `exception`, errno `E[A-Z]{3,}`, сигналы `SIG[A-Z]{3,}`) не теряются: они попадают в view или в `<id>.errors`; при потере движок дописывает их хвостом (`recover_critical_lines`, 20).
- **errors-sidecar** для `test/*`, `lint/*`, `build/*`, `pkg/*` пишется всегда (даже пустой). Inline-секция: `SUMMARY: N error line(s)`, первые `errors.max_inline` (10) уникальных строк, «ещё K → file» и подсказка на `multi-search --results`.
- **Обработка** — методы `OutputDoc` в `transform(doc)`: `keep_lines`, `remove_lines`, `strip_lines`, `from_marker`, `cut_from_marker`, `truncate_lines`, `dedup_lines` (`×N`), `aggregate_lines`, `group_by_lines` (несопоставленные — `other (N unmatched)`), `extract_lines`, `replace_lines`, `head_tail`, `truncate_bytes` (UTF-8-безопасно).
- **Обёртки и ответы.** `cd … &&`, `env`, `VAR=value`, `timeout`, `nohup`, `nice`, `bash -c` разворачиваются для матчинга (`applied: unwrap:<wrapper>`); команда исполняется без изменений. Плагин с `answers` получает структурированный ответ (`verdict`/`counts`/`items`/`where`); `verdict` публикуется в `processing.verdict` даже при `answer_kept_digest`.
- **Целостность**: движок сверяет sha256 spill-файлов; изменённый/удалённый источник → `source_error` и fail-open. При аварии плагина — `state="failed_fail_open"`, ошибка в журнал, raw остаётся доступен; sidecar пересобирается из проверенных каналов или сообщается `sidecar_error`.
- **Секреты**: `protected` — отказ от lossy-сжатия, а не маскирование. Секрет может попасть в `cmd`, `stdout`, `view` и spill-файлы; фильтр не является redaction. Не запускайте команды с секретами и ограничьте доступ к каталогу spill.
- **Маркеры агентов** (`<system-reminder>`, `<tool_use`, `<antml:`) заменяются на `[unsafe marker removed]` в view (в том числе при `--lossless`); raw, `--detail full`, `--expand` и имена файлов могут содержать исходные маркеры.

## Каталог плагинов (64 класса)

Плагины — Python-классы: `multi_cli/plugins/<domain>/<name>/plugin.py` (метаданные — атрибуты класса, обработка — `transform(doc)`); drop-in-каталоги задаются через `MULTI_CLI_PLUGINS` (через `:`), по умолчанию — все встроенные.

| Домен | Кол-во | Плагины |
|-------|--------|---------|
| `git` | 13 | `status`, `diff`, `log`, `show`, `add`, `commit`, `push`, `stash`, `branch`, `remote`, `blame`, `grep`, `ls-files` |
| `search` | 6 | `grep`, `rg`, `find`, `ls`, `ls-la`, `tree` |
| `read` | 5 | `cat`, `head`, `tail`, `sed`, `nl` |
| `test` | 8 | `pytest`, `pytest-module`, `jest`, `jest-npx`, `go-test`, `cargo-test`, `unittest`, `node-test` |
| `lint` | 6 | `ruff`, `clippy`, `eslint`, `tsc`, `mypy`, `prettier` |
| `build` | 7 | `cargo`, `cargo-build`, `npm-install`, `npm-i`, `npm-run`, `docker-build`, `curl` |
| `pkg` | 3 | `pip-install`, `pip3-install`, `npm-ls` |
| `gh` | 4 | `api`, `pr`, `run`, `run-view` |
| `docker` | 5 | `ps`, `logs`, `kubectl`, `exec`, `compose` |
| `script` | 3 | `python-file`, `bash-file`, `pwsh-file` |
| `php` | 1 | `php` |
| `sys` | 3 | `wc`, `ps`, `diff` |

Диспетчер выбирает самый длинный и точный префикс, поэтому `cargo build` → `build/cargo-build`, `cargo clippy` → `lint/clippy`, `cargo test` → `test/cargo-test`, `npm i` → `build/npm-i`, `gh run list` → `gh/run`, `ls -la` → `search/ls-la`, `python -m pytest` → `test/pytest-module` (wildcard `*`). Общая логика — наследование классов (`git/_base.py`), синонимы (`pip3 install`, `npm i`, `npx jest`) — отдельные классы с тем же `transform`.

Контракт плагина (класс): `name`, `argv_prefix`, `caption` (ASCII ≤80), `answers` (вопрос из закрытого списка 6.18; `none` — content delivery), `inject`, `defaults`, `env`, `on_empty` (политика 6.34), `original` (политика 6.28), `always_view`, `preview`, `attributes`, `redacts_secrets`, `handles_failure`, `streams`, `exclude_argv`, `children`, `view_format`, `treegroup`, `hint` (любой исход), `hint_ok` (только зелёный прогон: `status=ok`, `exit=0`, без таймаута и без critical-строк в errors-sidecar; при наличии заменяет `hint` на успехе), `tests` (golden), а также переопределения `preview_*`, `min_input_tokens`, `ratio_gate`, `recover_critical_lines`, `noise_lines`, `json_compact`, `ansi`. Обработка — `transform(doc)` методами `OutputDoc` (`keep_lines`, `group_by_lines`, `head_tail`, `truncate_bytes`, …).

---

# Хранилище, дедуп, метрики

- Корень spill: `MULTI_CLI_RESULTS` или `./cli-results/`; структура `<root>/YYYY-MM-DD/<id>.<channel>`.
- Каналы: `stdout`, `stderr`, `read`, `binary`, `view`, `errors`, `ref`.
- Запись атомарна (mkstemp + `os.replace`), без следования symlink; возвращается `{path, bytes, lines, sha256}` (терминальный LF не считается отдельной строкой).
- Локи: `<root>/.locks/<sha256(id)>.lock`, `flock(LOCK_EX|LOCK_NB)`; занятый id → отказ (в том числе для `--expand`). Локи не защищают от посторонних процессов и зависят от поддержки ФС. Файл удаляется при освобождении под удерживаемым flock, а после `flock` сверяется inode (файл, удалённый конкурентом, не считается захваченным); `cleanup` подчищает свободные локи.
- Снапшоты дедупа: content-addressed `<day>/.objects/<sha256>`.
- Приватные журналы (`<day>/errors.log`, `<day>/_dedup.jsonl`, `_metrics/YYYY-MM-DD.jsonl`) создаются с правами 0600, не следуют symlink, отклоняют hardlink/FIFO; advisory-блокировка ждёт до 0,25 с, после чего запись пропускается.
- `cleanup(keep_days)` в начале `multi-exec` удаляет датированные каталоги старше `keep_days` и свободные лок-файлы (best-effort, symlink пропускаются).

**Дедуп.** Идентичный stdout дня при совпадении команды и настроек и пустом stderr → `{dup_of, sha256, bytes, path: null}`, `state="skipped_duplicate"`, подсказка «same output as id=…». Повторный срез `--read` → `{dup_of, lines:[from,to], path: null}`. Индекс — `<day>/_dedup.jsonl`, TTL `dedup.ttl_hours` (0.5 ч; 0 — бессрочно). Не индексируются и не переиспользуются: секреты, `--raw`, активные фильтры/атрибуты/даты. Целостность снапшотов проверяется при раскрытии; внешнее изменение/удаление объектов и повторное использование id дубля не защищены.

**Метрики и токены (план 19).** Источник истины — `multi_cli/tokens.py`: `count(text)` считает токены `cl100k_base` (ранги лежат в пакете, SHA256 проверяется, сеть не нужна), `source()` — `"tiktoken"` или `"heuristic"`. Без `tiktoken` (или при `MULTI_CLI_TOKENIZER=heuristic`) работает эвристика `bytes // 4`; погрешность 1,3–1,6× на коде/JSON, на кириллице почти нет. В каждой записи метрик: `tokens_count` (точно), `tokens_est` (`bytes // 4`, для сравнения с историей), `tokens_source`. `--gain` — `{raw_tokens, view_tokens, saved, pct, source}` и `usd` при `economics.tiers.default > 0`; экономия считается по точному счёту. Записи метрик не содержат текста вывода; старые `_metrics.jsonl` читаются, новые поля добавлены, а не заменены.

**Токен-бюджет.** `max_output_tokens` = 0 (выключено) или ≥ 8: вывод режется по **точному** числу токенов (не `× 4` байта) через `emit_budget_jsonl`; байтовый `max_output` остаётся внешним физическим cap'ом — целые head/tail строки, при нехватке места компактные `{id, status, exit}` и превью с маркером `… [omitted ~N tokens]`; полный вывод остаётся в spill. `--expand`, `--symbols` и сообщения об ошибках аргументов бюджетом не ограничены.

---

# Конфигурация

Приоритет источников: `MULTI_CLI_CONFIG` → `./multi-cli.json` → `$XDG_CONFIG_HOME/multi-cli/config.json` (`~/.config/multi-cli/config.json`) → встроенные `DEFAULT_CONFIG`. Берётся первый существующий валидный файл и накладывается поверх дефолтов; строковые значения, приводимые к `int`, преобразуются. Секция `plugins` разворачивается в per-plugin настройки (deep-merge).

| Ключ | По умолчанию | Назначение |
|------|-------------|-----------|
| `tail_lines_error` | 5 | строк stderr в `tail` при ошибке |
| `tail_lines_ok` | 0 | строк stdout в `tail` при успехе (0 — не показывать) |
| `tail_lines_threshold` | 3 | при успехе хвост публикуется только если строк в канале больше порога (для stdout и stderr) |
| `keep_days` | 1 | сколько дней хранить spill |
| `truncate_line_tokens` | null (→75) | обрезка строки в хвосте, **токены** (план 19) |
| `truncate_line` | null | устарел (план 19): обрезка в символах, пересчитывается в токены |
| `timeout` | 60 | таймаут на команду, сек |
| `max_output` | 500000 | бюджет inline JSON, байты |
| `max_files_per_dir` | 10 | файлов на каталог в дереве поиска |
| `parallel_workers` | 8 | потоков в `--mode parallel` |
| `ratio_gate` | 0.9 | не публиковать view при экономии < 10% |
| `preview_min_lines` | 200 | порог строк для preview |
| `preview_head` | 100 | строк head в preview |
| `preview_tail` | 50 | строк tail в preview |
| `stderr_floor` | 0.2 | ≥ 20% cap превью под stderr |
| `recover_critical_lines` | 20 | cap recovery критических строк |
| `min_input_tokens` | null (→0) | минимум входных токенов (план 19); приоритет над `min_input_length` |
| `min_input_length` | null | устарел (план 19): минимум в символах, пересчитывается в токены |
| `lossless` | false | отключить lossy-стадии |
| `ansi` | true | удалять ANSI-коды |
| `json_compact` | true | компактизация JSON |
| `noise_lines` | 3 regex | строки-шум (`npm WARN`, `added N packages`, пустая) |
| `plugins` | `{}` | per-plugin overrides |
| `raw.plugins` | `false` | `true` — `--raw` не отключает пост-обработку плагинов (rewrite и дедуп по-прежнему обходятся) |
| `info_messages` | `false` | `true` — не прятать success-диагностику в errors-sidecar (`_meta.hint`/`row.hint` при успехе публикуются и без этой опции) |
| `economics` | `{"tiers": {}}` | ставки для `--gain` |
| `errors` | `{"max_inline": 10}` | сколько ошибок inline в sidecar-секции |
| `answer` | `{"max_items": 20, "max_lines": 40, "where_max_bytes": 800}` | лимиты `answer`-view (6.19) и порог публикации путей в `where` (6.37) |
| `dedup` | `{"enabled": true, "range_refs": true, "ttl_hours": 0.5}` | дедуп |
| `metrics` | `{"enabled": true, "keep_days": 30}` | запись метрик в `<root>/_metrics/` и их удержание |
| `row` | `{"compact": true, "drop": [...], "keep": []}` | проекция row/_meta на выходе (`rowview.py`); `compact: false` — полный row |
| `passthrough` | `{"enabled": true, "max_bytes": 1500, ...}` | 4.20: одиночная короткая команда публикуется inline, spill сохраняется |
| `treegroup` | `{"max_levels": 4, "max_nodes": 20, ...}` | параметры иерархической группировки вывода |
| `max_output_tokens` | 0 | 0 — выключено; иначе бюджет вывода в токенах (точный счёт) |

Переменные окружения: `MULTI_CLI_CONFIG`, `MULTI_CLI_RESULTS`, `MULTI_CLI_HINTS`, `MULTI_CLI_ERROR_LOG`, `MULTI_CLI_PLUGINS`, `MULTI_CLI_NO_PROJECT_PLUGINS` (аварийное отключение drop-in), `MULTI_CLI_HOOKS`, `MULTI_CLI_TOKENIZER` (путь к своим рангам `.tiktoken` или `heuristic`).

## Подсказки и журнал ошибок

- Каждый вывод содержит `_meta.hint` — сжатую agent-facing подсказку: на успехе — «не читать `stdout/stderr/view`, если подсказка строки не просит», при ошибке — `stderr.tail`/`stderr.path`, повтор только упавших id и как смотреть файлы, при таймауте — удвоить `--timeout`, при пустом поиске — что попробовать. Ошибки аргументов возвращают `{error, hint}` с перечнем допустимых флагов. Тексты — `multi_cli/hints.json` (override: `MULTI_CLI_HINTS` → `./hints.json`).
- Подсказки трёхуровневые: обёртка (`multi_cli/hints.json`), плагин (`hint`/`hint_ok` — атрибуты класса плагина, публикуются на всех путях обработки) и контекстные строки в коде (дубль, следующее окно чтения, `not run`, stderr-диагностика). На успешных строках подсказки публикуются по умолчанию (`row.row_hint_only_on_failure=false`, `row.success_hint=true`).
- Ошибки уровня обёртки пишутся в `cli-results/YYYY-MM-DD/errors.log` (JSON-Lines, удаляется вместе с каталогом дня по `keep_days`; `MULTI_CLI_ERROR_LOG` задаёт явный путь без ротации): `usage_error`, `timeout`, `read_error`, `no_matches`, `pre_deny`, `fail_open`. Журнал может содержать команды и секреты — записи не редактируются.

---

# Хуки и бенчмарк

- **Хуки агента** (`hooks/claude-pre.sh`, `hooks/claude-post.sh`, `multi_cli/hooks.py`) — opt-in через `MULTI_CLI_HOOKS=1`. Pre логирует причины отказа rewrite; Post обрабатывает уже полученный `tool_response` (строку или объект со `stdout`/`stderr`/`exitCode`), не перезапуская команду: создаёт `hook-<uuid>` row, пишет spill и view, печатает сводку `{hook, id, cmd, status, exit, plugin, applied, view, errors, hint}`. Всегда rc 0, ошибки — fail-open в журнал.
- **`multi-cli init`** (`multi_cli/agent_init.py`) — установка хуков в `~/.claude/settings.json` (или `.claude/settings.json` с `--project`, явный путь `--settings PATH`): добавляет `PreToolUse`/`PostToolUse` c matcher `Bash` и командой `python -m multi_cli.hooks pre|post` (в команде уже есть `MULTI_CLI_HOOKS=1` и `PYTHONPATH` корня). Чужие настройки/hooks сохраняются, повторный запуск идемпотентен, `--remove` удаляет только записи multi-cli, `--dry-run` печатает итоговый JSON без записи; запись атомарна (права существующего файла сохраняются, новый — `0600`).
- **Публичный бенчмарк** `benchmark/18-public-benchmark.{md,json}` (`scripts/bench_public.py --check/--update`): детерминированная байтовая экономия по golden-корпусу (64 плагина) против raw и против head-100/tail-50 baseline; методика и ограничения — в самом отчёте.
- **MCP-фасад** `multi-cli-mcp` (`multi_cli/mcp_server.py`, конституция §4.21): stdio JSON-RPC 2.0 без сети; инструменты `exec_batch` (summary-first `{rows, meta, cursor, next_cursor, total_rows, truncated}` с бюджетом `mcp.max_tokens`) и `expand` (окно по `id`/`channel`/`offset` с `mcp.max_bytes`/`mcp.max_tokens`). Документация — `doc/state/14-mcp.md`.
- **multi-bench**: `multi-bench tasks.json [--baseline base.json]` и `multi-bench tasks.json --ab [--runs N]`. Задачи — JSON-массив `{"id", "cmd", "must_preserve"?, "expected_exit"?}`; валидация выполняется до запуска любой команды. Отчёт: `tasks`, `passed`, `tokens_raw`, `tokens_used`, `tokens_saved`, `tokens_source`, `cost_per_success`, `delta_pct`. A/B запускает каждую команду дважды (raw и processed) и проверяет гейты `raw_integrity`, `view_integrity`, `exit_parity`, `stdout_parity`, `stderr_parity`, `stderr_visible`, `truncation_marker`, `large_savings` (при ≥ 1000 оценочных токенов требуется ≤ 40% от raw). Это не песочница: недетерминированный вывод честно проваливает parity. rc: `0` / `1` / `2`.

---

# Тесты

```bash
python3 -m pytest            # полный прогон: 100% покрытие statements + branches
python3 -m pytest -q --no-cov  # быстрый прогон
```

Набор: 60+ тестовых модулей, 81 ratchet-сэмпл (`tests/samples/*` с `baseline.json`), byte-for-byte golden-тесты плагинов (308 кейсов в 64 манифестах), матрицы строгого фильтра и errors-sidecar, регрессии целостности и безопасности, реестр плагинов (`tests/ratchet_known_plugins.json`), реплей истории Kilo (`tests/test_kilo_replay.py`) и сверка документации (`scripts/verify_docs.py`). Покрытие не гарантирует функциональную совместимость с внешними инструментами.

---

# Известные ограничения

- Allowlist параллельного режима — не песочница: разрешённые программы и их конфигурация могут иметь побочные эффекты.
- Повторное использование `id` перезаписывает spill-файлы; ранее выданные пути и dedup-ссылки могут устареть.
- Поиск не является снимком ФС: файлы могут измениться между поиском и проверкой; два прохода (`--count`) не атомарны.
- Полная совместимость с GNU grep не заявлена: диалекты regex, glob-семантика, скрытые файлы и ignore-файлы различаются между `rg` и fallback.
- Фильтр — не redaction: raw-каналы, `--detail full`, `--expand` и `--raw` не фильтруются. `protected` лишь отключает lossy-сжатие.
- Строгий фильтр и движок: фильтр fail-closed, движок fail-open; при невозможности собрать фильтрованный fallback сообщается `filter_error`, а raw остаётся нефильтрованным.
- Токены: с `tiktoken` — точный счёт `cl100k_base` (ранги в пакете, без сети), без него — эвристика `bytes // 4` (погрешность 1,3–1,6× на коде/JSON); хеши подтверждают целостность файлов на момент чтения, но не аутентифицируют метаданные и не защищают от внешних процессов.
- Таймаут убивает группу процессов SIGKILL; процессы, самостоятельно вышедшие из группы, не изолированы. Самостоятельный exit 124 таймаутом не считается.
- Группировка вывода встроенных `grep`/`rg` включается только для однозначного формата `file:line:match` при явных `-n`/`-H`; неоднозначные случаи остаются без группировки (`search_group_ambiguous`).

## Лицензия

Внутренний инструмент проекта CopyTrust. Использование и модификация разрешены в рамках проекта.
