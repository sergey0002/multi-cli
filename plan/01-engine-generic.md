# Этап 1 — Движок плагинов + generic-процессоры + страховки + метрики

**Объём:** ядро всей системы. Без этого этапа остальные не стартуют. (В одной поставке — но первым по порядку сборки.)

## 1.1. Движок `multi_cli/plugins/_engine.py`

- **Диспетчер по специфичности:** `match()` всех плагинов → сортировка по `specificity` (child > parent > generic) → первый успешный; детерминизм, тестируемость.
- **Фаза pre (перезапись, opt-in `plugins.rewrite=false` по умолчанию):** только безопасные дефолты из манифеста; **никогда** не отменяет флаги пользователя; конфликт → дефолт не применяется; факт → `cmd_executed` + `applied`.
  - ⚠️ **Точка интеграции (аудит кода):** перезапись выполняется **внутри `_run_cmd` (exec.py:77), ПОСЛЕ проверки `PARALLEL_ALLOW` (exec.py:333)** — whitelist матчится по **оригинальному** `spec` (`git status`), иначе `git --no-pager status` не пройдёт regex и parallel-режим будет ложно отклонять команду.
- **Фаза post (view):** обработка stdout/stderr → view-файл (форматы: lines/table/json/tree).
- **Fail-open:** исключение в плагине → оригинал как есть, `processing.state = failed_fail_open`, запись в `errlog` (kind=`plugin_error`), exit code не меняется.
- **Ratio gate:** `bytes(view) >= min_ratio * bytes(stdout)` → `skipped_not_smaller`, возвращаем metadata-only. **Исключение:** плагин с `redacts_secrets: true` — его результат не откатывается никогда (иначе откат = секрет в cleartext; research/05 §1.3).
- **Safe-list:** паттерн из конфига совпал → `skipped_protected`, контент не трогаем (секреты при этом **редактируются всегда**, даже если view больше — исключение ratio gate). Редакция — **необратимыми плейсхолдерами** (`[SEC]`, `[LLMKEY]`, `[GHTOK]`… + легенда при ≥3; без карты «плейсхолдер→оригинал»; tokenslim P3-209).
- **`handles_failure`-роутинг:** exit≠0 и манифест не объявил `handles_failure: true` → **только generic-safe view** (транкация с явным маркером), минуя специализированный процессор — ошибка живёт в «незнакомой» форме вывода (token-saver engine._select; claim проверяется тестом).
- **`critical.py` — единый safety-net** (один модуль на ВСЕ плагины, по образцу token-saver):
  - общий regex: `error|failed|fatal|panic|traceback|timeout|FAIL/ERR|E[A-Z]{3,}|SIG[A-Z]{3,}|*Error/*Exception` (CI/CS-разделение, whole words — их баг с «Extracting» в капе);
  - **recovery:** после view engine находит critical-строки оригинала, отсутствующие в view, и дописывает их хвостом: `[multi-cli] N error line(s) recovered (M more omitted)`, cap = `recover_critical_lines` (20); плагины с `handles_failure` exempt (их группировка и есть ценность);
  - ratchet-тест каждого плагина: «ни одна critical-строка не потеряна молча».
- **Errors-sidecar + каскад (решение обсуждения):**
  - **Всегда для error-плагинов** (install/build/test/lint): critical-строки → отдельный файл `<id>.errors` (**не режется никогда**, в safe-list); в row — `errors: {count, file}`.
  - **View:** `SUMMARY: N errors, M warnings` → первые **`errors.max_inline=10`** строк → «…ещё K → `<id>.errors`» (стандартная omitted-ссылка, как везде у нас) + hint-каскад: `поиск по всем прогонам: multi-search --results "…" --root cli-results --include "*.errors"`.
  - Три уровня глубины: **counts** (копейки) → **первые 10 inline** → **файл/поиск** (BM25); агент платит только за нужный.
  - Каскад: hint-driven (агент сам делает шаг 2) + опционально `chain: [errors_extract]` в манифесте — движок сам дописывает errors-секцию.
- **Склейка одинаковых строк** (`view.line_ops.dedup`, snip/aggregate): view = **уникальные строки + счётчик каждой** (`GET /api … ×127`) — логи запросов, повторяющиеся warning'ы. **Только точное совпадение** — без нормализации адресов/идентификаторов (их баг headroom: разные segfault-адреса схлопывались в одну строку).
- **Cap-классы вместо одного max_output** (rtk truncate.rs): `cap_errors: 20`, `cap_warnings: 10`, `cap_list: 20`, `cap_inventory: 50` — лимит по типу сигнала, не по байту.
- **`min_input_length`** (100 символов) — короткий вывод не трогаем; `chain: [name]` — продолжение цепочкой (max depth 2, visited-set).
- **Идемпотентность обрезки** (opencode): уже обрезанный результат (`processing.state`/`metadata.truncated`) повторно не обрабатывается.
- **`--lossless`** (sqz `SQZ_LOSSLESS`): только ANSI-чистка + референсы, ни одной lossy-стадии — режим «показать как есть».
- **Head+tail preview (generic):** если stdout > `preview.min_lines` → в JSON `preview: {head, tail, omitted}` + всегда `path` (прим: trimhook 60/40, Claude Code spill+preview).
- **Дренаж до решения (drain-then-decide):** сначала subprocess завершён полностью (stdout/stderr/exit), view строится потом — агентский консервативный паттерн agentgrep.
- **Токены:** `tokens_est = bytes/4` по каждому каналу; **метрики не содержат содержимого вывода** (только имена/длины/флаги — privacy-правило agentgrep).
- **Фаза pre: denylist перезаписи** (command_policy token-saver) — НИКОГДА не rewrite: streaming (`tail -f`, `--watch`, `journalctl -f`, `docker logs -f`, `compose up` без `-d`), интерактив (`vim/ssh/python -i`), незакешированные пайпы `|`, `sudo`, `env VAR=`, `<(`, многострочные cmd, собственный wrapper (recursion guard); **state-changing builtins и фоновые задачи** — формальный enum отказов по sqz `shell_scan::Skip` (`StateChange` cd/export/source, `Background`, `LongRunning`, `AlreadySqz`, `Unparsed`, `LineError`) → строка причины в `applied`; анализ кавычек — **quote-aware** (`iter_unquoted`-паттерн token-saver), не голый regex; normalize path-prefix (`/usr/bin/git`→`git`).
- **Ведущий `cd DIR &&` остаётся вне** wrap-группы (sqz) — смена каталога должна пережить обёртку.

**Практики:** цепочка/ratio/recovery/critical — Token-Saver; fail-open/never-worse/cap-классы/bypass — rtk; head+tail — trimhook; drain-then-decide/parity — agentgrep; anchor/on_empty/redaction — tokenslim; отчёт — Codex маркер. (Полная сводка: research/05 §9.)

## 1.2. Generic-процессор (`plugins/generic/`)

Работает на **всё**, что не попало в специализированные плагины:

| Подпроцессор | Что делает | Экономия (источник) |
|--------------|------------|---------------------|
| `ansi_strip` | регэксп ANSI/OSC-последовательности | **25% байт** громкого лога (замер balazscsorba) |
| `noise_filter` | ExperimentalWarning, спиннеры, progress-строки, `npm WARN`, списки маршрутов (паттерны в конфиге) | −25…−97% на сборках |
| `json_compact` | stdout валидный JSON → компактное кодирование + strip null/пустых/trace-id; **расширенный список полей по sqz**: `trace_id/debug_info/metadata.internal_id`, `__v/etag/request_id/x_request_id/correlation_id`, null/пустые string|array|object на любой глубине, строки >500 → `…`, массивы >32K → leading items | −17…57% (sqz JSON) |
| `preview` | head+tail с маркером пути (п.1.1); маркер в формате trimhook: **«X of Y characters/lines elided. Full output: path»**; dual-cap **строки+байты** (opencode 2000/50KiB как класс); stderr при объединённом превью — ≥20% капа (`stderr_floor`); порогов `min_saving` НЕТ — режет/не режет только манифест команды | минус лишний read-вызов агента |

**Protected навсегда:** stack trace, PEM/ключ, миграции SQL, sha256/пути/UUID (safe-list из конфига).

## 1.3. Метрики (rtk gain)

- `_meta.plugins`: `{plugin: {calls, tokens_saved_est}}` + `tokens_saved_est_total` (формат в [formats.md](formats.md) §5).
- Сброс/агрегация по батчу; отдельная команда `multi-exec --gain` — сводка по последнему прогону (читает `cli-results/<day>/_metrics.jsonl`).

## 1.4. Ratchet-харнесс качества

```
tests/baselines/
├── git_status_raw.txt → git_status_expected.json
├── pytest_fail_raw.txt → pytest_fail_expected.json
├── npm_install_raw.txt → npm_install_expected.json
└── ansi_log_raw.txt    → ansi_log_expected.json
tests/test_ratchet.py   # прогоняет fixture через движок, сравнивает с expected;
                        # CI падает при ЛЮБОМ ухудшении (ratio вырос / строки потеряны)
tests/fact_recall.py    # факт-проверки: ERROR-строка, число падений, sha256, пути выживают
```
Покрытие `--cov-fail-under=100` сохраняется для всего `multi_cli/`.

## 1.5. Мелочи этапа (закрытие Н13)

- `--help` → exit 0 — правка **exec.py:270 и search.py:254** (`return 2` → `return 0`); usage-ошибки остаются 2. Тест `test_cli.py::test_help` проверяет только маркер парсера — правка безопасна.
- `--expand ID [--view]` — печать оригинала/view целиком ([formats](formats.md) §8).
- `--raw "cmd"` — **bypass на одну команду** (rtk bypass): выполняется без сжатия, но пишется в `_metrics` с `bypassed: true` — обход виден в `--gain`.
- `--detail {meta,preview,full}` ([formats](formats.md) §7); `full` ограничивается `max_output` (safety net конфига).
- `--filter "|a|b"` и `--since <дата>` — общие атрибуты любой команды ([formats](formats.md) §11): строгий OR-фильтр строк одним проходом + фильтр по mtime/дате; объявляются в `attributes:` манифеста.
- Подсказки `hints.yml`: добавить рецепты дешёвых команд (porcelain/-U0/oneline, `pytest -q --tb=line`, `jq -c`, `--no-pager`).

## 1.6. Регрессионный контракт (аудит)

- **Все существующие 240 тестов обязаны остаться зелёными без правок** — новые поля (`view`, `processing`, `cmd_executed`, `_meta.plugins`) **аддитивны**; поведение по умолчанию (без `plugins.enabled` в конфиге старого пользователя) не меняет stdout/tail/exit-коды.
- `--help`=0 — единственное намеренное изменение старого поведения (фиксируем в CHANGELOG-секции README).
- Новые модули `multi_cli/plugins/**` покрываются 100% coverage (порог `--cov-fail-under=100` сохраняется); `hooks/*.sh` — вне пакета, покрытием не считаются.
- **Детерминизм view** (headroom CacheAligner-урок): стабильный порядок строк, без timestamp/рандома/путей машины — повторный вызов даёт байт-в-байт тот же view (prefix-cache агента не мигает, golden-тесты стабильны).
- **Gate нового плагина:** на своих фикстурах режет **≥20%** (rtk release-rule) — иначе не мерджится.

## Приёмка этапа

- [ ] Движок: unit-тесты на specificity, fail-open (форсированная ошибка), ratio gate, protected.
- [ ] Generic на реальных логах: ANSI-фикс ≥25% байт на fixture из research.
- [ ] `_meta.plugins` заполнен на смоук-батче; `--gain` работает.
- [ ] Ratchet-набор из ≥5 пар зелёный; `pytest` 100% coverage.
- [ ] `--help`=0, `--expand`, `--detail` работают.
