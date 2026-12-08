# 03. `multi-exec` — пакетный запуск команд и чтений

Модуль: `multi_cli/exec.py` (точка входа `main` — `exec.py:838`, `main_entry` —
`exec.py:1153`). USAGE — `exec.py:32`.

## 1. Флаги (`exec.py:839-858`)

| Флаг | Тип | Значение |
|------|-----|----------|
| `--input FILE` | str | JSON-массив элементов батча |
| `--cmd "id=X :: cmd"` | str, multi | команда Bash |
| `--read "id=X :: path [+off] [lim]"` | str, multi | срез файла |
| `--mode sequential\|parallel` | str | режим выполнения (по умолчанию `sequential`) |
| `--timeout SEC` | int | таймаут на одну команду (переопределяет конфиг) |
| `--raw` | flag | обход движка (без rewrite и view, только spill) |
| `--detail meta\|preview\|full` | str | уровень inline-вывода |
| `--gain` | flag | добавить `_meta.gain` (экономия) |
| `--lossless` | flag | отключить lossy-стадии движка |
| `--expand ID` | str | вывести сохранённые байты по id (standalone) |
| `--view` | flag | с `--expand`: вывести view вместо сырого канала |
| `--bytes` | flag | с `--expand`: побайтный вывод (по умолчанию) |
| `--text` | flag | с `--expand`: текстовое декодирование с заменой |
| `--filter "\|a\|b"` | str | строгий OR-фильтр строк |
| `--since DATE` / `--until DATE` | str | фильтр по дате `YYYY-MM-DD` |
| `--attr key=value` | str, multi | атрибуты плагина |
| `--group N` | str | с `--expand`: раскрыть узел treegroup (байты) |
| `--symbols FILE` | str | оглавление символов файла (standalone) |

Взаимные ограничения (проверяются в `main`):

- `--bytes`/`--text` требуют `--expand`; `--bytes` и `--text` несовместимы
  (`exec.py:879-884`).
- `--symbols` — standalone, несовместим с `--cmd/--read/--input/--expand`
  (`exec.py:886-893`).
- `--expand` — standalone, несовместим с `--cmd/--read/--input` (`exec.py:895-904`).
- `--view` требует `--expand` (`exec.py:906-907`).
- `--detail` валидируется до запуска (`exec.py:870-877`).

## 2. Элементы батча и порядок

### 2.1 `--input FILE` (`_load_items`, `exec.py:569`)

JSON-массив объектов; каждый обязан иметь `id` (непустая строка). Элемент задаёт
либо `{"id","cmd"}`, либо `{"id","file","offset","limit"}` (offset/limit по
умолчанию 1 и 100, должны быть положительными целыми). Иначе — ошибка.

### 2.2 Порядок `--cmd`/`--read`/`--input`

`_item_order` (`exec.py:632`) восстанавливает порядок элементов строго как в CLI.
Повторный `--input` учитывается только последний (как в `parse_argv`). Если порядок
не передан (внутренние вызовы), используется исторический порядок: `--input`, затем
все `--cmd`, затем все `--read` (`exec.py:610-614`).

### 2.3 Формат записей

- `--cmd`: `id=X :: command` (`_parse_entry`, `exec.py:62`).
- `--read`: `id=X :: path [+offset] [limit] [signatures]` (`_parse_read`,
  `exec.py:69`). Полный существующий путь выигрывает у legacy-синтаксиса; поддержаны
  пробелы в пути при наличии окна. Дефолт: offset 1, limit 100.

### 2.4 Предвалидация

- Все `--read` разбираются в strict-режиме до запуска любой команды
  (`exec.py:997-1006`): запрещены пустой путь, NUL, нечисловые/неположительные
  offset/limit, лишние аргументы, дубли `signatures`.
- Дубли `id` в батче — ошибка (`exec.py:1008-1014`).
- Пустой батч — ошибка (`exec.py:1015-1020`).
- При наличии `--cmd` проверяется доступность `bash` (`exec.py:1022-1025`).

## 3. Выполнение команды (`_run_cmd_locked`, `exec.py:190`)

Последовательность:

1. `store.clear_spills(id)` — удалить прежние каналы этого id за день.
2. `plugins.pre_rewrite(cmd, cfg)` — фаза pre (inject/defaults/env/deny; см.
   [05-plugin-engine.md](05-plugin-engine.md)). При `--raw` — без rewrite
   (`applied=["raw_bypass"]`, plugin `generic`).
3. `subprocess.Popen(["bash","-c",exec_cmd], start_new_session=True)`.
   Таймаут → `SIGKILL` группы, попытка добить чтение за 0.5 с; при неудаче —
   `output_incomplete=True`; exit code 124 (`exec.py:211-244`).
4. `status`: `timeout` при таймауте, `ok` при exit 0, иначе `error`
   (`_detect_status`, `exec.py:124`).
5. **Дедуп stdout** (`exec.py:249-303`): при включённом дедупе, успехе, непустом
   текстовом stdout без NUL, без stderr, без critical-строк и без
   filter/attr/date/raw — поиск свежего дубля в индексе дня. При находке строка
   получает `stdout.dup_of`, `processing.state="skipped_duplicate"`, `ref`-снапшот
   и (если есть) view-снапшот. Для test/lint/build/pkg дополнительно пишется пустой
   errors-sidecar.
6. `store.spill(id,"stdout",...)` и `store.spill(id,"stderr",...)`.
7. Формируется row: `id, cmd, cmd_executed, status, exit, ms, stdout, stderr,
   timeout, processing{plugin,applied,defaults_used,ratio,state}`; добавляются
   `output_incomplete` (при неполном захвате), `filter_expr`, `attrs` при наличии.
8. При отсутствии `--raw`: `plugins.process(row, cfg)` (движок); иначе
   `processing.state="raw_bypass"`.
9. **Индексация дедупа** (`exec.py:345-352`): успешный stdout (не protected,
   не metadata-sensitive, не raw) записывается в индекс; секреты (`_has_secret`)
   не индексируются.
10. `stderr.tail` при ошибке/таймауте (если stderr непуст) — последние
    `tail_lines_error` строк; `stdout.tail` при успехе, если `tail_lines_ok > 0`.
11. При ошибке/таймауте и наличии stderr добавляется hint на полный stderr-файл.

## 4. Чтение файла (`_run_read_locked`, `exec.py:377`)

1. `store.clear_spills(id)`.
2. Открытие файла; при `--since/--until` — сравнение mtime с эпохами дат; при
   непопадании возвращается `skipped:"mtime"`, `state:"skipped_mtime"` (файл не
   читается).
3. `FileNotFoundError` → `status:"error"`, `error:"not found"`; прочие ошибки
   чтения → `error` со строкой исключения.
4. Декодирование UTF-8; бинарный (NUL или ошибка декодирования) → сохраняется
   точный `binary`-спил, row содержит `binary`, `content_hash`; окна/signatures для
   бинаря запрещены (`exec.py:427-439`).
5. `signatures` (`exec.py:440-472`) → оглавление символов (см.
   [08-symbols-rerank.md](08-symbols-rerank.md)); окно символов `offset/limit`.
6. Обычное чтение: строки через `io.StringIO(text, newline="").readlines()`
   (универсальные переводы строк, точные байты сохраняются в spill). `offset`
   больше числа строк (при непустом файле) → ошибка `offset beyond EOF`.
7. Срез `[off-1 : off-1+lim]` → `store.spill(id,"read",...)`; row: `file, offset,
   limit, total_lines, read, eof`; `content_hash` при полном файле (`off==1` и eof).
8. **Range-refs** (`exec.py:496-533`): если включён дедуп и `range_refs`, срез уже
   читали — row получает `read.dup_of`, `read.lines`, `state="skipped_duplicate"`,
   ref-снапшот и (если есть) view-снапшот.
9. `plugins.process(row,cfg)` (кроме `--raw`), затем запись в индекс дедупа
   (`exec.py:562-565`).

## 5. Параллельный режим (`_run_parallel`, `exec.py:654`)

- `--mode parallel` выполняет элементы через `ThreadPoolExecutor` (subprocess
  I/O-bound), число потоков `min(len(items), parallel_workers)`.
- Порядок результатов = порядок items.
- **Allowlist** (`_parallel_safe`, `exec.py:46`, `PARALLEL_ALLOW` `exec.py:26`):
  пропускаются только команды, начинающиеся с `rg|grep|git (log|diff|show|blame|
  status)|php -l|php -m|php --version|ls|cat|head|tail|wc|file|stat|python3
  .doc/jsondoc_scripts/jsondoc.py (get|batch)`, при отсутствии deny-причины
  (`_pre.deny_reason`) и запрещённых флагов (`--output --ext-diff --textconv
  --pre --pre-glob`). Это консервативный guard, **не песочница**.
- Для `--read` пробой служит `cat`.
- Нарушение allowlist → `fail(... "parallel denied for ID")` до запуска батча
  (`exec.py:1027-1041`).
- `parallel_workers` валидируется как положительное целое (`exec.py:1028-1030`).

## 6. `--detail` (`exec.py:1075-1091`)

- `meta` (по умолчанию): только метаданные.
- `preview`: `_inline_preview(row,cfg)` (`exec.py:775`) — head+tail по каналу;
  при наличии view и активном фильтре — превью view с пометкой об усечении; при
  наличии stderr — разделение cap по `stderr_floor`; при `source_error` — без
  превью.
- `full`: добавляет `stdout_text/stderr_text/read_text` из файлов; при
  `source_error` — `full_error` без текста.

## 7. `--expand` (`_expand_id`, `exec.py:686`)

- Берёт advisory-лок id (как у писателей).
- Если есть `<id>.ref`: ref версии 2 — читает объект-снапшот по sha256 и проверяет
  хеш (для `--view` — view-снапшот); legacy-ref — только тело (view запрещён).
  Несоответствие/отсутствие — ошибка.
- Иначе ищет первый существующий канал: `view` (если `--view`) либо
  `stdout/read/binary/errors`.
- `--bytes` (по умолчанию) — точные байты; `--text` — декодирование с заменой.
- Нет spill → `fail("no spill for id=...")` (rc 2).

`--group N` (только с `--expand`, несовместим с `--view/--bytes/--text`):
читает `<id>.groups` (JSONL), находит узел `i`, сверяет `source.sha256` с
файлом канала, вырезает байтовый диапазон `[start,end)` и пишет точные байты.
Нет индекса/узла/битый JSON/несовпадение hash → `fail(...)` rc 2.

## 8. `--symbols FILE` (`_symbols_cmd`, `exec.py:672`)

- `symbols.scan(path)` → строки JSON + `_meta`, либо `fail` при нечитаемом файле.
- rc: `0` при пустом списке, иначе rc из `emit_jsonl`.

## 9. Фильтр, даты и атрибуты (`main`)

- `--filter "|a|b"` кладётся в `cfg["_filter"]`; строгий OR-фильтр строк
  применяется движком (для read — `_process_read`, для cmd — `_filter_lines`).
- `--since/--until` (`exec.py:952-970`): формат строго `YYYY-MM-DD`; `since` не
  позже `until`; преобразуются в UTC-эпохи (`since` — начало дня, `until` — конец
  дня). Для команд даты применимы только к простому `git log`; иначе — fail
  (`exec.py:1043-1057`). Для `--read` — фильтр по mtime.
- `--attr key=value` (`exec.py:945-951`): значения складываются в `cfg["_attrs"]`,
  попадают в row `attrs`; объявленные в манифесте атрибуты отмечаются в
  `processing.applied` как `attr:KEY` (`_engine.py:422-428`).

## 10. Токен-бюджет (`exec.py:927-938`)

- `max_output_tokens` из конфига: `0` — выключено; иначе `cap = min(max_output,
  tokens*4)` байт. Недопустимые значения → fail. При активном бюджете вывод идёт
  через `emit_budget_jsonl`.

## 11. Ошибки, подсказки, метрики

- Таймауты и ошибки чтения пишутся в `errlog` (`exec.py:1100-1106`).
- `_meta.hint` выбирается по исходу: успех/таймаут/все провалились/частично
  (`exec.py:1108-1125`).
- `_meta.plugins` — агрегат по плагинам (`_metrics.aggregate`).
- При `--raw` — `_meta.raw_bypass` и `_meta.raw_tokens`.
- При `--gain` — `_meta.gain` (`_metrics.gain`, опционально `usd` по
  `economics.tiers.default`).

## 12. Spill и очистка

- Перед батчем вызывается `store.cleanup(keep_days)` (best-effort; ошибки
  игнорируются).
- Вывод пишется в `cli-results/YYYY-MM-DD/<id>.<channel>` (или
  `MULTI_CLI_RESULTS`). Каналы: `stdout, stderr, read, binary, view, errors, ref`.

## Как проверить по коду

```bash
# простой успешный батч
bash ./multi-exec.sh --cmd 'id=a :: echo hello' | tail -1
# ошибка → stderr.tail и rc 1
bash ./multi-exec.sh --cmd 'id=b :: false'; echo "rc=$?"
# чтение файла
bash ./multi-exec.sh --read "id=r :: README.md +1 3" | tail -1
# expand
bash ./multi-exec.sh --expand a | head -1
# symbols
bash ./multi-exec.sh --symbols multi_cli/cli.py | head -3

grep -n "PARALLEL_ALLOW\|def _parallel_safe\|def _run_cmd_locked\|def _run_read_locked\|def _expand_id\|def _inline_preview" multi_cli/exec.py
```