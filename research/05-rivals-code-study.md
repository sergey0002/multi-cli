# 05. Разбор кода конкурентов: что берём в multi-cli

Изучены **установленные пакеты и исходники** 8 конкурентов (декабрь 2026). Цель — вытащить лучшие решения и вплести в план (`doc/plan/`). Окружение: `.venv-rivals/` (PyPI + git), исходники: `references/rivals/{rtk,agentgrep,headroom,tokenslim}/` (клоны вне репозитория, в `.gitignore`; карта — `research/02-competitors/SOURCES.md`).

> **Дополнение:** проведён и второй, расширенный проход — **20 репозиториев** в `references/rivals/`; результаты вплетены в **каждую карточку** `research/02-competitors/` (раздел «Кодовый разбор»: token-saver, rtk, headroom, paritok, tokenslim, sqz, snip, trimhook, context-mode, lean-ctx, tamp, aider, SWE-agent, repomix, llmlingua, serena, codex, gemini-cli, opencode, claude-code) + **новые карточки** [agentgrep.md](02-competitors/agentgrep.md) и [code-context-engine.md](02-competitors/code-context-engine.md).

## 0. Установка: что реально встало (важно для ссылок research/02)

| Конкурент | Откуда ставился | Статус | Примечание |
|---|---|---|---|
| **token-saver 3.0.1** | `pip git+github.com/ppgranger/token-saver` | ✅ установлен | в research/02 был указан `Winterrx/token-saver` — **репо переехало**; модуль ставится как `src/` (плохой packaging — не повторять!) |
| **rtk** | исходники `github.com/rtk-ai/rtk` (Rust, cargo) | ✅ клон `.rivals-src/rtk` | `winterrx/rtk` удалён → **rtk-ai/rtk**; PyPI `RTk` — другой пакет (GPIO), НЕ наш конкурент |
| **headroom** | исходники `github.com/headroomlabs-ai/headroom` (Rust+pyo3) | ✅ клон `.rivals-src/headroom` | `computalis/headroom` → **headroomlabs-ai**; PyPI `headroom` — другой пакет; сборка требует cargo/maturin |
| **agentgrep** | `github.com/winterrx/agentgrep` (Rust, нет pyproject) | ✅ клон `.rivals-src/agentgrep` | не ставится как pip — только исходники |
| **paritok 1.3.16** | PyPI | ✅ установлен | тот же проект (paritok.com) |
| **tokenslim 0.5.1** | PyPI (Rust pyo3-wheel) + исходники `nuoyazhizhou/tokenslim` | ✅ установлен + клон | `Paritok/token-slim` удалён → **nuoyazhizhou/tokenslim** |
| **sqz** | PyPI `sqz` = `ojuschugh1/sqz` + клон `references/rivals/sqz` | ✅ установлен + клон | не pip-обёртка: доставляет Rust-движок `sqz_engine/src` (104 `.rs`), MCP-сервер, пресеты (см. §7); `DanielSaric/sqz` из research **удалён с GitHub** |
| **computalis/computalis** | — | ❌ репо удалено | уцелел как headroomlabs-ai/headroom |

> Побочный продукт: research/02-ссылки частично устарели (релоцы выше).

---

## 1. token-saver (ppgranger) — ближайший конкурент, Python

**6 134 строк ядра + 36 процессоров** (`src/processors/*.py`). Архитектура: priority-роутинг → первый совпавший процессор → generic-очистка вторым проходом.

### 1.1. Механизмы, которые БЕРЁМ

**① `handles_failure` — отказ специализированного процессора на упавшей команде** (`engine._select`):
```python
failed = exit_code is not None and exit_code != 0
if failed and not processor.handles_failure and processor is not self._generic:
    return self._generic   # упавшая команда → только generic-транкация с маркером
```
Смысл: ошибка живёт в «незнакомой» форме вывода; суммирующий процессор молча потерял бы причину падения. Специализация разрешена только тем, кто *для этого* и существует (тесты/линтеры/компиляторы) — их claim проверяет тест `TestFailureHandling`.
→ **в plan:** поле манифеста `handles_failure: true|false` (дефолт false); failed + не-declared → generic-safe view.

**② `critical.py` — ОДНО определение «строку нельзя молча выбросить»** (shared safety net для всех 36):
```python
_CRITICAL_CI = re.compile(r"\b(error|errors|failed|failure|fatal|panic|traceback|assert|denied|refused|timeout|timed)\b"
                          r"|^\s*(FAIL|ERR)\b" r"|\[(ERROR|FATAL|CRITICAL)\]" r"|\b\w+Error\b" r"|\b\w+Exception\b", re.I)
_CRITICAL_CS = re.compile(r"^\s*E\b" r"|\b(E[A-Z]{3,}|SIG[A-Z]{3,})\b")  # ENOENT, SIGKILL — без IGNORECASE
```
История бага в комментарии: один `IGNORECASE`-паттерн ловил «Extracting/Emitted» и забивал cap, вытесняя реальные ошибки → паттерн разбит на CI/CS, anchored на whole words.
Плюс **`_recover_critical`**: после сжатия engine ищет critical-строки оригинала, отсутствующие в view, и **дописывает их хвостом** с пометкой:
```
[token-saver] 3 error line(s) recovered (12 more omitted)
```
Cap — `recover_critical_lines` (default 20). Процессоры с `handles_failure=True` от recovery exempt (их группировка и есть ценность).
→ **в plan:** модуль `plugins/critical.py` — один регексп на все плагины; ratchet-тест каждого плагина обязан проверять «ни одна critical-строка не потеряна»; engine дописывает recovered-хвост (гейт ≤ cap).

**③ `redacted_secrets` — исключение из ratio-gate:** если процессор режет секреты, откат «вернуть оригинал» = показать секрет → результат НИКОГДА не откатывается. Подробно: `last_event["redacted"]` запрещает любому позднему fallback'у реанимировать оригинал.
→ **в plan:** манифест `redacts_secrets: true` → ratio-gate и fail-open НЕ возвращают сырой вывод (только сжатый).

**④ Cap-классы и generic вторым проходом:**
- после специализированного процессора всегда `generic.clean()` (ANSI, пустые строки) — но **без транкации**;
- `min_input_length` — короткое не трогаем;
- `chain_to: [имя]` + `max_chain_depth` + visited-set (например git→diffstat);
- `wants_exit_code` — процессор может запросить exit как tie-breaker, когда маркеров в тексте нет;
- no-op = честный результат: `compressed == output` → «процессор сознательно не сжал», не считается ошибкой.
→ **в plan:** все эти поля в YAML-манифест (см. formats §3).

**⑤ Diff-фильтры git:**
```python
_LOCK_FILES = {package-lock.json, yarn.lock, pnpm-lock.yaml, poetry.lock, Pipfile.lock,
               Cargo.lock, composer.lock, Gemfile.lock, ...}
# lockfile-дифф → сводка "diff --git a/pkg-lock.json\n  (lockfile changed, 14122 lines)"
# адаптивный контекст: diff < 200 строк → max_context = min(cfg, 1)
# stat-only и name-only детектятся и по команде, и по форме вывода
```
→ **в plan (02):** lockfile-свотчи + adaptive context.

**⑥ Политика оборачиваемости команд (`command_policy.py`, 547 строк)** — для rewrite-фазы:
- никогда не оборачивать: streaming (`tail -f`, `--watch`, `journalctl -f`, `docker logs -f`, `docker stats` без `--no-stream`, `compose up` без `-d`), интерактив (`vim/ssh -t/python -i`), незакешированные пайпы `|`, `sudo`, `env VAR=`, process substitution `<(`, многострочные команды, собственный wrapper (recursion guard);
- strip path-prefix (`/usr/bin/git` → `git`, `.venv/bin/pytest` → `pytest`);
- `explain_decision()` — машиночитаемое «почему не сжал» для диагностики.
→ **в plan (01 pre):** denylist rewrite-фазы + нормализация префиксов + `applied: [reason]`.

**⑦ Quality-контракт `evaluation.QualityPolicy`:** `max_tokens` + `min_savings_percent` + **`must_preserve: tuple[str,...]`** — литералы, обязаны пережить сжатие; политика *репортит*, но не режет.
→ **в plan (multi-bench):** каждая bench-задача несёт `must_preserve`-факты; fact-recall = их проверка.

**⑧ Метрики без содержимого:** `last_event` хранит только имена/длины/флаги; `diagnostics()` — опциональные снапшоты «повторный прогон» (delta между запусками).
→ **в plan:** `_metrics.jsonl` — только metadata (подтверждено); опционально lint/test delta «было N ошибок → стало M» в `--gain`.

### 1.2. Их фильтры (что уже покрыто планом)
`git.py` (12 подкоманд: status-группировка по каталогам, diff, name-list, diffstat, log, show, push-transfer, branch, stash, reflog, remote, blame), `test_output.py` (pytest-секции FAILURES/warnings-summary, `_truncate_traceback`, coverage-компрессия, warnings collapse by type, 9 раннеров), `lint_output.py`, `gh.py`, `docker/kubectl/terraform/helm/jq...`. Сжатие pytest: PASS → счётчик, FAIL → диагностика, warnings → по типам, platform/rootdir-строки выкидываются.

---

## 2. rtk (rtk-ai, Rust) — «три обещания» и TOML-фильтры

**Три обещания** (дословно): *Never blocks* (фильтр упал → сырой вывод, exit passthrough), *Never worse* (никогда не напечатать больше, чем команда), *Nothing hidden* (срезанное говорит, где полное; `rtk bypass` — несжатый прогон, но в статистике `rtk gain`). Фильтр допускается к релизу, если **срезает ≥20%**.

### 2.1. Что БЕРЁМ

**① TOML-фильтры со встроенными golden-тестами** (`src/filters/*.toml`, 70+ штук) — главный образец декларативного плагина:
```toml
[filters.terraform-plan]
description = "Compact Terraform plan output"
match_command = "^terraform\\s+plan(\\s|$|[;|&()<>])"
strip_ansi = true
strip_lines_matching = ["^Refreshing state", "^\\s*#.*unchanged", "^\\s*$",
                        "^Acquiring state lock", "^Releasing state lock"]
max_lines = 80
on_empty = "terraform plan: no changes detected"

[[tests.terraform-plan]]          # ← golden-тесты ВНУТРИ фильтра
name = "strips Refreshing state lines"
input = """...raw output..."""
expected = """...compact output..."""
```
Опции: `match_command`, `strip_lines_matching`, `max_lines`, `truncate_lines_at`, `on_empty`, `strip_ansi`; тесты `input/expected` гоняются общим харнессом.
→ **в plan (formats §3):** YAML-манифест получает **line-операции** (`strip_lines_matching`, `max_lines`, `truncate_line_at`, `on_empty`) и секцию `tests:` (input/expected) — ровно наш golden ratchet, но переносимый вместе с плагином.

**② Cap-классы** (`core/truncate.rs`) — единые лимиты по типам сигналов:
```rust
CAP_ERRORS: 20      // ошибки — самые actionable
CAP_WARNINGS: 10
CAP_LIST: 20        // плоские списки
CAP_INVENTORY: 50   // исчерпывающие инвентари (pip list, docker images)
reduced(cap, by)    // underflow-safe уменьшение капа
```
→ **в plan (01):** `max_output` заменяется/дополняется cap-классами в конфиге (errors/warnings/list/inventory).

**③ `rtk bypass <cmd>`** — per-command исключение из сжатия, но с трекингом в gain (видно, что сжатие обошло).
→ **в plan:** `multi-exec --raw "cmd"` (или суффикс) — оригинал + запись в `_metrics` с `bypassed: true`.

**④ «Каждый фильтр режет ≥20%» как release-gate** — тот же наш ratchet, но порог входа для *каждого нового* фильтра.
→ **в plan (01 ratchet):** новый плагин без фактического ≥20% на своих фикстурах не мерджится.

**⑤ Прочее из README/структуры:** `rtk gain` (метрики сбережений — наш `--gain`), retriever/recall (полный вывод по запросу — наш `--expand` + spill), tee-файлы (spill), discover/ (обёртки-шells для хуков), pipeline как набор построчных включателей (наш `plugins.enabled`).

---

## 3. headroom (headroomlabs-ai, Rust) — политики, детерминизм, scoring

**Пайплайн:** `CacheAligner → ContentRouter → {SmartCrusher(JSON) | CodeCompressor(AST) | Kompress(text)}` + CCR (хранилище оригиналов с retrieval `headroom_retrieve`).

### 3.1. Что БЕРЁМ

**① Log/build-компрессор** (`transforms/log_compressor.rs`) — их основной «тесты/сборки» обработчик, пайплайн из 6 шагов:
1. детект формата (pytest/npm/cargo/jest/make/generic);
2. поклассовая классификация строк: уровень (ERROR/FAIL/WARN/INFO/DEBUG/TRACE) + членство в stack-trace + членство в summary;
3. **скоринг**: level base + stack boost + summary boost;
4. **адаптивный бюджет** строк (`adaptive_sizer.compute_optimal_k`);
5. выборка по категориям: ошибки (first/last/top), fails, warnings (дедуп), stack traces, summaries + **контекстное окно вокруг каждого выбранного** + итоговый cap;
6. CCR-сохранение оригинала при ratio < 0.5.

Их же задокументированные фиксы — готовые ловушки для нас:
- **state machine traceback**: Python-версия обрывалась на первой blank-строке и теряла chained exceptions (между cause-группами пустые строки) → конец только по нетаб-непустой строке **после ≥1 кадра**; у JS — по строке без `at ` после последнего `at`-кадра;
- **консервативный дедуп**: нормализовать только *trailing variable region* (после `:`/`=`), сохранять message prefix — иначе segfault по разным адресам схлопывается в одну строку;
- «громкие» ошибки хранилища (не молча глотать).
→ **в plan (04/05):** scoring + adaptive budget + context window вместо «сначала ошибки потом лимит»; traceback-state machine; консервативный дедуп; CCR = наш spill.

**② `CacheAligner` — стабильность prefix:** не мутировать стабильный префикс промпта (иначе рушится KV-cache). Побочный урок для нас: **view обязан быть детерминированным** (стабильный порядок, без timestamp/рандома) — тогда повторный вызов даёт идентичный view → prefix-cache агента не мигает, golden-тесты стабильны.
→ **в plan (01):** требование детерминизма плагинов в DoD.

**③ `compression_policy.rs` — единый policy-struct:** все пороги/флаги в одной структуре, call sites только читают; pure-функция `for_mode()` покрывается property-тестами.
→ подтверждает наш `load_settings` (deep-merge в одном месте) — зафиксировать как правило: **никаких порогов, размазанных по коду**.

**④ `tag_protector`, `safety.rs`, `unidiff_detector`** — защита спец-тегов и детект диффов до обработки.
→ generic не должен резать внутри XML/JSON-строк (у нас json_compact отдельно; для generic: не трогать строки в кавычках... осторожно — оставим как «не ломать структурированные блоки» в требованиях).

**⑤ Интеграции:** `headroom wrap claude`, `proxy`, `dashboard`, `doctor` (health-check), learn (telemetry) — соответственно наши: хуки + `--gain` + `multi-doctor` (опционально).

---

## 4. agentgrep (winterrx, Rust) — консервативный прокси-раннер

Их «Safety guarantees in V1» — почти дословно наш DoD, что подтверждает курс:
- сохраняет exit codes, stderr, errors, пути, номера строк, точные совпавшие строки, **явные уведомления об обрезке**; не сжимает мутации git;
- **conservative streaming runner**: сначала ДОСТАЁТ сырой stdout/stderr/exit, потом решает, безопасно ли сжимать; лимит capture объявлен; `--raw` точен;
- parser tiers: сначала high-confidence семейства, **отказ от небезопасных shell-форм**, fallback на настоящий инструмент;
- малый вывод — точный; большой — только при наличии консервативного рендерера;
- **tee-recovery**: полный сырой stdout кладётся в `~/.agentgrep/tee/<project>/` для обрезанного вывода, stderr — byte-for-byte (наш spill + хранение stderr);
- trace/gain пишут **метаданные команд без содержимого вывода** (privacy).

Бенч-гейты: raw exactness, exit-code parity, stderr parity, truncation visibility, **≥60% token savings** для «достаточно большого» вывода.
`git_compact.rs`: status → porcelain-группировка (`push_status_group`), log → compact, **`compact_patch`** (hunk-based), `truncate_chars` по ширине.
→ **в plan:** «drain-then-decide» = наш порядок (сначала subprocess, потом view); parity-гейты в multi-bench (exit/stderr parity — уже в DoD); 60% порог на больших — уточнение к нашим ratchet-порогам.

---

## 5. paritok (Python, LLM-прокси) — подтверждение rule-based курса

Не наш класс (они сжимают историю промпта через Ollama-модель), но их **пайплайн до/после модели** полезен:
1. **`[REF:id]` already-compressed check** — не сжимать дважды; пометка ссылается на хранилище;
2. token-threshold gating (min/max);
3. **SHA256 cache dedup** — полное дублирование сегмента → один раз;
4. вызов модели;
5. **`refusal_threshold` / effectiveness check** — неэффективное сжатие откатывается (это и есть ratio-gate — независимо изобретённое подтверждение);
6. **shadow storage** — оригинал всегда лежит рядом ([REF] ведёт к нему) = наш spill+based_on.

**`tool_topk`**: frozen top-8 на сессию (KV-friendly), adaptive drop/stub, **recovery when agent жалуется на отсутствующий инструмент** — идея «восстановления по сигналу пользователя» (для нас отложена: hooks могут re-inject при жалобе агента).
**`tagger.classify_kind_from_content`** + свой system-prompt per kind → content-kind классификация для generic-плагина (log vs file vs json) — наш `content-based` generic может классифицировать и выбирать правила.
→ **в plan (06 dedup):** sha256-dedup уже в плане — параллель с paritok подтверждает; добавить «already-processed marker» (view уже существует по based_on → переиспользовать, не пересчитывать).

---

## 6. tokenslim (Rust, rule-based) — их «законы сжатия» (COMPRESSION.md)

Дословно переложимые правила (перевод):
1. **Anchor Guard:** первая строка-команда (`git log`, `svn status`) — священный якорь; фильтровать/обрезать её ЗАПРЕЩЕНО; она — координата намерения LLM.
2. **Единая таблица символов статусов** — только каноничные `M A D R C ? U T I`, префиксы `*`(active) `!`(error) `->`(flow); **запрещено выдумывать свои символы**.
3. **Redaction-плейсхолдеры**: `[SEC]`, `[LLMKEY]`, `[AWSKEY]`, `[GHTOK]`, `[BEARER]`, `[JWT]`, `[DBCRED]`, `[PK]`, `[UR]`(user rules) — **короткие, необратимые, без обратной карты**; при ≥3 — легенда `[legend] [UR]=... (irreversible)`; user-rules в `.tokenslim-redact.toml` + allowlist.
4. **Path dictionary + ROI:** пути → `$Pn` + словарь в шапке `[paths] $Pn=prefix` (parent-prefix aliasing); **`prefer_non_expanding(raw, compacted)`** — compact никогда не больше raw.
5. **Time normalization:** убрать weekday/month/microseconds/tz → `YYYY-MM-DD HH:MM:SS`; относительные времени не трогать.
6. **Anti-Amnesia:** не терять commit message (склеить в одну строку), **абсолютно не глотать error/fatal**, плющить многострочные записи в одну строку; label-теги (`CH:`/`CM:`) — опция, при росте откат к oneline.
7. **Короткий уникальный hash:** 10–12 символов, при коллизии +2 (12→14→16); полный 40 — только для audit/replay.
8. **Ноль шума:** перехват прогресса (`Counting objects`, `Receiving objects:`, `Resolving deltas:`, `Transmitting...`), сжатие `{2,}` пробелов, дедуп `---/+++`, единый префикс diff-хедера `DIFF://path`.
9. **Пустое состояние не должно быть двусмысленным:** если после чистки остался только якорь → явный `ST:[CLEAN]` (= наш `on_empty`).
10. **Diff anti-explosion:** `Binary files differ` пропуск, per-file cap `MAX_DIFF_LINES=100` + `<TRUNCATED>`.
11. **Email → `@prefix`:** `alice.chen@domain.com` → `@alice.chen` (автор в git-log).
12. **Тестовые железные правила:** без хардкода моков — `samples/<plugin>/*.log`; **≥1 sample-case на каждый parser**; общие test-utils не дублировать; регресс-стена.
→ **в plan:** всё это — в formats §3 (манифест) и 01/02/04 (правила плагинов); fixtures-структура `samples/<plugin>/` — в ratchet-харнесс.

---

## 7. sqz

- `DanielSaric/sqz` (из research/02) — **удалён**, код недоступен.
- PyPI `sqz` (ojuschugh1/sqz) — **не** «pip-обёртка»: в клоне `references/rivals/sqz` полноценный Rust-движок `sqz_engine/src` (104 `.rs`), MCP-сервер `sqz-mcp/`, пресеты `presets/`. PyPI-пакет лишь доставляет тот же бинарь. Разобрать заново: дедуп-референсы, safe-mode, `expand`.

## 8. llmlingua — не ставился

Требует torch/модели — вне класса zero-deps rule-based; выводы из research/02 (GPT-2 small, 60-80%) сохранены там. Детерминизм и ноль ML в multi-cli подтверждён сравнением: paritok/headroom тянут модели — мы берём их *rule-based* слои.

---

## 9. Сводная таблица: лучшие решения → куда в план

| # | Решение | Источник | Куда в plan |
|---|---|---|---|
| 1 | `handles_failure`: упавшая команда → generic-safe view | token-saver | 01 (манифест `handles_failure`) |
| 2 | Единый `critical.py` + recovery-хвост «N error line(s) recovered» | token-saver | **01 (новый модуль + gейт)** |
| 3 | `redacted_secrets` — вне ratio-gate/fail-open | token-saver | 01 (страховка) |
| 4 | Cap-классы: errors 20 / warnings 10 / list 20 / inventory 50 | rtk | 01 (конфиг) |
| 5 | line-операции + `tests:` в самом манифесте | rtk TOML | **formats §3** |
| 6 | `on_empty` (явное пустое состояние) | rtk, tokenslim | formats §3 |
| 7 | `rtk bypass` → `--raw` с трекингом в gain | rtk | 01 (`--raw`) |
| 8 | Gate: новый фильтр ≥20% на своих фикстурах | rtk | 01 (ratchet) |
| 9 | Scoring + adaptive budget + context window для логов | headroom | 04/05 (плагины) |
| 10 | Traceback state machine (chained exceptions) | headroom | 04 (pytest) |
| 11 | Консервативный дедуп (только trailing region) | headroom | 04 (lint/test) |
| 12 | Детерминизм view (prefix-cache friendly) | headroom CacheAligner | 01 (DoD) |
| 13 | Lockfile-diff → сводка + adaptive context | token-saver | 02 |
| 14 | Rewrite-denylist: streaming/interactive/pipes/sudo/env/recursion | token-saver | 01 (pre) |
| 15 | drain-then-decide + parity-гейты + 60% на больших | agentgrep | 06 (bench) |
| 16 | Метаданные метрик без содержимого вывода | agentgrep | 01 (метрики) |
| 17 | `[REF]` already-compressed + shadow storage | paritok | 06 (dedup reuse) |
| 18 | Anchor-first (команда в шапке view — неприкосновенна) | tokenslim | formats §1 |
| 19 | Каноничные статус-символы, без своих | tokenslim | 02 (git) |
| 20 | Email → `@prefix`; короткий уникальный hash | tokenslim | 02 (log) |
| 21 | Перехват progress-шума push/fetch | tokenslim | 02/05 |
| 22 | Redaction-плейсхолдеры необратимы + легенда | tokenslim | 01 (safe-list) |
| 23 | Path dictionary `$Pn` (опц. P2) | tokenslim | 03 (опционально) |
| 24 | `must_preserve`-факты в bench | token-saver | 06 (multi-bench) |
| 25 | Fixtures `samples/<plugin>/`, ≥1 case на parser | tokenslim, rtk | 01 (ratchet-структура) |
| 26 | `min_input_length`, `chain_to`, `wants_exit_code` | token-saver | formats §3 |
| 27 | Shortest-unique commit hash 10–16 | tokenslim | 02 |
| 28 | Content-kind теггер для generic | paritok, headroom ContentRouter | 01 (generic) |

## 10. Что НЕ берём и почему

- **LLM/ML-сжатие** (paritok Ollama, headroom Kompress, llmlingua, local_model) — требует моделей/прокси/сети; наш класс — детерминированный zero-deps (исходное решение квиза подтверждено).
- **Proxy-режимы** (rtk proxy BUSL, headroom proxy, paritok server) — другой класс продукта; мы встраиваемся в exec-вызов.
- **AST-компрессия кода** (headroom CodeCompressor) — возможно позже (P3), tree-sitter не в zero-deps.
- **Пакетный distribution-трюк sqz** (качать бинарь при импорте) — не годится для доверия/офлайна.

## 11. Итог

Все «страховочные» тезисы плана **независимо подтверждены** конкурентами: fail-open (rtk «never blocks»), never-worse/ratio-gate (rtk, tokenslim `prefer_non_expanding`, paritok `refusal_threshold`), fact-preservation (token-saver `critical`, tokenslim anti-amnesia, agentgrep exit/stderr parity), метрики сбережений (rtk `gain`, headroom dashboard). Новое, что код дал плану: **critical-recovery как единая система, handles_failure-роутинг, line-операции+tests в манифесте, cap-классы, scoring/adaptive-budget, traceback state machine, rewrite-denylist, `--raw` bypass, детерминизм view** — всё внесено в `doc/plan/` (см. таблицу §9).
