# 07. Spill-хранилище, дедуп и метрики

Домен: `multi_cli/store.py`, `multi_cli/plugins/_dedup.py`,
`multi_cli/plugins/_metrics.py`, `multi_cli/session.py`, `multi_cli/metrics.py`.

## 1. Spill-хранилище (`store.py`)

### 1.1 Расположение

- Корень (`_root`): `MULTI_CLI_RESULTS` env → иначе `./cli-results/`
  (в текущем рабочем каталоге).
- Структура: `<root>/YYYY-MM-DD/<id>.<channel>`.
- Каналы: `stdout`, `stderr`, `read`, `binary`, `view`, `errors`, `ref`
  (см. `clear_spills`).
- `day_dir()` — каталог текущего дня (создаётся при обращении).
- Метрики лежат **вне** датированных каталогов: `<root>/_metrics/YYYY-MM-DD.jsonl`
  (`metrics_dir`, `metrics_path`) и переживают `cleanup` spill-каталогов.

### 1.2 Имена id

- `storage_id(id)`: если `id` ≤ 64 символов и состоит только из
  `[A-Za-z0-9_-]` — используется как есть; иначе `~` + sha256(id). Префикс `~`
  гарантирует непересечение пространств имён.
- `_sanitize_id`: замена недопустимых символов на `_` (для `result_path`).

### 1.3 Запись (`spill`)

- Принимает `str` или `bytes`; для `str` кодирует UTF-8.
- Атомарная запись `_atomic_write` (mkstemp + `os.replace`), без следования
  symlink назначения.
- Возвращает `{path (abs), bytes, lines, sha256}`. `lines` не считает
  терминальный LF отдельной строкой.
- Повторная запись с тем же id/channel перезаписывает файл.

### 1.4 Снапшоты и объекты (`snapshot`, `object_path`)

- `object_path(sha)` — `<day>/.objects/<sha>`, только hex-64 (иначе `ValueError`).
- `snapshot(bytes)` — атомарно публикует объект по его sha256; если объект уже
  есть и его хеш совпадает — переиспользует. Используется дедупом для ref-снапшотов
  тела и view.

### 1.5 Блокировки (`acquire_id_lock`, `release_id_lock`, `_sweep_locks`)

- Лок-файл: `<root>/.locks/<sha256(id)>.lock`, открывается `O_CREAT|O_RDWR|
  O_NOFOLLOW`, режим 0600.
- `fcntl.flock(LOCK_EX|LOCK_NB)`: занято (`EACCES/EAGAIN`) → `None`; прочие ошибки
  пробрасываются.
- Стабилизация inode: после `flock` сверяется `_same_inode(fd, path)`; если файл
  успели удалить, fd считается сиротой и открытие повторяется (до
  `_LOCK_ATTEMPTS` попыток), затем `OSError(EAGAIN, "cannot stabilize id lock")`.
- `release_id_lock` снимает лок-файл **под удерживаемым flock** (запись пути в
  `_HELD_LOCKS`), затем закрывает fd; несовпадение inode или ошибка `unlink`
  не мешают закрытию.
- `_sweep_locks(root)` удаляет свободные `.lock` (не symlink); занятые пропускает,
  ошибки открытия/`unlink` подавляет. Локи вне датированного каталога — запуск
  через полночь не гоняется с другим процессом.

### 1.6 Приватные журналы (`append_private`)

- Открывает `O_CREAT|O_WRONLY|O_APPEND|O_NOFOLLOW|O_NONBLOCK` 0600.
- Требует одиночную регулярную ссылку (`st_nlink==1`), иначе `OSError`.
- `fchmod 0600`; ограниченный `flock` с дедлайном 0.25 с (busy → `BlockingIOError`
  после дедлайна).
- Используется `errlog` и индексами `_metrics`/`_dedup`. Запись best-effort:
  занятый лок → `OSError`, который вызывающий проглатывает, поэтому метрики
  могут теряться (отчёт помечает это в `completeness`).

### 1.7 Очистка (`cleanup`, `cleanup_metrics`)

- `cleanup(max_age_days)` удаляет подкаталоги `YYYY-MM-DD` старше `keep_days`
  (по умолчанию 1) и вызывает `_sweep_locks`. Пропускает symlink и не-каталоги;
  невалидные имена дат игнорирует. Неудачное удаление не засчитывается как
  успешное.
- `cleanup_metrics(keep_days)` удаляет файлы `<root>/_metrics/YYYY-MM-DD.jsonl`
  старше `metrics.keep_days` (по умолчанию 30); symlink и не-`.jsonl` не трогает.
- Обе вызываются в начале `multi-exec` (best-effort, исключения подавляются).

### 1.8 Прочие утилиты

- `result_path(name)` — путь файла-результата в каталоге дня с сохранением
  расширения.
- `_atomic_write` — общая атомарная публикация байтов.

## 2. Дедуп (`_dedup.py`)

### 2.1 Индекс дня

- Файл `<day>/_dedup.jsonl` (`INDEX_NAME`).
- `record(id, channel, sha, lines=None, skip=False, context=None)`: при `skip`
  ничего не пишет; иначе JSON-Lines запись
  `{id, channel, sha, ts, [lines], [context], view_sha256}`. `view_sha256` — хеш
  существующего `<id>.view` или `null`.
- `_load()` устойчив к битым строкам (пропускает невалидный JSON).

### 2.2 TTL и поиск

- `ttl_from(cfg)` — `dedup.ttl_hours` (по умолчанию 0.5); `0` — бессрочно.
- `_fresh(rec, ttl)` — свежесть по `ts`; битый `ts` → не свежий.
- `lookup(sha, channel, ttl_hours, current_id, range_refs, context)`: идёт с конца;
  совпадение по `sha`+`channel`(+`context`); пропускает `current_id`; для `read`
  требует `range_refs`; проверяет свежесть и что тело `<id>.<channel>` всё ещё
  имеет тот же sha. Возвращает запись или `None`.
- `candidate_view(rec, sha, channel)`: под локом источника проверяет тело и
  `view_sha256`, возвращает `(True, view_bytes)` только если совпадают; иначе
  `(False, None)`. Legacy-записи без `view_sha256` не переиспользуются.

### 2.3 Флаги

- `dedup_enabled(cfg)` — `dedup.enabled` (по умолчанию True).
- `range_refs_enabled(cfg)` — `dedup.range_refs` (по умолчанию True).

### 2.4 Использование в `exec`

- stdout-дубль: `<id>.stdout` → `dup_of`, ref версии 2 со снапшотами тела и view.
- read range-ref: повторный срез → `read.dup_of`, `read.lines=[from,to]`.
- Секреты (`_has_secret`), `--raw`, фильтр/атрибуты/даты — не индексируются и не
  переиспользуются.

## 3. Метрики (`plugins/_metrics.py`)

### 3.1 Хранение и идентичность

- Файл: `<root>/_metrics/YYYY-MM-DD.jsonl`, append-only, 0600, **без содержимого
  вывода**. Легаси-путь `<day>/_metrics.jsonl` читается, но больше не пишется.
- Общие поля всех записей: `kind`, `v`, `ts`, `batch_id`, `session`,
  `session_key`, `agent`, `agent_pid`, `machine_prefix`.
- `_identity(cfg, payload=None)`: `batch_id` = `cfg["_batch_id"]` или
  `adhoc-<uuid4>`; идентичность сессии — `cfg["_session"]` или
  `session.detect(payload=…)`.
- `_enabled(cfg)` — `metrics.enabled` (по умолчанию True); при `False` записи не
  пишутся.
- `append_metric(record)` дописывает запись с `ts` (UTC ISO); ошибки записи
  игнорируются.

### 3.2 Записи (схема v2)

- `record_row(row, cfg, source)` — **одна запись на позицию exec для всех путей**:
  cmd, read, dedup-ref, `--raw` и строки-ошибки блокировки. Поля: `source`,
  `plugin`, `state`, `status`, `exit`, `ms`,
  `bytes{stdout,stderr,read,binary,view,errors_lines}`, `dup_of`, `view_based_on`,
  legacy `tokens_est`/`tokens_saved`. Пишется из обёрток `_run_cmd`/`_run_read`
  (`exec.py`), а не из движка: раньше дубли и `--raw` метрик не оставляли.
- `record_expand(id, channel, bytes_emitted, view, cfg, kind)` — `kind=expand`
  (`--expand`, включая `--group`) и `kind=symbols` (`--symbols`).
- `append_emit_metrics(rows, published, meta_bytes, cfg, emitted_bytes, output_truncated)`
  — `kind=emit` (по строке) и `kind=batch` (`rows`, `rows_by_source`,
  `rows_by_state`, `bytes_baseline`, `bytes_emitted_rows`, `bytes_emitted`,
  `meta_bytes`, `output_truncated`, `tokens_*`, `net_saved`). Вызывается **после**
  публикации: `bytes_emitted` — фактически записанные байты.
- `record_search(stats, rc, cfg)` — один запуск `multi-search`: `mode`, `root`,
  `patterns`, `files`, `matches_total`, `matches_shown`, `truncated`, `filter`,
  `baseline_kind` (`reconstructed_grep`), `bytes_baseline`, `bytes_emitted`,
  `matches_file_bytes`, `overflow_file_bytes`, `rc`.
- `record_hook(event, cfg, payload, …)` — `event=pre` (только `deny_reason`) и
  `event=post` (`bytes_baseline` = stdout+stderr, `bytes_emitted` = summary JSON).
- `record_bench(mode, report, emitted_bytes, cfg)` — `mode=tasks|ab`.

### 3.3 Агрегаты для вывода

- `tokens_est(n_bytes)` — `n_bytes // 4`.
- `aggregate(rows)` — `_meta.plugins`: `{plugin: {count, tokens_est, tokens_count, tokens_saved}}` (`tokens_count` — точный счёт, план 19).
- `gain(rows, cfg)` — `{raw_tokens, view_tokens, saved, pct, source}` (+`usd` при
  `economics.tiers.default > 0`); экономия считается по точному счёту.
- `baseline_tokens` / `emitted_tokens` / `emitted_gain` — честная метрика
  контекста; `net_saved` может быть отрицательным.
- `tokens_saved` в row-записи — метрика «view против raw» (не общая экономия).

### 3.4 Чтение и сводка

- `read_records(days=None, root=None)` — обходит `<root>/_metrics/*.jsonl` и
  легаси `<day>/_metrics.jsonl`; битые строки и не-dict **считаются**
  (`unparsable_lines`), а не роняют чтение; каждая запись получает `day`.
- `normalize(record)` — легаси: нет `kind` → `row`; нет `bytes` → из
  `tokens_est`/`tokens_saved`; `bytes_baseline/bytes_emitted` из `tokens_*`.
- `summarize(records, stats)` — агрегация **по байтам** (legacy `tokens_*` = `bytes // 4`, деление один раз) плюс точные `tokens_count_baseline`/`tokens_count_emitted` из записей (план 19):
  `sources`, `records`, `batches`, `rows`, `expands`, `searches`, `hooks`,
  `bench_runs`, `calls_baseline`, `calls_actual`, `calls_saved`,
  `bytes_baseline`, `bytes_emitted`, `tokens_*`, `net_saved`, `net_saved_pct`,
  `tokens_view_saved`, `tokens_cached` (spill-дедуп `dup_of`, **не** кэш промптов
  модели), `tokens_wasted`, `rows_negative`, `completeness`.
- `completeness` = `{missing_rows, unparsable_lines, legacy_records, files,
  partial}`; `missing_rows` — расхождение `rows` из batch-записи с числом
  row-записей того же `batch_id`; `partial: true` при потерях.
- `group_by(records, key)` — сводки по `source|plugin|state|batch|session|agent`.
- Правило против двойного счёта: токены берутся из `batch`/`search`/`hook`/
  `bench`, `row` — только для view/dedup-разбивки.

## 4. Сессия агента (`session.py`)

- `detect(env=None, ppid=_UNSET, payload=None)` →
  `{agent, session, session_key, agent_pid, machine_prefix}`.
- Приоритет: `MULTI_CLI_SESSION` (`explicit`) → payload хука
  (`session_id`/`sessionId`/`conversation_id`, `payload`) → переменные окружения
  агента (`KILO_RUN_ID`, `CLAUDE_CODE_SESSION_ID`, `CODEX_SESSION_ID`,
  `CURSOR_CONVERSATION_ID`, `COPILOT_AGENT_SESSION_ID`, `CODEBUDDY_SESSION_ID`,
  `OPENCODE_SESSION_ID`, `PI_SESSION_ID`, `MUSE_SESSION_ID`,
  `CLAUDE_SESSION_ID`; `run`) → `pid-<ppid>` (`pid`) → `unknown`.
- Никаких баз, транскриптов и логов агента не читается: только `os.environ` и
  `os.getppid()`. `machine_prefix` — первые 8 символов `KILO_MACHINE_ID`.
- `session` хранится с префиксом агента (`kilo:<id>`); `/clear` у Claude Code
  меняет id, поэтому в метриках пишется и `agent_pid`, а отчёт умеет
  `--session-key pid`.

## 5. Команда `multi-metrics` (`metrics.py`)

```
multi-metrics [--day D] [--since D] [--until D]
  [--session last|current|<id>|all] [--session-key run|pid|all]
  [--source exec|search|hook|bench|expand|all]
  [--batch ID] [--id ID] [--plugin P] [--state S] [--agent A]
  [--by source|plugin|state|batch|session|agent|none]
  [--detail meta|summary|batches|rows] [--top N] [--output FILE]
```

- Ничего не запускает и не пишет в spill; читает метрики и печатает одну строку
  JSON (`summary` + `_meta`).
- `--session current` читает env процесса отчёта; дефолт `last` — последняя
  сессия по `ts`. `--source` отображается в набор `kind`.
- `--detail batches|rows` публикует не больше `--top` записей; полный набор —
  в `--output FILE` (атомарно, 0600).
- `_meta.scope` фиксирует, что отчёт покрывает exec+search+hook+bench+expand.
- rc: `0` — есть записи; `1` — записей нет; `2` — ошибка аргументов/записи файла.

## 6. Связь с журналом ошибок

`errlog.log` (`errlog.py`) использует `store.append_private` и пишет
`<root>/YYYY-MM-DD/errors.log` — журнал лежит в датированном каталоге и
удаляется вместе с ним по `keep_days` (`cleanup`). `MULTI_CLI_ERROR_LOG` задаёт
явный путь, который не ротируется.

## Как проверить по коду

```bash
PYTHONPATH=$PWD MULTI_CLI_RESULTS=/tmp/mc-spill python3 - <<'PY'
from multi_cli import store
m=store.spill('demo','stdout','hello\n')
print(m)
print('metrics:', store.metrics_path())
print('cleanup:', store.cleanup(1), store.cleanup_metrics(30))
PY
bash ./multi-exec.sh --cmd 'id=demo :: printf hello'
bash ./multi-metrics.sh --session all --by source
grep -n "def metrics_dir\|def metrics_path\|def cleanup_metrics\|def _sweep_locks" multi_cli/store.py
grep -n "def record_row\|def record_expand\|def append_emit_metrics\|def record_search\|def record_hook\|def record_bench\|def read_records\|def summarize\|def group_by" multi_cli/plugins/_metrics.py
grep -n "AGENT_SESSION_ENV\|def detect" multi_cli/session.py
```
