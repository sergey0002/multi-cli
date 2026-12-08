# 07. Spill-хранилище, дедуп и метрики

Домен: `multi_cli/store.py`, `multi_cli/plugins/_dedup.py`,
`multi_cli/plugins/_metrics.py`.

## 1. Spill-хранилище (`store.py`)

### 1.1 Расположение

- Корень (`_root`): `MULTI_CLI_RESULTS` env → иначе `./cli-results/`
  (в текущем рабочем каталоге).
- Структура: `<root>/YYYY-MM-DD/<id>.<channel>`.
- Каналы: `stdout`, `stderr`, `read`, `binary`, `view`, `errors`, `ref`
  (см. `clear_spills`, `store.py:76`).
- `day_dir()` (`store.py:92`) — каталог текущего дня (создаётся при обращении).

### 1.2 Имена id

- `storage_id(id)` (`store.py:40`): если `id` ≤ 64 символов и состоит только из
  `[A-Za-z0-9_-]` — используется как есть; иначе `~` + sha256(id). Префикс `~`
  гарантирует непересечение пространств имён.
- `_sanitize_id` (`store.py:33`): замена недопустимых символов на `_` (для
  `result_path`).

### 1.3 Запись (`spill`, `store.py:137`)

- Принимает `str` или `bytes`; для `str` кодирует UTF-8.
- Атомарная запись `_atomic_write` (mkstemp + `os.replace`), без следования
  symlink назначения.
- Возвращает `{path (abs), bytes, lines, sha256}`. `lines` не считает
  терминальный LF отдельной строкой.
- Повторная запись с тем же id/channel перезаписывает файл.

### 1.4 Снапшоты и объекты (`snapshot`, `object_path`, `store.py:169-184`)

- `object_path(sha)` — `<day>/.objects/<sha>`, только hex-64 (иначе `ValueError`).
- `snapshot(bytes)` — атомарно публикует объект по его sha256; если объект уже
  есть и его хеш совпадает — переиспользует. Используется дедупом для ref-снапшотов
  тела и view.

### 1.5 Блокировки (`acquire_id_lock`, `release_id_lock`, `store.py:51`)

- Лок-файл: `<root>/.locks/<sha256(id)>.lock`, открывается `O_CREAT|O_RDWR|
  O_NOFOLLOW`, режим 0600.
- `fcntl.flock(LOCK_EX|LOCK_NB)`: занято (`EACCES/EAGAIN`) → `None`; прочие ошибки
  пробрасываются.
- Лок-файлы никогда не удаляются. `release_id_lock` закрывает fd (снимает flock).
- Локи вне датированного каталога — запуск через полночь не гоняется с другим
  процессом.

### 1.6 Приватные журналы (`append_private`, `store.py:109`)

- Открывает `O_CREAT|O_WRONLY|O_APPEND|O_NOFOLLOW|O_NONBLOCK` 0600.
- Требует одиночную регулярную ссылку (`st_nlink==1`), иначе `OSError`.
- `fchmod 0600`; ограниченный `flock` с дедлайном 0.25 с (busy → `BlockingIOError`
  после дедлайна).
- Используется `errlog` и `_metrics`/`_dedup` индексами.

### 1.7 Очистка (`cleanup`, `store.py:187`)

- Удаляет подкаталоги `YYYY-MM-DD` старше `max_age_days` (`keep_days`).
- Пропускает symlink и не-каталоги; невалидные имена дат игнорирует.
- Удаляет `shutil.rmtree`; неудачное/частичное удаление не засчитывается как
  успешное (best-effort, обработка продолжается).
- Возвращает число удалённых каталогов. Вызывается в начале `multi-exec`.

### 1.8 Прочие утилиты

- `result_path(name)` (`store.py:219`) — путь файла-результата в каталоге дня с
  сохранением расширения.
- `_atomic_write` (`store.py:97`) — общая атомарная публикация байтов.

## 2. Дедуп (`_dedup.py`)

### 2.1 Индекс дня

- Файл `<day>/_dedup.jsonl` (`INDEX_NAME`).
- `record(id, channel, sha, lines=None, skip=False, context=None)`
  (`_dedup.py:28`): при `skip` ничего не пишет; иначе JSON-Lines запись
  `{id, channel, sha, ts, [lines], [context], view_sha256}`.
  `view_sha256` — хеш существующего `<id>.view` или `null`.
- `_load()` устойчив к битым строкам (пропускает невалидный JSON).

### 2.2 TTL и поиск

- `ttl_from(cfg)` — `dedup.ttl_hours` (по умолчанию 0.5); `0` — бессрочно.
- `_fresh(rec, ttl)` — свежесть по `ts`; битый `ts` → не свежий.
- `lookup(sha, channel, ttl_hours, current_id, range_refs, context)`
  (`_dedup.py:81`): идёт с конца; совпадение по `sha`+`channel`(+`context`);
  пропускает `current_id`; для `read` требует `range_refs`; проверяет свежесть и
  что тело `<id>.<channel>` всё ещё имеет тот же sha. Возвращает запись или `None`.
- `candidate_view(rec, sha, channel)` (`_dedup.py:112`): под локом источника
  проверяет тело и `view_sha256`, возвращает `(True, view_bytes)` только если
  совпадают; иначе `(False, None)`. Legacy-записи без `view_sha256` не
  переиспользуются.

### 2.3 Флаги

- `dedup_enabled(cfg)` — `dedup.enabled` (по умолчанию True).
- `range_refs_enabled(cfg)` — `dedup.range_refs` (по умолчанию True).

### 2.4 Использование в `exec`

- stdout-дубль: `<id>.stdout` → `dup_of`, ref версии 2 со снапшотами тела и view
  (`exec.py:249-303`).
- read range-ref: повторный срез → `read.dup_of`, `read.lines=[from,to]`
  (`exec.py:496-533`).
- Секреты (`_has_secret`), `--raw`, фильтр/атрибуты/даты — не индексируются и не
  переиспользуются.

## 3. Метрики (`_metrics.py`)

- `tokens_est(n_bytes)` — `n_bytes // 4` (оценка токенов).
- `append_metric(record)` (`_metrics.py:18`): дописывает JSON-Lines в
  `<day>/_metrics.jsonl` с `ts` (UTC ISO); без содержимого вывода; ошибки записи
  игнорируются.
- `aggregate(rows)` (`_metrics.py:32`): `_meta.plugins` —
  `{plugin: {count, tokens_est, tokens_saved}}` по `processing.plugin`;
  `tokens_saved` = оценка разницы raw-канала и view.
- `gain(rows, cfg)` (`_metrics.py:51`): `{raw_tokens, view_tokens, saved, pct}`
  (raw включает stdout+stderr; при отсутствии view эффективным считается raw);
  при `economics.tiers.default > 0` добавляет `usd = saved*rate/1e6`.
- `baseline_tokens(row)` / `emitted_tokens(row)` / `emitted_gain(rows, published)`
  — честная метрика контекста: `baseline` = токены сырых каналов, `emitted` =
  токены опубликованного JSON row, `net_saved = baseline − emitted` (может быть
  отрицательным).
- `append_emit_metrics(rows, published, meta_bytes=0)` — записи `kind=emit` (по
  строке) и `kind=batch` (включая байты опубликованного `_meta`) с
  `tokens_baseline`/`tokens_emitted`/`net_saved`.
- Вызов: `_engine._finish` пишет запись на каждый обработанный row; `exec.main`
  собирает `_meta.plugins` и (по `--gain`) `_meta.gain`, а после проекции —
  `emitted_gain` и `append_emit_metrics`.
- Контекст дедупа (`exec._DEDUP_CFG_EXCLUDE`) исключает `_validated_reads`, `row`,
  `_row`, `_detail`: смена проекции вывода не инвалидирует найденные дубли.

## 4. Связь с журналом ошибок

`errlog.log` (`errlog.py`) использует `store.append_private` и пишет
`<root>/errors.log`, который переживает `cleanup` (лежит в корне, не в
датированном каталоге).

## Как проверить по коду

```bash
PYTHONPATH=$PWD MULTI_CLI_RESULTS=/tmp/mc-spill python3 - <<'PY'
from multi_cli import store
m=store.spill('demo','stdout','hello\n')
print(m)
print('storage_id long:', store.storage_id('x'*70)[:3])
print('cleanup:', store.cleanup(1))
PY
grep -n "def spill\|def snapshot\|def object_path\|def acquire_id_lock\|def cleanup\|def append_private" multi_cli/store.py
grep -n "def record\|def lookup\|def candidate_view\|def ttl_from" multi_cli/plugins/_dedup.py
grep -n "def tokens_est\|def append_metric\|def aggregate\|def gain" multi_cli/plugins/_metrics.py
```