# 03. `multi-exec` — пакетный запуск команд и чтений

Модуль: `multi_cli/exec.py` (точка входа `main` — `exec.py:1156`, `main_entry` —
`exec.py:1640`). USAGE — `exec.py:45`.

## 1. Флаги (`exec.py:1157-1182`)

| Флаг | Тип | Значение |
|------|-----|----------|
| `--input FILE` | str | JSON-массив элементов батча |
| `--cmd "id=X :: cmd"` | str, multi | команда Bash |
| `--read "id=X :: path [+off] [lim]"` | str, multi | срез файла |
| `--mode sequential\|parallel` | str | режим выполнения (по умолчанию `sequential`) |
| `--timeout SEC` | int | таймаут на одну команду (переопределяет конфиг) |
| `--require "ID=DEP[,DEP]"` | str, multi | запустить `ID` только если все `DEP` имеют `status=ok` |
| `--stop-on-error` | flag | fail-fast: после первой не-`ok` позиции остальные не запускаются |
| `--expect "ID=text"` | str, multi | вывод позиции обязан содержать подстроку |
| `--expect-re "ID=regex"` | str, multi | вывод позиции обязан совпасть с regex (`re.search`) |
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
| `--row compact\|full` | str | проекция вывода: `compact` (по умолчанию) или полный row (`§6.1`) |

Взаимные ограничения (проверяются в `main`):

- `--bytes`/`--text` требуют `--expand`; `--bytes` и `--text` несовместимы
  (`exec.py:1211-1216`).
- `--symbols` — standalone, несовместим с `--cmd/--read/--input/--expand`
  (`exec.py:1240-1246`).
- `--expand` — standalone, несовместим с `--cmd/--read/--input` (`exec.py:1255-1261`).
- `--view` требует `--expand` (`exec.py:1275-1276`).
- `--detail` валидируется до запуска (`exec.py:1194-1201`).
- `--require`/`--stop-on-error` несовместимы с `--mode parallel` — нужен порядок
  выполнения (`exec.py:1445-1451`).
- Гейты (`--require`/`--expect`/`--expect-re`) валидируются до запуска любой
  позиции (`exec.py:1440-1444`): неизвестный id, зависимость от самого себя,
  зависимость от более поздней позиции, пустое значение, некомпилируемый regex.

## 2. Элементы батча и порядок

### 2.1 `--input FILE` (`_load_items`, `exec.py:808`)

JSON-массив объектов; каждый обязан иметь `id` (непустая строка). Элемент задаёт
либо `{"id","cmd"}`, либо `{"id","file","offset","limit"}` (offset/limit по
умолчанию 1 и 100, должны быть положительными целыми). Иначе — ошибка.
Дополнительно элемент может нести гейты: `require` (строка или список id),
`expect` (подстрока), `expect_re` (regex) — они складываются в общий словарь
`gates` (`_add_require` `exec.py:148`, `_add_expect` `exec.py:156`); неверные
типы и некомпилируемый regex — ошибка до запуска.

### 2.2 Порядок `--cmd`/`--read`/`--input`

`_item_order` (`exec.py:893`) восстанавливает порядок элементов строго как в CLI.
Повторный `--input` учитывается только последний (как в `parse_argv`). Если порядок
не передан (внутренние вызовы), используется исторический порядок: `--input`, затем
все `--cmd`, затем все `--read` (`exec.py:893-913`).

### 2.3 Формат записей

- `--cmd`: `id=X :: command` (`_parse_entry`, `exec.py:86`).
- `--read`: `id=X :: path [+offset] [limit] [signatures]` (`_parse_read`,
  `exec.py:93`). Полный существующий путь выигрывает у legacy-синтаксиса; поддержаны
  пробелы в пути при наличии окна. Дефолт: offset 1, limit 100.

### 2.4 Предвалидация

- Все `--read` разбираются в strict-режиме до запуска любой команды
  (`exec.py:1415-1424`): запрещены пустой путь, NUL, нечисловые/неположительные
  offset/limit, лишние аргументы, дубли `signatures`.
- Дубли `id` в батче — ошибка (`exec.py:1426-1432`).
- Пустой батч — ошибка (`exec.py:1433-1438`).
- При наличии `--cmd` проверяется доступность `bash` (`exec.py:1455-1458`).

### 2.5 Зависимости и критерии успеха (гейты)

По умолчанию пачка выполняет **все** позиции независимо от результата
предыдущих. Условное выполнение включается явно и доступно только в
`--mode sequential`:

- `--require "ID=DEP[,DEP]"` — позиция `ID` запускается только если все `DEP`
  получили `status=ok`. Иначе она не запускается вовсе: `_skipped_row`
  (`exec.py:319`) даёт `status="skipped"`, `exit=null`, `ms=0`,
  `timeout=false`, `skipped_by=[DEP…]`, `skipped_reason="requirement"`,
  `processing.state="skipped_requirement"` и `hint` «not run: …».
- `--stop-on-error` — после первой не-`ok` позиции (включая `skipped`) остальные
  получают `skipped_by=["--stop-on-error"]`, `skipped_reason="stop_on_error"`.
- `--expect "ID=text"` / `--expect-re "ID=regex"` — `_apply_expect`
  (`exec.py:298`) проверяет **вывод** позиции через `_row_text` (`exec.py:275`):
  для команды `stdout` + `stderr`, для чтения `read`, а при дедупе (`path: null`,
  `dup_of`) — снапшот из `store.object_path(sha256)`. Проверка выполняется только
  для `status=ok`; провал переводит строку в `status="error"`, добавляет
  `expect_failed=[{kind, expr}]` и подсказку в `hint`; `exit` не меняется.
  Несколько ожиданий одного id объединяются по И; пустой или недоступный вывод
  считается провалом.

Разбор и валидация: `_parse_gate_entry` (`exec.py:162`), `_parse_gates`
(`exec.py:173`, флаги CLI), `_validate_gates` (`exec.py:255`, ссылки и порядок).
Исполнение — цикл `main` (`exec.py:1511-1525`): статусы уже выполненных позиций
собираются в `status_by_id`, `skipped` считается не-`ok` и сам блокирует
зависимые позиции. В parallel-режиме `--expect`/`--expect-re` применяются к
результатам после пула (`exec.py:1504-1507`), а `--require`/`--stop-on-error`
отклоняются до запуска. `_meta.skipped` публикуется при наличии пропусков
(`exec.py:1591-1593`); `skipped` входит в `_meta.failed` (rc 1).

## 3. Выполнение команды (`_run_cmd_locked`, `exec.py:417`)

Последовательность:

1. `store.clear_spills(id)` — удалить прежние каналы этого id за день.
2. `plugins.pre_rewrite(cmd, cfg)` — фаза pre (inject/defaults/env/deny; см.
   [05-plugin-engine.md](05-plugin-engine.md)). При `--raw` — без rewrite
   (`applied=["raw_bypass"]`, plugin `generic`).
3. `subprocess.Popen(["bash","-c",exec_cmd], start_new_session=True)`.
   Таймаут → `SIGKILL` группы, попытка добить чтение за 0.5 с; при неудаче —
   `output_incomplete=True`; exit code 124 (`exec.py:429-459`).
4. `status`: `timeout` при таймауте, `ok` при exit 0, иначе `error`
   (`_detect_status`, `exec.py:335`). Поверх этого `main` может понизить `ok` до
   `error` при провале `--expect`/`--expect-re` и добавить `skipped` для
   незапущенных позиций (см. §2.5).
5. **Дедуп stdout** (`exec.py:496-530`): при включённом дедупе, успехе, непустом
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
9. **Индексация дедупа** (`exec.py:578-584`): успешный stdout (не protected,
   не metadata-sensitive, не raw) записывается в индекс; секреты (`_has_secret`)
   не индексируются.
10. `stderr.tail` при ошибке/таймауте (если stderr непуст) — последние
    `tail_lines_error` строк; `stdout.tail` при успехе, если `tail_lines_ok > 0`.
11. При ошибке/таймауте и наличии stderr добавляется hint на полный stderr-файл.

## 4. Чтение файла (`_run_read_locked`, `exec.py:615`)

1. `store.clear_spills(id)`.
2. Открытие файла; при `--since/--until` — сравнение mtime с эпохами дат; при
   непопадании возвращается `skipped:"mtime"`, `state:"skipped_mtime"` (файл не
   читается).
3. `FileNotFoundError` → `status:"error"`, `error:"not found"`; прочие ошибки
   чтения → `error` со строкой исключения.
4. Декодирование UTF-8; бинарный (NUL или ошибка декодирования) → сохраняется
   точный `binary`-спил, row содержит `binary`, `content_hash`; окна/signatures для
   бинаря запрещены (`exec.py:661-677`).
5. `signatures` (`exec.py:678-733`) → оглавление символов (см.
   [08-symbols-rerank.md](08-symbols-rerank.md)); окно символов `offset/limit`.
6. Обычное чтение: строки через `io.StringIO(text, newline="").readlines()`
   (универсальные переводы строк, точные байты сохраняются в spill). `offset`
   больше числа строк (при непустом файле) → ошибка `offset beyond EOF`.
7. Срез `[off-1 : off-1+lim]` → `store.spill(id,"read",...)`; row: `file, offset,
   limit, total_lines, read, eof`; `content_hash` при полном файле (`off==1` и eof).
8. **Range-refs** (`exec.py:734-761`): если включён дедуп и `range_refs`, срез уже
   читали — row получает `read.dup_of`, `read.lines`, `state="skipped_duplicate"`,
   ref-снапшот и (если есть) view-снапшот.
9. `plugins.process(row,cfg)` (кроме `--raw`), затем запись в индекс дедупа
   (`exec.py:801-804`).

## 5. Параллельный режим (`_run_parallel`, `exec.py:915`)

- `--mode parallel` выполняет элементы через `ThreadPoolExecutor` (subprocess
  I/O-bound), число потоков `min(len(items), parallel_workers)`.
- Порядок результатов = порядок items.
- **Allowlist** (`_parallel_safe`, `exec.py:70`, `PARALLEL_ALLOW` `exec.py:29`):
  пропускаются только команды, начинающиеся с `rg|grep|git (log|diff|show|blame|
  status)|php -l|php -m|php --version|ls|cat|head|tail|wc|file|stat|python3
  .doc/jsondoc_scripts/jsondoc.py (get|batch)`, при отсутствии deny-причины
  (`_pre.deny_reason`) и запрещённых флагов (`--output --ext-diff --textconv
  --pre --pre-glob`). Это консервативный guard, **не песочница**.
- Для `--read` пробой служит `cat`.
- Нарушение allowlist → `fail(... "parallel denied for ID")` до запуска батча
  (`exec.py:1464-1490`).
- `parallel_workers` валидируется как положительное целое (`exec.py:1460-1463`).

## 6. `--detail` (`exec.py:1527-1540`)

- `meta` (по умолчанию): только метаданные.
- `preview`: `_inline_preview(row,cfg)` (`exec.py:1093`) — head+tail по каналу;
  при наличии view и активном фильтре — превью view с пометкой об усечении; при
  наличии stderr — разделение cap по `stderr_floor`; при `source_error` — без
  превью.
- `full`: добавляет `stdout_text/stderr_text/read_text` из файлов; при
  `source_error` — `full_error` без текста.

## 6.1 Проекция вывода `--row` и стадия emit (`rowview.py`)

Порядок стадий (инвариант): выполнение → `--detail preview|full` → метрики
(`aggregate`, `gain`, `raw_tokens`, `append_emit_metrics`) → проекция → emit.
Проекция никогда не применяется раньше `--detail` и расчёта метрик.

- `--row compact|full` (`values["--row"]` → `cfg["_row"]`); env `MULTI_CLI_ROW`;
  приоритет — флаг, env, `row.compact`. Некорректное значение → rc 2.
- `cfg["_detail"] = detail` — нужен правилу `inline_only_when_detail_meta`.
- `rowview.validate(cfg)` — проверка `row` до запуска позиций (rc 2 при ошибке).
- `published = [rowview.project_row(r, cfg) for r in results]` (только в compact);
  `meta = rowview.project_meta(meta, cfg)`; `meta["schema"] = rowview.schema_version(cfg)`.
- `meta_bytes = len(json.dumps(meta))` → `_metrics.append_emit_metrics(results, published, meta_bytes)`.
- `emit_jsonl`/`emit_budget_jsonl` вызываются с `keep_defaults=not compact`.
- Внутренний row, spill, `<id>.ref`, дедуп, `--expand`, treegroup-индекс,
  `bench`/`bench_ab` и integrity-сверки работают с полными данными.
- Состав скрываемых полей и структурные правила — `doc/state/02-cli-config.md`
  §2.2.1 и `doc/state/11-data-formats.md` §1.0.

## 7. `--expand` (`_expand_id`, `exec.py:947`)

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

## 8. `--symbols FILE` (`_symbols_cmd`, `exec.py:933`)

- `symbols.scan(path)` → строки JSON + `_meta`, либо `fail` при нечитаемом файле.
- rc: `0` при пустом списке, иначе rc из `emit_jsonl`.

## 9. Фильтр, даты и атрибуты (`main`)

- `--filter "|a|b"` кладётся в `cfg["_filter"]`; строгий OR-фильтр строк
  применяется движком (для read — `_process_read`, для cmd — `_filter_lines`).
- `--since/--until` (`exec.py:1359-1377`): формат строго `YYYY-MM-DD`; `since` не
  позже `until`; преобразуются в UTC-эпохи (`since` — начало дня, `until` — конец
  дня). Для команд даты применимы только к простому `git log`; иначе — fail
  (`exec.py:1480-1490`). Для `--read` — фильтр по mtime.
- `--attr key=value` (`exec.py:1349-1358`): значения складываются в `cfg["_attrs"]`,
  попадают в row `attrs`; объявленные в классе плагина (`attributes`) атрибуты отмечаются в
  `processing.applied` как `attr:KEY` (`_engine.py:561`).

## 10. Токен-бюджет (`exec.py:1329-1341`)

- `max_output_tokens` из конфига: `0` — выключено; иначе `cap = min(max_output,
  tokens*4)` байт. Недопустимые значения → fail. При активном бюджете вывод идёт
  через `emit_budget_jsonl`.

## 11. Ошибки, подсказки, метрики

- Таймауты и ошибки чтения пишутся в `errlog` (`exec.py:1554-1557`).
- `_meta.hint` выбирается по исходу: успех/таймаут/все провалились/частично
  (`exec.py:1561-1573`).
- `_meta.plugins` — агрегат по плагинам (`_metrics.aggregate`).
- `_meta.skipped` — число позиций со `status="skipped"` (только при >0).
- При `--raw` — `_meta.raw_bypass` и `_meta.raw_tokens`.
- При `--gain` — `_meta.gain` (`_metrics.gain`, опционально `usd` по
  `economics.tiers.default`).

## 12. Spill, метрики и очистка

- Перед батчем вызываются `store.cleanup(keep_days)` и
  `store.cleanup_metrics(metrics.keep_days)` (best-effort; ошибки игнорируются).
- Вывод пишется в `cli-results/YYYY-MM-DD/<id>.<channel>` (или
  `MULTI_CLI_RESULTS`). Каналы: `stdout, stderr, read, binary, view, errors, ref`.
- Каждая позиция оставляет метрику `kind=row` — запись делают обёртки
  `_run_cmd`/`_run_read`, поэтому cmd, read, dedup-ref, `--raw` и строки-ошибки
  блокировки учитываются одинаково. `--expand`/`--symbols` пишут
  `kind=expand|symbols`; после публикации пишутся `kind=emit` и `kind=batch` с
  фактически записанными байтами. Метрики — `cli-results/_metrics/YYYY-MM-DD.jsonl`,
  отчёт — `multi-metrics` (см. [07-storage-dedup-metrics.md](07-storage-dedup-metrics.md)).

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
# гейты: зависимость, критерий по выводу, fail-fast
bash ./multi-exec.sh --cmd 'id=g1 :: exit 3' --cmd 'id=g2 :: echo never' --require 'g2=g1'
bash ./multi-exec.sh --cmd 'id=g3 :: echo BUILD_OK' --expect 'g3=BUILD_OK'
bash ./multi-exec.sh --cmd 'id=g4 :: echo x' --expect-re 'g4=^zz' --stop-on-error --cmd 'id=g5 :: echo y'
# отказ до запуска: неизвестная зависимость / parallel
bash ./multi-exec.sh --cmd 'id=g6 :: echo x' --require 'g6=zzz'; echo "rc=$?"
bash ./multi-exec.sh --mode parallel --require 'g7=g6' --cmd 'id=g6 :: ls' --cmd 'id=g7 :: ls'; echo "rc=$?"

grep -n "PARALLEL_ALLOW\|def _parallel_safe\|def _run_cmd_locked\|def _run_read_locked\|def _expand_id\|def _inline_preview\|def _apply_expect\|def _skipped_row\|def _validate_gates" multi_cli/exec.py
```