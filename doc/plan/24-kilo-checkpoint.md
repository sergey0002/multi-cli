# 24. Kilo checkpoint (E5): задание агенту на сбор данных

**Статус:** ВЫПОЛНЕН 2026-12-10 (окно 2026-12-01 — 2026-12-11, проект
`multicall`) · **План:** [21](21-plugin-implementation.md), пункт **E5 / M6
«Kilo checkpoint»** · **Зависимости:** [20-token-potential](20-token-potential.md)
§6 (методика), [22](22-plugin-hardening.md) §7 (DoD).

Артефакты: `benchmark/multicli-usage-report.{json,md}`,
`benchmark/multicli-usage-invocations.jsonl`, `benchmark/assortment-v1.md`.
`benchmark/kilo-history-stats.{json,md}` — **локально, вне git** (`.gitignore`:
в строках команд могут быть секреты); их агрегаты (34 сессии, 733 вызова,
353 005 токенов, распределение по семьям) перенесены в `assortment-v1.md` §1.
Итог: `realized` 137 646 токенов, `no_full_read_rate` 49.7%, `R = 34.7%`
(между «сейчас» и консервативным сценарием; прогноз 40–50% не подтверждён).

Этот документ — самодостаточная карточка: агенту, у которого есть доступ к
реальной базе Kilo, достаточно **этого файла** и документов из §1, чтобы собрать
всё необходимое и не сделать ничего лишнего.

## 1. Что показать агенту (входные документы)

| Документ | Зачем |
|---|---|
| **этот файл** | задание, команды, критерии приёмки |
| [`doc/kilo-code-logs.md`](../kilo-code-logs.md) §1.1–1.5 | схема `kilo.db`: таблицы `message`, `part`, `event`, типы `part.data` |
| `doc/kilo-code-logs.md` §4.1–4.4 | как считаются вызовы, полные чтения и реальная экономия |
| [`doc/plan/21-plugin-implementation.md`](21-plugin-implementation.md), E5 | критерий E5: v1 vs v0, дельты объяснены |
| [`doc/plan/20-token-potential.md`](20-token-potential.md) §6 | как измерять: `tokens_baseline/emitted`, `net_saved`, `no_full_read_rate` |
| [`doc/plan/23-next-steps.md`](23-next-steps.md) §3 | прогноз, который надо подтвердить или опровергнуть |

**План, частью которого это является:** план 21, пункт **E5** (M6). Без него
ассортимент v0 остаётся ранжированным «вслепую», а экономия новой версии —
моделью, а не замером.

## 2. Что собрать (четыре артефакта)

### 2.1. Статистика истории Kilo

```bash
python3 scripts/kilo_history_stats.py \
  --db ~/.local/share/kilo/kilo.db \
  --project multicall --since 2026-12-01 \
  --json benchmark/kilo-history-stats.json \
  --md   benchmark/kilo-history-stats.md
```

Нужно получить: число вызовов, токены, `unique_attr_sets` по семьям
(`test/`, `git/`, `lint/`, `build/`, `read/`, `search/`), топ команд,
доля крупных вызовов. Redaction включён по умолчанию (`Bearer`, `token=`,
`api_key=`, `password=`); `--no-redact` — только для локального анализа.

### 2.2. Реальная экономия на окне использования

```bash
python3 benchmark/multicli_usage_report.py \
  --db ~/.local/share/kilo/kilo.db \
  --since 2026-12-01 --until 2026-12-11 --examples 20
```

Пишет `benchmark/multicli-usage-report.{json,md}` и
`benchmark/multicli-usage-invocations.jsonl`. В отчёте обязаны быть:
`tokens_baseline`, `tokens_emitted`, `net_saved`, `no_full_read_rate`,
`realized_saved_tokens`, топ плагинов по `tokens_saved`.

### 2.3. Синтетический A/B по семьям (уже автоматизирован)

```bash
.venv/bin/python scripts/bench_representative.py --runs 3
```

Обновляет `benchmark/15-benchmark-report.json`; контролирует
`error_cases >= 0` и `original_gate.gate_ok`.

### 2.4. Сводка дельт v0 → v1

Один markdown-файл `benchmark/assortment-v1.md`: таблица «семья → доля
вызовов / токены / приоритет v0 / приоритет v1», где приоритет v1 пересчитан
по реальным частотам из §2.1. Для каждой семьи — одна строка объяснения,
почему дельта такая (частота, средний размер вывода, доля ошибок).

## 3. Критерии приёмки E5

1. `benchmark/multicli-usage-report.{json,md}`,
   `benchmark/multicli-usage-invocations.jsonl`, `benchmark/assortment-v1.md` —
   в репозитории, воспроизводимы командами из §2.2–2.4.
   `benchmark/kilo-history-stats.{json,md}` — локальный артефакт (вне git по
   `.gitignore`: redaction не гарантирует отсутствие секретов в командах); их
   агрегаты обязаны быть перенесены в `assortment-v1.md` §1 — проверяемая часть
   воспроизводима без `kilo.db`.
2. `no_full_read_rate` и `realized_saved_tokens` посчитаны на одном окне;
   расхождение с `net_saved` объяснено (полные чтения отменяют сжатие).
3. v1 vs v0: дельты приоритетов объяснены по семьям; семьи с отрицательным
   сжатием названы отдельно.
4. Прогноз из [23-next-steps.md](23-next-steps.md) §3.3 подтверждён или
   опровергнут: фактическая `R = C × (1 − F)` против сценариев
   (36% / 42% / 50%).
5. Негативное сжатие на ошибочных кейсах = 0 (иначе — блокер, чинить до
   пересборки v1).

## 4. Чего не делать

- **Не менять плагины и токенайзер во время замера** — иначе «до/после» будет
  сравнением разных систем, а не эффекта ответов (6.23, план 19).
- **Не «улучшать» экономию сменой словаря**: `tokens_source` фиксируется в
  записях, сравнивать только одинаковые словари.
- **Не коммитить сырые логи**: в ветку попадают только агрегаты и отчёты
  (redaction по умолчанию); `kilo.db` и дампы сессий — вне репозитория.
- **Не читать `stdout.path` вслепую**: если для отчёта нужен вывод команды,
   брать его из `benchmark/*-report.json` (view), а не из spill.

## 5. Что приёмка даёт дальше

- Измеренная `F` → корректный прогноз экономии и обоснование
  «40–50% реальной экономии» (или его опровержение).
- v1-ассортимент → порядок добавления новых плагинов (план 23 §2.3).
- База для плана 19: сравнение `bytes // 4` с `cl100k` на реальном распределении.
