# Логи Kilo Code: где лежат и как читать

Практический гайд по логам Kilo Code на этой машине. Проверено на
`kilocode.kilo-code-7.8.40` (VS Code Remote Server), backend `version=7.8.40`,
2026-12-09.

Kilo Code — это два слоя, и у каждого свои логи:

1. **Расширение VS Code** (`kilocode.kilo-code`) — Agent Manager, diff-панели,
   worktree-здоровье. Пишет в `output_logging_*` внутри логов VS Code.
2. **Backend `kilo serve`** (внутри исторически называется `opencode`) —
   сессии, модели, инструменты, MCP, permissions. Пишет в
   `~/.local/share/kilo/log/` и в SQLite-базу `kilo.db`.

Главное правило: **процессные логи отвечают «что происходило», а `kilo.db` —
«что в итоге получилось»**. Для разбора инцидента нужны оба.

## Карта за 30 секунд

| Что | Где | Формат |
|-----|-----|--------|
| Логи расширения (Agent Manager) | `~/.vscode-server/data/logs/<session>/exthost<N>/output_logging_<ts>/1-Kilo Agent Manager.log` | текст, ISO-время |
| Diff-панели расширения | там же, `2-Kilo Diff Panel.log`, `3-Kilo Diff Virtual.log` | текст, часто пустые |
| Глобальный лог backend | `~/.local/share/kilo/log/opencode.log` | logfmt: `timestamp=… level=… run=… message=…` |
| Лог процесса backend | `~/.local/share/kilo/log/<YYYY-MM-DDTHHMMSS>.log` | `LEVEL ISO8601 +ms service=… key=value` |
| Структурированные сессии/сообщения | `~/.local/share/kilo/kilo.db` (SQLite, ~6.5 ГБ) | таблицы `session`, `message`, `part`, `event`, … |
| Сырые выводы инструментов | `~/.local/share/kilo/tool-output/tool_*` | обычный текст/JSON |
| Диффы сессий | `~/.local/share/kilo/storage/session_diff*/` | JSON-массив `{file, patch}` |
| Runtime-состояние | `~/.local/state/kilo/` | `model.json`, `session-turn/`, `background-process/` |

## 1. Логи расширения (Kilo Code в VS Code)

### Путь

Для Remote Server (текущий случай):

```text
~/.vscode-server/data/logs/<YYYYMMDDTHHMMSS>/exthost<N>/output_logging_<YYYYMMDDTHHMMSS>/
```

Внутри три канала Kilo:

```text
1-Kilo Agent Manager.log
2-Kilo Diff Panel.log
3-Kilo Diff Virtual.log
```

Для локального VS Code каталог логов другой:

| ОС | База |
|----|------|
| Linux | `~/.config/Code/logs/` |
| macOS | `~/Library/Application Support/Code/logs/` |
| Windows | `%APPDATA%\Code\logs\` |
| Remote / Codespaces | `~/.vscode-server/data/logs/` |

`<session>` — время старта окна VS Code, `exthost<N>` — номер extension host,
`output_logging_<ts>` — момент перезапуска extension host. Один и тот же
инцидент может лежать в нескольких `exthost*`: смотри последний по mtime.

```bash
# самый свежий каталог логов и его Kilo-каналы
LS=$(ls -td ~/.vscode-server/data/logs/* | head -1)
find "$LS" -name '1-Kilo Agent Manager.log' -printf '%T@\t%p\n' | sort -rn | head
```

### Формат строк

Обычный текст, время ISO-8601 UTC (суффикс `Z`), префикс модуля в `[...]`:

```text
[StateManager] Loaded state: 1 worktrees, 1 sessions
2026-12-07T09:46:38.167Z worktree health: absent-restorable=1 orphans=0 pruned
[WorktreeManager] worktree pool: removing unused slot .../worktree-pool/sf-.../booming-rock
2026-12-07T09:46:39.699Z Local stats: emitting files=48 +3366 -444 ↑23 ↓0
```

Что искать:

| Маркер | О чём говорит |
|--------|----------------|
| `worktree health:` | состояние worktree-пула: `orphans`, `absent-restorable`, `pruned` |
| `[WorktreeManager]` | создание/удаление/переиспользование worktree |
| `Local stats:` | статистика локальной сессии `files +added -deleted ↑ahead ↓behind` |
| `[StateManager] Loaded state:` | сколько worktree/сессий восстановлено при старте |
| `error`, `failed`, `timeout` | сбои самого расширения |

```bash
LOG=$(find "$LS" -name '1-Kilo Agent Manager.log' | head -1)
rg -n 'worktree health|WorktreeManager|error|failed|timeout' "$LOG"
```

`2-Kilo Diff Panel.log` и `3-Kilo Diff Virtual.log` — диагностика webview
diff-панелей. В норме они пустые (0 байт); непустые — признак проблемы с
diff-вьювером.

Каналы также видны в UI: **Output → выпадающий список → Kilo Agent Manager /
Kilo Diff Panel / Kilo Diff Virtual**. Файлы — это те же логи на диске.

## 2. Логи backend (`kilo serve`)

Каталог: `~/.local/share/kilo/log/`.

### 2.1. `opencode.log` — глобальный поток (logfmt)

Имя историческое (Kilo вырос из opencode) и **не** означает, что это логи
opencode. Формат:

```text
timestamp=2026-12-08T21:04:19.384Z level=INFO run=abb20ce6 message=stream providerID=plusvibeapi modelID=deepseek-v4.1-flash-1017 session.id=ses_... small=false agent=code mode=primary
timestamp=2026-12-08T21:04:20.171Z level=INFO run=ae673418 message=evaluated permission=bash pattern="grep -n ..." action.permission=bash action.pattern=* action.action=ask action.source=global
timestamp=2026-12-08T21:04:20.171Z level=INFO run=ae673418 message=asking id=per_... permission=bash patterns="[...]"
```

Ключевые поля:

| Поле | Значение |
|------|----------|
| `timestamp` | ISO-8601 UTC, миллисекунды |
| `level` | `DEBUG` / `INFO` / `WARN` / `ERROR` |
| `run` | короткий id процесса/цикла; связывает строки одного запуска |
| `message` | тип события: `loop`, `process`, `stream`, `evaluated`, `asking`, `mcp stderr`, … |
| `session.id` | id сессии `ses_*` — главный ключ корреляции |
| `agent`, `mode` | `code`/`plan-worker`/`explore`/… и `primary`/`subagent` |
| `providerID`, `modelID` | модель, выбранная для запроса |
| `llm.runtime` | `ai-sdk` и т.п. |
| `key` | имя MCP-сервера для `mcp stderr` |
| `output` | stderr MCP-сервера (в кавычках) |

Типовые сообщения:

- `loop session.id=… step=N` — начало шага агентного цикла;
- `process … messageID=…` — обработка сообщения;
- `stream … small=false agent=code` — вызов LLM;
- `llm runtime selected` — какой runtime/провайдер реально выбран;
- `evaluated permission=…` / `asking id=per_…` — проверка и запрос разрешения;
- `mcp stderr key=<server>` — stderr MCP-сервера;
- `server unavailable key=<server>` — MCP не поднялся;
- `failed to getPrompt` — ошибка MCP-промпта;
- `exiting loop` / `disposing instance` — завершение.

### 2.2. `<timestamp>.log` — лог конкретного процесса

Имя — время старта процесса (`2026-12-08T160509.log`). Формат человекочитаемый:

```text
INFO  2026-12-08T16:05:10 +1538ms service=default version=7.8.40 command=serve process_role=main run_id=2c947285-... opencode
INFO  2026-12-08T16:05:12 +1546ms service=parent-watchdog parent=95151 ppid=95151 intervalMs=1000 watching parent process
WARN  2026-12-08T16:06:08 +6144ms service=kilo-sessions error=Error: attachRemoteSession: no remote connection attached-state heartbeat failed
INFO  2026-12-08T16:45:36 +15305ms service=kilo-sessions sessionId=ses_... session bootstrap skipped: no client
```

Поля: `LEVEL`, абсолютное время, `+Nms` от предыдущей строки, `service=…`,
дальше произвольные `key=value`. Здесь полезны `service`:

| `service` | Что смотреть |
|-----------|--------------|
| `default` | старт: версия, команда, `run_id`, роль процесса |
| `parent-watchdog` | слежение за родительским процессом (VS Code) |
| `bus` | `session.turn.open/close` — границы хода агента |
| `marketplace` | загрузка каталогов agents/mcps/skills/plugins, HTTP-статусы |
| `model-cache` | обновление списка моделей провайдеров |
| `kilo-gateway` | баланс/авторизация gateway |
| `kilo-sessions` | bootstrap/heartbeat сессий |
| `mcp` | запуск и stderr MCP-серверов |

### 2.3. Как читать

```bash
LOG=~/.local/share/kilo/log

# самый свежий процессный лог
NEW=$(ls -t "$LOG"/20*.log | head -1); echo "$NEW"

# ошибки и предупреждения
rg -n '^(WARN|ERROR)' "$NEW"
rg -n 'level=(WARN|ERROR)' "$LOG/opencode.log"

# всё по одной сессии
rg -n '' "$LOG"/*.log

# MCP-проблемы
rg -n 'mcp stderr|server unavailable|failed to getPrompt' "$LOG/opencode.log"

# HTTP/каталоги/модели
rg -n 'service=marketplace|service=model-cache|service=kilo-gateway' "$NEW"
```

Порядок разбора: `_meta`/уровень → `stderr.tail` (если есть) → строка `ERROR`
→ контекст ±20 строк → `session.id` → соответствующая сессия в `kilo.db`.

## 3. `kilo.db` — структурированный источник истины

`~/.local/share/kilo/kilo.db` — SQLite (на момент проверки ~6.5 ГБ + WAL
~4.5 МБ). Это не «лог» в классическом смысле, но именно здесь лежит полная
история: сессии, сообщения, части сообщений, события, todo, board.

> **Безопасность:** открывай только read-only и не копируй БД на ходу.
> `sqlite3` CLI в этой среде не установлен — используй Python (`sqlite3` stdlib).

### 3.1. Таблицы

| Таблица | Строк (пример) | Назначение |
|---------|----------------|------------|
| `session` | 986 | сессии и субагенты, модель, агент, токены, стоимость |
| `message` | 88 921 | сообщения, `data` — JSON (`role`, `agent`, `modelID`, …) |
| `part` | 354 885 | части сообщений, `data` — JSON (`text`, `reasoning`, `tool`, …) |
| `event` | 1 371 318 | event-sourcing журнал (`message.part.updated.1`, …) |
| `event_sequence` | 986 | последний `seq` по агрегату (сессии) |
| `project` | 11 | проекты (worktree) |
| `project_directory` | 21 | доп. каталоги проектов |
| `todo` | 666 | todo-пункты сессий |
| `kilo_board` | 534 | доски координации агентов |
| `kilo_board_message` | 338 | сообщения доски |
| `credential` | 7 | учётные данные (секреты!) |
| `migration` | 44 | применённые миграции схемы |

### 3.2. Схема ключевых таблиц

`session`:

```text
id, project_id, workspace_id, parent_id, slug, directory, path, title, version,
share_url, summary_additions/deletions/files/diffs, metadata, cost,
tokens_input/output/reasoning/cache_read/cache_write, revert, permission,
agent, model, time_created, time_updated, time_compacting, time_archived
```

`message`:

```text
id, session_id, time_created, time_updated, data
```

`part`:

```text
id, message_id, session_id, time_created, time_updated, data
```

`event`:

```text
id, aggregate_id, seq, type, data
```

Важно: **время в `kilo.db` — epoch в миллисекундах**.
`1796764012352` → `2026-12-08 21:06:52 UTC`.

`parent_id` у сессии — родительская сессия. Так строится дерево субагентов:
главная сессия → `plan-worker`/`explore`/… → их дети.

### 3.3. `message.data` (JSON)

```json
{
  "parentID": "msg_...",
  "role": "assistant",
  "mode": "code",
  "agent": "code",
  "variant": "",
  "path": {"cwd": "/home/newuser/projects/multicall", "root": "..."},
  "cost": 0,
  "tokens": {"input": 0, "output": 0, "reasoning": 0,
             "cache": {"read": 0, "write": 0}},
  "modelID": "deepseek-v4.1-flash-1017",
  "providerID": "plusvibeapi",
  "time": {"created": 1796764025909}
}
```

### 3.4. `part.data` (JSON) — типы

| `type` | Смысл | Поля |
|--------|-------|------|
| `text` | ответ агента/пользователя | `text` |
| `reasoning` | reasoning-блок | `text`, `time` |
| `tool` | вызов инструмента | `tool`, `callID`, `state` |
| `step-start` | начало шага | `time.start` |
| `step-finish` | конец шага | `reason`, `time`, `tokens`, `cost`, `metrics` |
| `file` | приложенный файл | метаданные файла |
| `patch` | применённый патч | — |
| `compaction` | сжатие контекста | — |

`state` инструмента:

```json
{"status": "completed", "input": {...}, "output": "...", "metadata": {...},
 "title": "...", "time": {"start": 1796764162818, "end": 1796764172667}}
```

Статусы: `pending`, `running`, `completed`, `error` (у `error` — поле
`error`, у `pending` — `raw`).

`step-finish` удобен для расхода на шаг:

```json
{"reason": "tool-calls", "type": "step-finish",
 "time": {"start": 1796764162818, "end": 1796764172667, "elapsed": 9849},
 "tokens": {"total": 74409, "input": 639, "output": 146,
            "reasoning": 925, "cache": {"write": 0, "read": 72699}},
 "cost": 0}
```

### 3.5. `event` — журнал изменений

`aggregate_id` — id сессии, `seq` — монотонный номер, `type` — тип с
версией в суффиксе. Наблюдаемые типы:

```text
session.created.1        session.updated.1
message.updated.1        message.removed.1
message.part.updated.1   message.part.removed.1
session.next.moved.1
```

`event` нужен, когда важно восстановить **порядок и дельты** (например,
потоковые обновления `message.part.updated.1`), а `part` хранит только
последнее состояние.

### 3.6. Рецепты запросов

Все примеры — read-only. Первый фрагмент открывает соединение `con`; следующие
используют его же (и переменную `SID`), поэтому запускай их в одном процессе
или добавляй `con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)` в начало.

**Последние сессии проекта:**

```python
import sqlite3
DB = "/home/newuser/.local/share/kilo/kilo.db"
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
rows = con.execute("""
    SELECT id, parent_id, agent, model, title,
           datetime(time_updated/1000, 'unixepoch', 'localtime') AS updated,
           tokens_input, tokens_output, tokens_reasoning, cost
    FROM session
    WHERE directory = ?
    ORDER BY time_updated DESC
    LIMIT 20
""", ("/home/newuser/projects/multicall",))
for r in rows:
    print(dict(r))
```

**Восстановить переписку сессии:**

```python
import sqlite3, json
DB = "/home/newuser/.local/share/kilo/kilo.db"
SID = "ses_..."  # подставь id
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
con.row_factory = sqlite3.Row

msgs = con.execute(
    "SELECT id, data FROM message WHERE session_id=? ORDER BY time_created",
    (SID,),
)
for m in msgs:
    md = json.loads(m["data"])
    print(f"\n===== {md.get('role')} {m['id']}")
    for p in con.execute(
        "SELECT data FROM part WHERE message_id=? ORDER BY time_created",
        (m["id"],),
    ):
        pd = json.loads(p["data"])
        t = pd.get("type")
        if t == "text":
            print(pd.get("text", ""))
        elif t == "reasoning":
            print("[reasoning]", (pd.get("text") or "")[:300])
        elif t == "tool":
            st = pd.get("state") or {}
            print(f"[tool {pd.get('tool')} {st.get('status')}]",
                  st.get("input"))
```

**Все вызовы инструментов сессии (и их длительность):**

```python
import sqlite3
DB = "/home/newuser/.local/share/kilo/kilo.db"
SID = "ses_..."
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
rows = con.execute("""
    SELECT json_extract(data, '$.tool')             AS tool,
           json_extract(data, '$.state.status')     AS status,
           json_extract(data, '$.state.time.start') AS t0,
           json_extract(data, '$.state.time.end')   AS t1
    FROM part
    WHERE session_id = ? AND json_extract(data, '$.type') = 'tool'
    ORDER BY time_created
""", (SID,))
for r in rows:
    ms = (r["t1"] - r["t0"]) if r["t1"] and r["t0"] else None
    print(f"{r['tool']:<16} {r['status']:<10} {ms}")
```

**Ошибки инструментов:**

```python
rows = con.execute("""
    SELECT session_id, json_extract(data, '$.tool') AS tool,
           json_extract(data, '$.state.error')       AS error
    FROM part
    WHERE json_extract(data, '$.state.status') = 'error'
    ORDER BY time_created DESC
    LIMIT 50
""")
for r in rows:
    print(dict(r))
```

**Дерево субагентов:**

```python
ROOT_SID = "ses_..."  # корневая сессия
rows = con.execute("""
    WITH RECURSIVE tree(id, parent_id, agent, title, depth) AS (
        SELECT id, parent_id, agent, title, 0
        FROM session WHERE id = ?
        UNION ALL
        SELECT s.id, s.parent_id, s.agent, s.title, tree.depth + 1
        FROM session s JOIN tree ON s.parent_id = tree.id
    )
    SELECT depth, id, agent, substr(title, 1, 70) AS title
    FROM tree ORDER BY depth, id
""", (ROOT_SID,))
for r in rows:
    print("  " * r["depth"], r["agent"], r["id"], r["title"])
```

**Стоимость/токены по проекту:**

```python
rows = con.execute("""
    SELECT substr(directory, 1, 40) AS dir, COUNT(*) AS sessions,
           SUM(tokens_input) AS tok_in, SUM(tokens_output) AS tok_out,
           SUM(tokens_reasoning) AS tok_reason, ROUND(SUM(cost), 6) AS cost
    FROM session
    GROUP BY directory
    ORDER BY sessions DESC
""")
```

**Todo сессии:**

```python
for r in con.execute("""
    SELECT position, status, priority, content
    FROM todo WHERE session_id=? ORDER BY position
""", (SID,)):
    print(dict(r))
```

**Доска координации (если используется):**

```python
for r in con.execute("""
    SELECT seq, type, sender_session_id, recipient,
           substr(body, 1, 200) AS body
    FROM kilo_board_message
    WHERE board_root_session_id=? ORDER BY seq
""", (ROOT_SID,)):
    print(dict(r))
```

## 4. Сырые данные и артефакты

### `tool-output/`

`~/.local/share/kilo/tool-output/tool_*` — полные выводы инструментов, которые
не влезли в контекст (на проверке 28 файлов, от десятков КБ до ~5.5 МБ).
Ищи по времени и содержимому:

```bash
rg -l 'нужная строка' ~/.local/share/kilo/tool-output
rg -n 'ERROR|Exception' ~/.local/share/kilo/tool-output | head
```

### `storage/`

| Путь | Содержимое |
|------|------------|
| `storage/session_diff/<ses>.json` | текущий дифф сессии: `[{file, patch}]` |
| `storage/session_diff_base/<ses>.json` | базовый дифф (снимок) |
| `storage/session_share/<ses>.json` | метаданные шаринга сессии |
| `storage/wakeup/<ses>/` | состояние отложенных пробуждений |

### `state/`

`~/.local/state/kilo/` — не логи, а рантайм-состояние:

| Путь | Что |
|------|-----|
| `model.json` | выбранная модель по агентам |
| `vscode-model.json` | предпочитаемая модель для VS Code |
| `session-turn/<ses>.<pid>` | маркер активного хода (внутри — имя пользователя) |
| `background-process/`, `locks/` | состояние фоновых процессов и блокировок |
| `indexing/` | кеш индексации (LanceDB) |

## 5. Сквозные сценарии

### «Почему последний ход сломался?»

1. Найди свежий процессный лог: `ls -t ~/.local/share/kilo/log/20*.log | head -1`.
2. `rg -n '^(WARN|ERROR)' <log>` — что именно упало.
3. Возьми `session.id` из строки и найди все строки по нему в `opencode.log`.
4. Открой сессию в БД (рецепт «Восстановить переписку») и посмотри последние
   `tool`-части со `status=error`.
5. Если ошибка инструмента — проверь `tool-output/` и `state.error`.
6. Если ошибка MCP — `rg 'mcp stderr|server unavailable' opencode.log` и
   проверь конфиг MCP.

### «Куда делись токены?»

- По сессии: `session.tokens_input/output/reasoning/cache_*`, `session.cost`.
- По шагам: `part.type='step-finish'` → `tokens`, `cost`, `time.elapsed`.
- По модели: `session.model` (JSON `{id, providerID, variant}`).

### «Кто кого породил?»

`session.parent_id` + рекурсивный запрос из §3.6. Дополнительно в логах:
`agent=... mode=primary|subagent` в строках `message=stream`.

### «Что показывал permission prompt?»

В логах:

```bash
rg -n 'message=evaluated permission|message=asking' ~/.local/share/kilo/log/opencode.log
```

`evaluated` — проверка правила (`action=allow|ask|deny`, `source=global|...`),
`asking id=per_*` — реальный запрос пользователю. Таблица `permission` в БД
на проверке пустая, поэтому источник — лог.

### «Совпадают ли время лога и БД?»

Логи — ISO-8601 UTC. БД — epoch **мс** UTC. Пересчёт:

```python
import datetime
datetime.datetime.fromtimestamp(1796764012352 / 1000, datetime.UTC)
# 2026-12-08 21:06:52.352000+00:00
```

## 6. Ротация, размеры, ретеншн

- `opencode.log` — append-only, на проверке ~45 МБ, без ротации. Чистить
  вручную только при остановленном Kilo.
- `<timestamp>.log` — по файлу на процесс, от единиц КБ до ~50 КБ.
- Логи расширения — до ~440 КБ на канал, живут в каталогах сессий VS Code.
- `retention/state.json` — последняя чистка сессий (на проверке: `scanned=826`,
  `deleted=0`). Политика мягкая, старые сессии не удаляются агрессивно.
- `kilo.db` растёт быстро (event-журнал). Не запускай `VACUUM` при работающем
  Kilo и не удаляй `-wal`/`-shm` — потеряешь незакоммиченные данные.

## 7. Безопасность

В логах и БД есть секреты:

- `~/.local/share/kilo/auth.json` (права `600`) — токены провайдеров;
- таблица `credential` — учётные данные интеграций;
- `tool-output/` и `part.data` могут содержать `.env`, токены, приватные URL;
- `opencode.log` может содержать тела MCP-stderr.

При передаче логов наружу вырезай секреты:

```bash
rg -v 'api[_-]?key|token|password|secret|Authorization' <file>
```

Не публикуй `kilo.db` целиком: это полная история переписки и команд.

## 8. Что уже видно в логах (снимок 2026-12-09)

Срез по `opencode.log` (~45 МБ): `INFO` 229 974, `WARN` 2 972, `ERROR` 1 126.
Самые частые WARN/ERROR:

| Кол-во | Уровень | Сообщение | Как читать |
|-------:|---------|-----------|------------|
| 2 781 | WARN | `payload still large after pruning` | контекст почищен, но запрос всё ещё большой: ищи гигантские `tool-output/` и вложения |
| 686 | ERROR | `stream error` | сбой стрима провайдера; смотри `providerID`/`modelID` и время, рядом обычно retry |
| 270 | ERROR | `process` | ошибка обработки сообщения/шага; смотри соседние строки и `part.state.status=error` |
| 179 | WARN | `server unavailable` | MCP-сервер не поднялся; проверь `key=<server>` и `mcp stderr` |
| 142 | ERROR | `failed to getPrompt` | MCP-промпт недоступен (часто следствие `server unavailable`) |
| 19 | ERROR | `Failed to fetch models.dev` | внешний каталог моделей недоступен; используется кеш `~/.cache/kilo/models.json` |
| 7 | ERROR | `compaction failed` | не удалось сжать контекст; смотри `compaction`-части |
| 7 | WARN | `MCP connection closed` | MCP-соединение закрылось; перезапуск/таймаут сервера |
| 1 | WARN | `prompt_async database busy` | кратковременная конкуренция за SQLite (WAL); единичный случай не страшен |

Свежий процессный лог (`2026-12-08T181252.log`): `INFO` 147, `WARN` 8,
`ERROR` 1. Повторяющееся:

```text
service=kilo-sessions error=Error: attachRemoteSession: no remote connection
  attached-state heartbeat failed
service=kilo-sessions ... reason=not_connected session title report failed
service=model-cache providerID=kilo error={"kind":"schema"} model fetch error
```

`attachRemoteSession … heartbeat failed` — клиент VS Code не подключён
(старт/реконнект/закрытое окно); обычно не дефект. `model fetch error` —
провайдер `kilo` вернул неожиданную схему каталога моделей; работает кеш.

Логи расширения на этом снимке почти чистые: в основном `worktree health:
orphans=0` и `Local stats: unchanged`.

## 9. Шпаргалка

```bash
# расширение
LS=$(ls -td ~/.vscode-server/data/logs/* | head -1)
rg -n 'error|failed|worktree health' "$LS"/exthost*/output_logging_*/1-Kilo\ Agent\ Manager.log

# backend
LOG=~/.local/share/kilo/log
NEW=$(ls -t "$LOG"/20*.log | head -1)   # 20*.log — процессные, opencode.log — глобальный
rg -n '^(WARN|ERROR)' "$NEW"
rg -n 'level=(WARN|ERROR)' "$LOG/opencode.log"
rg -n 'ses_<id>' "$LOG"/*.log

# БД
python3 - <<'PY'
import sqlite3
con = sqlite3.connect("file:/home/newuser/.local/share/kilo/kilo.db?mode=ro", uri=True)
print(con.execute("select count(*) from session").fetchone())
PY
```

Поля-ключи для корреляции: `session.id` / `session_id` (`ses_*`),
`messageID` / `message_id` (`msg_*`), `part.id` / `part_id` (`prt_*`),
`callID` (`call_*`), `run` / `run_id`, `time_created` (epoch ms),
`seq` (порядок в `event`).
