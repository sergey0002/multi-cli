# /benchmark — измерения, отчёты и методология

Каталог хранит результаты замеров и аудитов multi-cli, а также методологию их
воспроизведения. Здесь нет описания реализации — оно в
[../doc/state/](../doc/state/README.md); нереализованные требования — в
[../doc/plan/](../doc/plan/README.md); дефекты — в
[../doc/bugreports/](../doc/bugreports/README.md).

## Что здесь лежит

| Файл | Содержимое |
|------|------------|
| [15-benchmark-report.md](15-benchmark-report.md) | отчёт A/B-бенчмарка (13 задач, parity-гейты, `cost_per_success`) |
| [15-benchmark-report.json](15-benchmark-report.json) | сырые структурированные результаты последнего прогона |
| [15-benchmark-diagnostic-pytest.json](15-benchmark-diagnostic-pytest.json) | диагностика различий stdout pytest (только классификация, без текста) |
| [16-ratchet-inventory.md](16-ratchet-inventory.md) | инвентаризация ratchet-фикстур: 64 плагина, 47 проходных sample (обновляется `scripts/audit_ratchet.py`) |
| [bench-tasks-sample.json](bench-tasks-sample.json) | фиксированные задачи для `multi-bench` |
| [bench-baseline-sample.json](bench-baseline-sample.json) | baseline `cost_per_success` для сравнения |
| [audits/](audits/README.md) | отчёты аудитов: справочник, команды, границы, grep-матрица (64/64 PASS), интеграции, сводка багов |
| [multicli_usage_report.py](multicli_usage_report.py) | реальное использование multi-cli по истории сессий Kilo (`kilo.db`): команда, вывод, reasoning, чтения spill-файлов, доля без чтения, оценка экономии |
| [multicli-usage-report.md](multicli-usage-report.md) / [.json](multicli-usage-report.json) / [.jsonl](multicli-usage-invocations.jsonl) | сгенерированные отчёт, сводка и список вызовов для навигации |
| [kilo-history-stats.md](kilo-history-stats.md) / [.json](kilo-history-stats.json) | статистика уникальных команд, семей и наборов атрибутов по всей истории Kilo (все проекты, всё время): 47 869 вызовов, 701 семейство |
| [kilo-command-coverage.md](kilo-command-coverage.md) | разбор покрытия на 2026-12-11 (до плана 26): 48.9% токенов закрыто плагинами, 38.5% — обёртки; актуальное покрытие после плана 26 — в `17-kilo-replay.md` (55.1%) |
| [17-kilo-replay.md](17-kilo-replay.md) / [.json](17-kilo-replay.json) | реплей всех команд истории Kilo с вариациями (обёртки, пайпы, ошибки, пустой вывод): 63 829 прогонов, 0 тупиков (план 26 §0.1), экономия 44% на прогоне и ~43% в пересчёте на историю; скрипт — `scripts/kilo_replay.py` |

## Методология

### 1. A/B-бенчмарк (`multi-bench`, `scripts/bench_representative.py`)

- Каждая задача выполняется дважды на прогон: **raw** (без движка) и **processed**
  (через плагины). Сравниваются токены (bytes/4), стоимость на успешную задачу и
  parity.
- Гейты валидности пробы: `raw_integrity`, `view_integrity`, `exit_parity`,
  `stdout_parity`, `stderr_parity`, `stderr_visible`, `truncation_marker`,
  `large_savings` (≥60% при `raw_tokens ≥ 1000`).
- Нарушение parity = проба FAIL; проценты сжатия не считаются победой.
- Главный показатель — **`cost_per_success`** (`tokens_used / passed`), а не
  процент сжатия.
- Задачи содержат `must_preserve` — литералы/факты, обязанные пережить оба
  режима.

```bash
python3 -m multi_cli.bench benchmark/bench-tasks-sample.json --ab --runs 1
python3 scripts/bench_representative.py --runs 5
```

### 2. Ratchet (`scripts/audit_ratchet.py`)

- Инвентаризация сэмплов `tests/samples/<name>/{input.txt,baseline.json}`.
- «Проходной» sample: view есть, экономия ≥20%, все объявленные факты сохранены,
  нет потерянных critical-строк, нет запрещённых строк.
- Это инвентаризация, а не доказательство качества; синтетические входы.

```bash
python3 scripts/audit_ratchet.py
# plugins=50 with_samples=50 with_golden=50 qualifying=32
```

### 3. Аудиты (`audits/`)

| Отчёт | Метод |
|-------|-------|
| [09-reference-report.md](audits/09-reference-report.md) | последовательный subprocess-smoke справочника (`scripts/smoke_reference.py`) |
| [10-command-audit.md](audits/10-command-audit.md) | расширенный offline-аудит CLI (`scripts/audit_commands.py`) |
| [12-deep-audit.md](audits/12-deep-audit.md) | граничные значения/каналы/плагины (`scripts/audit_deep.py`) |
| [13-grep-matrix.md](audits/13-grep-matrix.md) | дифференциальная матрица GNU grep (`scripts/audit_grep_matrix.py`) |
| [14-integration-audit.md](audits/14-integration-audit.md) | локальные Rust/Go/kubectl и read-only GitHub (`scripts/audit_integrations.py`) |
| [bug-audit-summary.md](audits/bug-audit-summary.md) | сводка баг-аудита (169 записей) и текущий статус |

Все аудиты работают во временных каталогах, без сети (кроме явного `--github`
read-only), возвращают 1 при FAIL.

### 4. Реальное использование (`multicli_usage_report.py`)

- Источник — история сессий Kilo (`~/.local/share/kilo/kilo.db`, read-only),
  не файловые логи: только там есть команда, вывод, reasoning и чтения файлов.
- Вызов = `part(type=tool, tool=bash)` с `multi-exec`/`multi-search` в команде.
- Чтение засчитывается до следующего multi-вызова или сообщения user; полное
  чтение — `.stdout/.stderr/.read/.binary` или `--expand`, но не `.view/.errors`.
- `realized = Σ net_saved × доля_без_полного_чтения`; это оценка, см.
  [../doc/kilo-code-logs.md §4](../doc/kilo-code-logs.md#4-анализ-вызовов-multi-cli-и-реальная-экономия).

```bash
python3 benchmark/multicli_usage_report.py                 # проект + окно метрик
python3 benchmark/multicli_usage_report.py --project all --all-time
```

## Границы доказательств

- Замеры относятся к конкретным фикстурам на текущем Linux/Python/rg/grep и не
  доказывают поведение на всех версиях и входных данных.
- Недетерминированные команды могут провалить строгую byte-parity; это FAIL, а
  не ослабление гейта.
- `bytes/4` — оценка токенов, не настоящий токенизатор.
- Docker daemon и Kubernetes-кластер не тестировались; кластер исключён из
  критериев по решению пользователя.
- Исчерпывающий перебор сочетаний флагов и платформ невозможен.