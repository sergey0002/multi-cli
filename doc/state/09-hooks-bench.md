# 09. Хуки агентов и бенчмарк

Домен: `multi_cli/hooks.py`, `multi_cli/agent_init.py`, `multi_cli/bench.py`,
`multi_cli/bench_ab.py`, `multi_cli/bench_validation.py`, скрипты
`hooks/claude-pre.sh`, `hooks/claude-post.sh`, `scripts/*`.

## 1. Хуки (`hooks.py`)

Opt-in интеграция с агентами через PreToolUse/PostToolUse. По умолчанию — no-op.

- `enabled()` (`hooks.py:14`): истинно, если `MULTI_CLI_HOOKS` (без учёта регистра)
  ∈ `{"1","on","true"}`. Иначе хуки ничего не делают и возвращают 0.
- `allowed(cmd)` (`hooks.py:18`): allowlist = «есть Python-плагин»
  (`_pyplugin.match` по нормализованным токенам); запрещена рекурсия
  (`multi-exec`/`multi-search` в строке); ошибка матчинга — fail-open (`False`).
- `_extract_cmd(data)` (`hooks.py:32`): `data.tool_input.command` или
  `data.tool_input.cmd` (str), иначе `""`.
- `pre()` (`hooks.py:42`): читает stdin JSON; при наличии команды логирует
  deny-причину rewrite (`errlog` kind `pre_deny`) и пишет метрику `kind=hook`
  с `event=pre` и `deny_reason`. Всегда rc 0; ошибки подавляются.
- `post()` (`hooks.py:67`): обрабатывает **уже полученный** `tool_response`, не
  исполняя команду повторно:
  - `response` str → `out=response, err="", exit=None`;
  - dict → `stdout/stderr` (str) и `exitCode`/`exit_code` (int или None); иначе 0.
  - Создаёт `hook-<uuid>` row, спилит stdout/stderr, вызывает `plugins.process`,
    печатает JSON-сводку `{hook,id,cmd,status,exit,plugin,applied,view,errors,groups,hint}`
    (+`filter_error/sidecar_error/source_error` при наличии). В compact-режиме
    (`rowview.compact_enabled`) сводка не публикует `plugin` и `applied`; в
    `--row full` / `MULTI_CLI_ROW=full` — публикует. После публикации пишет
    метрику `kind=hook` с `event=post` (`bytes_baseline` = stdout+stderr,
    `bytes_emitted` = байты сводки). Ошибки — fail-open в errlog, всегда rc 0.
- Идентичность сессии для метрик берётся из payload хука
  (`session_id`/`sessionId`/`conversation_id`) через `multi_cli.session.detect`.
- `main(argv)`: `pre`/`post`; иначе Usage и rc 2.
- Константа `HOOK_TIMEOUT = 5` (`hooks.py:11`) объявлена как заявленный бюджет
  хука (в текущем коде не используется в логике).

Обёртки:

- `hooks/claude-pre.sh` → `exec python3 -m multi_cli.hooks pre`.
- `hooks/claude-post.sh` → `exec python3 -m multi_cli.hooks post`.

### 1.1 Установка хуков: `multi-cli init` (`agent_init.py`)

Консольный скрипт `multi-cli` (`pyproject.toml`, `multi_cli.agent_init:main_entry`),
подкоманда `init`:

```
multi-cli init --agent claude [--project] [--settings PATH] [--remove] [--dry-run]
```

- Поддерживается агент `claude` (Claude Code): в `settings.json` в
  `hooks.PreToolUse` / `hooks.PostToolUse` добавляются матчеры `Bash` с командой
  `env MULTI_CLI_HOOKS=1 PYTHONPATH=<корень> <python> -m multi_cli.hooks pre|post`.
- Путь: `--settings PATH`; `--project` → `.claude/settings.json` в cwd; иначе
  `$CLAUDE_CONFIG_DIR/settings.json` или `~/.claude/settings.json`.
- Merge (`_merge`): чужие ключи и hooks сохраняются; существующая команда
  multi-cli обновляется на месте, дубль не добавляется (идемпотентность);
  `--remove` удаляет только записи с `multi_cli.hooks`, пустые матчеры/секции
  подчищаются; `--dry-run` печатает итоговый JSON без записи.
- Запись атомарна (`tmp` + `os.replace`); существующий файл сохраняет права,
  новый создаётся с `0600`. Ошибки JSON/схемы/ввода-вывода → сообщение в stderr
  и rc 1; неизвестный агент или отсутствие подкоманды → rc 2.
- Тесты: `tests/test_agent_init.py` (пути, merge/remove, dry-run, ошибки, права).

## 2. Бенчмарк (`bench.py`, `bench_ab.py`, `bench_validation.py`)

### 2.1 Формат задач

JSON-массив объектов `{"id", "cmd", "must_preserve"?, "expected_exit"?}`
(`bench.py:1-10`). `bench_validation.validate_tasks` (`bench_validation.py:4`)
проверяет до запуска любой команды:

- `tasks` — непустой массив; каждая задача — объект;
- `cmd` — непустая строка;
- `id` — уникальная непустая строка;
- `expected_exit` — целое 0..255 (по умолчанию 0);
- `must_preserve` — массив непустых (не только пробелы) строк.

### 2.2 `run_tasks(tasks, cfg)` (`bench.py:19`)

- Дедуп принудительно выключен (`dedup.enabled=False`).
- Каждая задача исполняется `_run_cmd("bench-<run>-<i>", cmd, cfg)` (уникальный
  spill-id, чтобы не затирать пользовательские результаты).
- Каналы: `stdout`, `stderr` (`bench_ab._channel`), presented view
  (`_presented`), факты проверяются в пределах одного канала (`_fact_channels`).
- `ok` = все `must_preserve` найдены и `expected_exit` (или `status=="ok"`) и
  `raw_integrity`/`view_integrity`.
- Возвращает `{tasks, passed, tokens_raw, tokens_used, tokens_saved,
  cost_per_success (tokens_used/passed или null), results[]}`.

### 2.3 CLI `bench.main` (`bench.py:76`)

```
multi-bench tasks.json [--baseline base.json]
multi-bench tasks.json --ab [--runs N]
```

- Флаги разбираются вручную; дубли флагов — ошибка.
- `--runs` требует `--ab`, диапазон 1..100; `--ab` несовместим с `--baseline`.
- Baseline: `cost_per_success` должен быть конечным и ≥ 0; в отчёт добавляется
  `baseline_cost_per_success` и `delta_pct`.
- Валидация задач — до запуска команд.
- Каждый запуск оставляет метрику `kind=bench` (`mode=tasks|ab`, `tasks`, `runs`,
  `trials`, `passed`, `tool_calls`, `tokens_raw`, `tokens_used`, `bytes_baseline`,
  `bytes_emitted`) — пишется после публикации отчёта.
- rc: `0` — `passed == tasks` (в A/B — `passed == trials`); `1` — есть провалы;
  `2` — ошибка ввода.

### 2.4 A/B (`bench_ab.run_ab`, `bench_ab.py:55`)

- Каждая задача выполняется дважды на прогон: raw (`_raw=True`) и processed.
- Гейты: `raw_integrity`, `view_integrity`, `exit_parity`, `stdout_parity`,
  `stderr_parity`, `stderr_visible`, `truncation_marker`, `large_savings`
  (при `raw_tokens ≥ large_tokens` (1000) требуется `used ≤ raw*0.4`).
- `parity_details` при расхождении содержит только размеры и позицию первого
  отличия (без текста).
- Отчёт: `{tasks, runs, trials, passed, raw_passed, tool_calls, reruns,
  tokens_raw, tokens_with, raw_success_rate, success_rate,
  raw_cost_per_success, cost_per_success, large_tokens_threshold, results, note}`.
- Это **не песочница**: недетерминизм/побочные эффекты команд могут провалить
  parity.

### 2.5 Валидаторы A/B

`run_ab` проверяет `runs` (1..100) и `large_tokens` (неотрицательное целое)
до запуска (`bench_ab.py:53-58`).

## 3. Скрипты (`scripts/`)

| Скрипт | Назначение |
|--------|-----------|
| `bench_public.py` | детерминированный байтовый бенчмарк golden-корпуса (64 плагина, raw/view/head-tail baseline); `--update`/`--check` для `benchmark/18-public-benchmark.{md,json}` |
| `gen_plugin_assortment.py` | синхронизация `research/plugin-assortment.json` с плагинами и golden (`--update`/`--check`) |
| `bench_representative.py` | opt-in offline paired-бенч в одноразовом git-репозитории; пишет `benchmark/15-benchmark-report.json` или (с `--diagnose-pytest-parity`) `benchmark/15-benchmark-diagnostic-pytest.json` |
| `benchmark_diagnostics.py` | классификатор различий stdout pytest (`pytest_duration_only`/`other_difference`/`unverifiable`), не меняет строгий parity |
| `audit_commands.py` | расширенный offline-аудит CLI (без сети, изменения в tmp) |
| `audit_deep.py` | аудит граничных значений, каналов, плагинов |
| `audit_grep_matrix.py` | дифференциальная проверка комбинаций grep-флагов на rg/grep |
| `audit_integrations.py` | локальные Rust/Go/kubectl и опциональные read-only GitHub-запросы (`--github`) |
| `audit_ratchet.py` | инвентаризация покрытия ratchet-фикстур (не доказывает качество) |
| `audit_availability.py` | проверка предпосылок инструментов (например, локальный Jest) |
| `smoke_reference.py` | последовательный subprocess smoke справочника `13-reference-cases.md` |

Скрипты аудита/смоука не входят в рантайм пакета; они опираются на публичные
модули (`multi_cli.*`). `bench_representative.py` импортирует
`multi_cli.bench_ab`, `multi_cli.config`.

## Как проверить по коду

```bash
# хуки выключены по умолчанию → rc 0 без вывода
printf '{}' | python3 -m multi_cli.hooks post ; echo "rc=$?"
# предпросмотр установки хуков в settings.json (ничего не пишет)
python3 -m multi_cli.agent_init init --dry-run
# публичный бенчмарк golden-корпуса
python3 scripts/bench_public.py --check
# бенч на примере
python3 -m multi_cli.bench benchmark/bench-tasks-sample.json | python3 -c "import sys,json;print(json.load(sys.stdin)['tasks'])"
# A/B
python3 -m multi_cli.bench benchmark/bench-tasks-sample.json --ab --runs 1 | python3 -c "import sys,json;print(json.load(sys.stdin)['trials'])"

grep -n "def enabled\|def allowed\|def pre\|def post\|def main" multi_cli/hooks.py
grep -n "def run_tasks\|def main" multi_cli/bench.py
grep -n "def run_ab" multi_cli/bench_ab.py
```