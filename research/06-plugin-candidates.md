# 06. Кандидаты в плагины: исследование покрытия и приоритеты

**Дата:** 2026-12-09 · **База:** `multi_cli/plugins/*/manifests/*.yml` (51 манифест,
9 доменов), [01](01-commands-statistics.md), [01b](01b-exec-bash-git-statistics.md),
[02-competitors/](02-competitors/README.md), [05](05-rivals-code-study.md),
[doc/plan/17](../doc/plan/17-economy-hardening.md) · **Граница:** только декларативные
YAML-манифесты и rule-based стадии движка; без моделей, AST, прокси, сети
(конституция 2.1/2.2/2.8).

## 1. Метод

1. Снято текущее покрытие: 51 манифест, `match.argv_prefix` по одному на файл
   (диспетчер — самый длинный и точный префикс, `*` = любой токен).
2. Сопоставлено с измеренной частотой команд агентов (TraceLab 423 280
   исполнений; nilenso 2 920 траекторий; SWE-chat 2M tool calls).
3. Сопоставлено с покрытием конкурентов: Token-Saver (36 процессоров),
   rtk (70+ TOML-фильтров), Snip (~90 YAML-фильтров), lean-ctx (95 команд),
   agentgrep (шимы rg/git/pytest).
4. Для каждого кандидата оценены: частота × шумность вывода, наличие
   дешёвого и безопасного view, риск потери фактов, стоимость поддержки.

## 2. Текущее покрытие (51)

| Домен | Манифесты |
|---|---|
| `git` (12) | `_parent`, status, diff, log, show, add, commit, push, stash, branch, remote, blame |
| `search` (5) | grep, rg, find, ls, tree |
| `read` (5) | cat, head, tail, sed, nl |
| `test` (6) | pytest, pytest-module (`* -m pytest`), jest, jest-npx, go-test, cargo-test |
| `lint` (6) | ruff, clippy, eslint, tsc, mypy, prettier |
| `build_ops` (7) | cargo, cargo-build, npm-install, npm-i, npm-run, docker-build, curl |
| `pkg` (3) | pip-install, pip3-install, npm-ls |
| `gh` (4) | api, pr, run (`gh run list`), run-view |
| `docker` (3) | ps, logs, kubectl |

Не покрыто ни одним манифестом (проверено по `argv_prefix`): `make`, `diff`,
`jq`, `vitest`, `npm test`, `phpunit`, `unittest`, `shellcheck`, `golangci-lint`,
`phpstan`, `rubocop`, `composer`, `poetry`, `uv`, `pnpm`, `yarn`, `gradle`,
`maven`, `go build`, `terraform`, `helm`, `ansible`, `aws`, `gcloud`,
`docker compose`, `docker images`, `git reflog`, `git ls-files`, `git grep`,
`git worktree`, `git tag`, `git rev-parse`, `git config`, `git apply`,
`gh issue`, `gh pr checks`, `psql`, `sqlite3`, `journalctl`, `du`, `df`, `wc`,
`wget`, `fd`, `ag`.

## 3. Частотная база (что реально запускают агенты)

| Сигнал | Данные | Следствие |
|---|---|---|
| Shell = 56,9% вызовов (TraceLab), 73,4% в категории execute | 423 280 команд | наш слой релевантен; важна не «глубина», а покрытие частых команд |
| `echo` 18,1%; `grep` 10,1%; `sed` 9,1%; `head` 6,4%; `tail` 4,2%; `python-script` 4,2%; `rg` 3,0%; git/ls/docker/find/nl/cd/wc/cat — «голова» | TraceLab | частые команды — текстовые примитивы; многие дают мелкий вывод → плагин не нужен, нужен `min_input_length` |
| Пайплайны/цепочки ≥2 исполняемых: 49,5% (Claude 84,2%, в среднем 5,62 exe на вызов) | TraceLab | **главный структурный пробел**: составные команды почти не получают плагинов |
| Интенты: search-keyword 12–15%, read-file-range 10–16%, run-test-suite 1–10%, read-via-bash 4–7%, search-files-by-content 5,8%, view-directory 0–6%, compile-build 0,1–2,5%, install-deps 0–0,4% | nilenso | приоритет: поиск → чтение → тесты → сборка; install/cleanup — низкий |
| Упавшие shell-шаги: до ~13% шагов у GPT-5 (search-keyword failed 6,3%, read-via-bash failed 2,3%, bash-command failed 2,8%) | nilenso | **ошибки — второй по важности класс после git/тестов** |
| git: status/log 652 задач, diff 538, stash 28; `git show` 2 108 high-risk вызовов, `git log --all/--grep`, `reflog` — частые «исследовательские» | nilenso, SWE-Bench Pro | git-плагины важны, но покрытие уже широкое; добавлять точечно |
| p50 команды 0,103 c; 81,7% < 0,2 c | SWE-bench | батчинг важнее микрооптимизаций view |

## 4. Сравнение с конкурентами по покрытию

| Инструмент | Покрытие | Чего у них есть, чего нет у нас |
|---|---|---|
| Token-Saver | 36 процессоров | `terraform`, `pulumi`, `helm`, `ansible`, `aws`, `gcloud`, `jq`, `tree/find` (есть), coverage-компрессия pytest, warnings-collapse по типам |
| rtk | 70+ фильтров | `terraform-plan` (strip `Refreshing state`, `on_empty`), cap-классы, `bypass` |
| Snip | ~90 YAML | флаго-зависимый матч (`require_flags`/`exclude_flags`), `streams: [stdout, stderr]` |
| lean-ctx | 95 команд | режимы чтения (map/signatures), кэш повторов |
| agentgrep | шимы rg/git/pytest | drain-then-decide, tee-recovery, parity-гейты |

Вывод: мы отстаём не в механике (ratio-gate, critical-recovery, sidecar, dedup,
`line_ops` DSL, golden-тесты в манифесте у нас есть), а в **широте покрытия** и в
**контент-зависимых правилах** (диспетчер у нас только по `argv_prefix`).

## 5. Рекомендации: Tier A (P0 — высокая частота × шум, дешёвая реализация)

| # | Кандидат | `argv_prefix` / триггер | Функционал view | Ожидание (оценка) |
|---|---|---|---|---|
| A1 | `test/vitest` | `[vitest]`, `[npx, vitest]` | `state_machine` по `FAIL`/`⎯⎯` секциям, `remove_lines` прогресс-строк, `dedup`, `on_empty: "vitest: ok"`; сохранить summary | −70…−90% на упавших прогонах |
| A2 | `test/npm-test` | `[npm, test]`, `[npm, t]` | как `test/jest`: только упавшие блоки + summary; `handles_failure: true` | −60…−85% |
| A3 | `git/reflog` | `[git, reflog]` | `--no-pager` в `env`, `defaults: -n 30`, `line_ops.truncate_line_at`, `dedup` по sha-префиксу | −40…−70% |
| A4 | `git/ls-files` | `[git, ls-files]` | counts-first: `aggregate` по каталогу, `group_by` расширения, cap `max_files_per_dir`-подобный | −50…−80% на больших репо |
| A5 | `git/grep` | `[git, grep]` | переиспользовать `search/grep` (`group_by` `file:line:match` только при явных `-n/-H`) | −40…−70% |
| A6 | `sys/diff` | `[diff]`, `[diff, -u]`, `[git, diff, --no-index]` | переиспользовать логику `git/diff`: hunk-заголовки + изменённые строки, per-file cap с маркером, lockfile-сводка | −50…−80% |
| A7 | `lint/shellcheck` | `[shellcheck]` | группировка по коду правила (`group_by` `SC\d+`), `regex_extract` file:line, `truncate_line_at` | −50…−80% |
| A8 | `build/make` | `[make]` | `remove_lines` прогресса (`make[1]: Entering/Leaving`, `Nothing to be done`), сохранить ошибки компиляции; `handles_failure: true` | −30…−70% |
| A9 | `script/python` | `[python, -c]`, `[python3, -c]`, `[python, *.py]`, `[python3, *.py]` | `noise_lines`: `DeprecationWarning`, `ExperimentalWarning`, `ResourceWarning`; traceback-блоки (doc/plan/17 T7); `on_empty` | −30…−60% |
| A10 | `generic/shell-error` | **контентный** (см. E2), не по префиксу | нормализация `command not found`, `No such file or directory`, `Permission denied`, `syntax error near unexpected token`, `Segmentation fault`, `Killed`, `out of memory`, `Cannot find module`; `dedup ×N`; удаление дампов `--help`/usage при ошибке; sidecar всегда | −40…−70% на упавших шагах (до 13% шагов) |

## 6. Рекомендации: Tier B (P1 — средняя частота, заметный шум)

| # | Кандидат | Функционал |
|---|---|---|
| B1 | `test/phpunit` | секции `FAILURES`/`ERRORS`, `--testdox` не ломать; `handles_failure: true`; sidecar всегда |
| B2 | `test/unittest` | `[python, -m, unittest]`: `Ran N tests`, `FAILED (failures=…)`, traceback-блоки |
| B3 | `test/dotnet-test` | `Failed!`/`Passed!` summary, `Failed <name>` блоки, фильтр `Skipped` |
| B4 | `lint/golangci-lint` | группировка по правилу и файлу, `level=error` приоритет |
| B5 | `lint/phpstan` / `lint/phpcs` | `file:line:message` → `group_by` правило; `--error-format=table` → свести к строкам |
| B6 | `lint/rubocop` | `path:line:col: C: message (Rule)` → группировка по правилу |
| B7 | `lint/pylint` / `lint/flake8` | `module:line:col: CODE message` → `group_by` CODE |
| B8 | `lint/black` / `lint/isort` | `--check` → только список файлов (`--list-different`), `on_empty: "clean"` |
| B9 | `build/go-build` | `[go, build]`: прогресс-строки, ошибки компиляции в stderr (`stderr_diagnostics` уже есть в движке) |
| B10 | `build/gradle` / `build/maven` | `> Task :x`, `BUILD SUCCESSFUL/FAILED`, `[ERROR]`-блоки; `handles_failure: true` |
| B11 | `pkg/composer` / `pkg/poetry` / `pkg/uv` / `pkg/pnpm` / `pkg/yarn` | прогресс-строки, `Lock file operations`, `Installing N packages`, `added N packages`; `on_empty` |
| B12 | `docker/images` / `docker/compose` | `docker compose ps/logs/build`; `defaults: --format` запрещены (меняют вывод) — только post-обработка |
| B13 | `gh/issue` / `gh/checks` | `[gh, issue]`, `[gh, pr, checks]`: `attributes: {fields}` для `--json`; компактный список |
| B14 | `data/jq` | JSON-вывод: `json_compact`, strip `null`/пустых по `attributes`, `on_empty: "{}"` |
| B15 | `search/fd` / `search/ag` | как `search/find`/`search/rg`: counts-first, `group_by` каталог |
| B16 | `git/worktree` / `git/tag` / `git/rev-parse` / `git/config` / `git/apply` | `config --list` → `dedup`+`truncate_line_at`; `apply --check/--stat` → сводка; `rev-parse` — мелкий вывод (вероятен SKIP) |

## 7. Рекомендации: Tier C (P2 — редкие, но очень шумные; только при подтверждённой потребности)

`infra/terraform-plan` (strip `Refreshing state`/`Acquiring state lock`, `on_empty: "no changes"`, cap 80 — образец rtk), `infra/helm`, `infra/ansible-playbook`,
`cloud/aws` / `cloud/gcloud` (`--query`/`--output text` — только post-обработка),
`logs/journalctl` / `logs/dmesg` (`-f` уже в deny-списке pre), `data/psql` /
`data/sqlite3` / `data/duckdb` / `data/redis-cli` (широкие таблицы → `truncate_line_at` + cap-классы),
`data/yq` / `data/gron`, `net/wget` (прогресс), `git/merge|rebase|cherry-pick`
(confirmation-only, `on_empty`), `git/submodule`, `git/clean -n`, `sys/du`,
`sys/df`, `sys/tar -t`, `test/playwright`, `test/mocha`, `test/tox`,
`lint/biome`, `lint/oxlint`, `lint/stylelint`, `lint/markdownlint`, `lint/hadolint`.

## 8. Что НЕ добавлять

- Плагины для команд с мелким выводом (`wc`, `stat`, `file`, `pwd`, `echo`,
  `rev-parse`, `which`, `printenv`): view не окупается — правильное решение
  `min_input_length` (doc/plan/17 T2), а не манифест.
- Плагины, требующие моделей, AST/tree-sitter, эмбеддингов, прокси, сети,
  драйверов БД (конституция 2.1/2.8).
- Redaction/маскирование секретов (2.6): `protected`/`redacts_secrets` — только
  отказ от lossy-стадий.
- Перезапись семантики команды: `inject/defaults/env` — только консервативные
  дефолты с отчётом `cmd` vs `cmd_executed` (2.2); для state-changing команд
  (`git commit/push`, `terraform apply`, `docker compose up`) — только
  confirmation-only view.
- Дубли существующего покрытия под другим именем (проверять реестр
  `tests/ratchet_known_plugins.json`).

## 9. Функционал движка, без которого плагины не дают эффекта

| # | Задача | Почему нужна плагинам |
|---|---|---|
| E1 | **CR/progress-коллапс** в `_generic.py` | сейчас generic умеет только `ansi_strip` → `noise_filter` (построчный regex) → `json_compact` → `preview`. Строки прогресса с `\r` не схлопываются и ломают построчные операции; прогресс-паттерны (`Counting objects`, `Receiving objects`, `Resolving deltas`, `Transmitting`, `npm WARN`, `added N packages`) раздувают view (tokenslim §8) |
| E2 | **Контентный теггер вида вывода** (`kind ∈ {log, error, diff, json, table, progress}`) | диспетчер работает только по `argv_prefix`; A10 и часть B/C (ошибки, таблицы, diff) контент-зависимы (paritok `tagger`, headroom `ContentRouter`, research/05 §9 #28) |
| E3 | **Осведомлённость о пайплайнах** | 49,5% вызовов — цепочки; pre-rewrite для них запрещён (2.2), поэтому нужен справочный `hint` (не директива, 4.10–4.18) о том, что позиции можно разделить на отдельные `--cmd` батча, где каждая получит свой плагин, статус и spill |
| E4 | **Обработка упавших шагов** | до 13% шагов — упавшие shell-команды; гарантировать sidecar + нормализацию типовых ошибок (A10) |
| E5 | **Ограничение ширины матчей** в поиске | research/01 §B.2: `--max-columns`-подобный cap для минифицированных файлов; сейчас длинные строки режутся только `truncate_line` |
| E6 | **cap-классы, scoring, traceback state machine, потолок «view ≤ raw»** | doc/plan/17 T1, T2, T5, T6, T7 — без них новые плагины будут давать отрицательную экономию (как `lint/tsc` −355% в benchmark/16-ratchet-inventory.md) |

## 10. [УСТАРЕЛО] Правила приёмки каждого нового плагина (эпоха YAML-манифестов)

> **Раздел недействующий (исторический).** YAML-манифесты, `generate_builtin_snapshot.py` и `builtin_data.json` демонтированы конституцией ред. 2.5. Действующие правила приёмки — `doc/constitution.md` §6.1/§6.8/§6.17–6.26 (Python-класс в `plugin.py`, внешний golden `tests/golden/manifests/<domain>__<name>.json` с `expect_answer`/`expect_verdict`, ratchet, `answers`).

1. Только YAML-манифест в `multi_cli/plugins/<domain>/manifests/*.yml`; логика —
   декларативно (`line_ops`, `state_machine`, `chain`, `on_empty`, `attributes`,
   `preview_*`, `min_input_length`, `ratio_gate`, `recover_critical_lines`,
   `noise_lines`, `handles_failure`, `view.format`, `hint`) — конституция 6.1.
2. `tests:` в манифесте — минимум один golden-кейс (input → expected), без
   хардкода моков (rtk, tokenslim).
3. Ratchet-сэмпл `tests/samples/<name>/{input.txt,baseline.json}` с
   `expect_view`, `max_view_bytes`, `must_contain`, `must_not_contain`,
   `check_fact_recall`; экономия ≥20% либо обоснованный `SKIP`
   (`scripts/audit_ratchet.py`, doc/plan/17 T10).
4. Детерминизм и идемпотентность (6.4); никаких timestamp/рандома в view.
5. Fail-open: любая ошибка плагина → raw + `failed_fail_open` (6.9).
6. Pre-rewrite — только консервативные дефолты; deny-классы (streaming,
   интерактив, `sudo`, env-префиксы, shell-операторы, рекурсия, state-changing)
   остаются запрещёнными (6.6).
7. Реестр `tests/ratchet_known_plugins.json`, каталог
   `doc/state/06-plugin-catalog.md`, счётчик манифестов в
   `doc/state/verify_docs.py` (сейчас жёстко 51), пересборка снапшота
   `python scripts/generate_builtin_snapshot.py` (манифесты входят в
   `multi_cli/builtin_data.json`).
8. Документация: `doc/state/05-plugin-engine.md`, `doc/state/11-data-formats.md`
   (новые элементы `processing.applied`), `README.md`, `start.mdc`,
   `CHANGELOG.md`, версия (5.2).
9. Замер эффекта — только через `multi-bench`/`scripts/bench_representative.py`
   (doc/plan/17 T10); в отчёте помечать класс доказательства (first-party /
   independent / research) и не обещать процент счёта.

## 11. Рекомендуемый порядок

1. Сначала движок: E1, E2, E6 (doc/plan/17 T1/T2/T5–T7) — иначе новые плагины
   повторят отрицательную экономию.
2. Tier A целиком (A1–A10) одной поставкой: все домены сразу получают
   единообразный `handles_failure`/sidecar/on_empty.
3. Tier B — по подтверждённой частоте в целевых репозиториях (сначала
   `scripts/audit_commands.py` / `benchmark/audits/10-command-audit.md`).
4. Tier C — только при появлении сэмплов и запроса.

## 12. Ограничения исследования

- Частоты — агрегированные датасеты по Claude Code/Codex/SWE-agent; в конкретном
  проекте распределение может отличаться (например, PHP-стек → `phpunit`,
  `phpstan`, `composer`; Go-стек → `golangci-lint`, `go build`).
- Оценки экономии в таблицах — **оценки**, не замеры; проверяются ratchet-сэмплом
  и `multi-bench`.
- Покрытие конкурентов взято из карточек `research/02-competitors/*` и разбора
  кода `research/05`; часть репозиториев переехала/удалена (см. research/05 §0).
