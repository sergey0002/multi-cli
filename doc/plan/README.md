# doc/plan — только нереализованное (самодостаточный бэклог)

Каталог содержит **исключительно требования, которых нет в текущем коде**
(версия 3.0.0). Реализованное и подтверждённое кодом описано в
[../state/](../state/README.md); дефекты — в
[../bugreports/](../bugreports/README.md); замеры и аудиты — в
[../../benchmark/](../../benchmark/README.md). Реализованные планы (24, 26)
сохранены как исполнительные спецификации и помечены статусом «ВЫПОЛНЕН»;
новые требования добавляются только с ответственными файлами и приёмкой.

Исходные файлы `plan/*` после сверки распределены сюда, в `doc/state`,
`doc/bugreports` и `benchmark/` и больше не являются источником истины.
Каждый пункт ниже содержит описание **что сделать и где**, достаточное для
реализации без обращения к удалённым планам.

## Индекс

| Файл | Содержимое | Пунктов |
|------|-----------|--------:|
| [01-engine-generic](01-engine-generic.md) | секреты, `handles_failure`, cap-классы, JSON-компакт, dual-cap, raw-метрики, ratchet-гейт, даты, мелочи | 9 |
| [02-git](02-git.md) | diff stat/`-U0`, адаптивный контекст, log-нормализация, show/status/branch/blame, env, ratchet | 10 |
| [03-search-read](03-search-read.md) | counts-first, «только файлы», дерево-заголовок, общий group, `read/bat`, ratchet | 6 |
| [04-tests-lint](04-tests-lint.md) | headroom-scoring, SUMMARY, «0 проблем», новые раннеры, ratchet | 5 |
| [05-build-ops](05-build-ops.md) | make/cmake/gcc, audit/tree/list, gh-проекция, `--log-failed`, docker/kubectl поля, ratchet | 7 |
| [06-integration-metrics](06-integration-metrics.md) | дедуп-дифф, RRF, бюджет `--symbols`, `multi-search --symbols`, хуки, bench-интерфейс, `--gain`, даты | 8 |
| [08-release](08-release.md) | тесты, coverage, ratchet, хуки, бенч, внешние интеграции, grep | 7 |
| [17-economy-hardening](17-economy-hardening.md) | T1–T10: потолок view, `min_input_length`, inline-компактность, hint, cap-классы, scoring, traceback, anchor, MCP, release-гейт | 10 |
| [18-treegroup](18-treegroup.md) | остаток: preflight-валидация, манифесты, docs/конституция, бенч | 4 |
| [19-token-accounting](19-token-accounting.md) | токены вместо байт/символов: `tokens.py`, `*_tokens`, метрики, бенч | 6 |
| [20-plugin-tools](20-plugin-tools.md) | Python-плагины, `OutputDoc`, `Table`/`tools/`, `children`, `original`, drop-in, аудит/оценка | 16 |
| [21-plugin-implementation](21-plugin-implementation.md) | реализация плана 20 без базы Kilo: задачи A–F, вехи M1–M6, checkpoint | 28 |
| [22-plugin-hardening](22-plugin-hardening.md) | v2: аудит плана, spec 50 плагинов, `answers`/`expect_answer`, pass-through 4.20, 6.37, golden-матрица, safety/effectiveness | 18 |
| [23-next-steps](23-next-steps.md) | статус после 20–22, приоритеты (E5, план 19, ассортимент v1), факт экономии 34,7% | 4 |
| [24-kilo-checkpoint](24-kilo-checkpoint.md) | E5 выполнен: артефакты Kilo, замер `realized` 137 646, приёмка | 5 |
| [25-full-read-reduction](25-full-read-reduction.md) | следующий этап: снижение `F` (полных чтений) — разбор причин, точечные `answers`, UX ranged-read, повторный замер | 6 |
| [26-plugin-development](26-plugin-development.md) | разработка плагинов по полной истории Kilo: аудит по конституции, wrapper-aware dispatch (P0), generic-ответы для скриптов (P1), точечные плагины по объёму (P2), digest-обогащение read/search (P3). **Реализован** (T00–T25, проверено реплеем Kilo) | 6 |
| [26-plugin-tasks](26-plugin-tasks.md) | исполнительные карточки T00–T25: файлы, атрибуты, transform, ответы, golden, ratchet-сэмплы и приёмка каждого плагина. **ВЫПОЛНЕН** | 6 |
| [formats](formats.md) | dual-cap, JSON-поля, cap-классы, `bypassed`, `wants_exit_code`, `metadata.truncated`, attributes | 7 |

Пересечения: cap-классы (`01 §3` и `17 T5`), scoring/traceback (`04 §1`,
`17 T6/T7`), ratchet-гейт (`01 §7`, `17 T10`) — это один и тот же объём работ,
описанный с разной детализацией.

## Методология аудита
1. Каждый исходный план прочитан; требование сверено с `multi_cli/*` и
   `doc/state/*`.
2. Реализованное **удалено** из этого каталога (перенесено/уже описано в state).
3. Нереализованное переписано в терминах кода: файлы, функции, поля, тесты,
   приёмочный критерий.
4. Дефекты поведения вынесены в `doc/bugreports` (только воспроизводимые).
5. Бенчмарки, ratchet-инвентарь и аудиты — в `benchmark/`.

## Проверка
```bash
PYTHONPATH=$PWD python3 scripts/verify_docs.py       # state ↔ код
PYTHONPATH=$PWD python3 -m pytest -q --no-cov         # тесты
python3 scripts/audit_ratchet.py                      # инвентаризация ratchet
```

Легенда: пункт считается открытым, пока его нет в коде или он не подтверждён
тестом/прогоном. «Ограничение» (например, allowlist не песочница) фиксируется в
пункте как риск, а не как отдельный дефект.