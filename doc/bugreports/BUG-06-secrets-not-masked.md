# BUG-06 · P1 · Чувствительные данные не маскируются

**Статус:** ОТКРЫТ (по коду). Решение о политике redaction против raw-exactness
не принято.

## Ожидание
Минимум: секрет не попадает в публикуемый `view`. Полная политика плана —
необратимые плейсхолдеры (`[SEC]`, `[LLMKEY]`, `[GHTOK]`… + легенда) во всех
каналах.

## Факт
`protected`-режим только **отключает lossy-стадии**, но не редактирует значение:
секрет остаётся в `view` и в raw `.stdout`. Командная строка (`cmd`) тоже
содержит секрет.

## Воспроизведение
```bash
export MULTI_CLI_RESULTS=/tmp/mc-bug06 PYTHONPATH=$PWD
python3 -m multi_cli.exec --cmd 'id=s :: echo "api_key=SECRET123456789"' >/dev/null
grep -l SECRET123456789 /tmp/mc-bug06/*/s.stdout /tmp/mc-bug06/*/s.view
```

## Код
- `multi_cli/plugins/_engine.py:43` — `_has_secret` (PEM/AKIA/api_key).
- `multi_cli/plugins/_engine.py:447-456` — `protected` = `_has_secret and not redacts`;
  `state="skipped_protected"`, но текст не редактируется.
- `multi_cli/plugins/_engine.py:672` — ratio-gate исключает `protected`, поэтому
  view публикуется как есть.
- `doc/plan/01-engine-generic.md` §1.1 требует редактирование плейсхолдерами —
  не реализовано (см. [../plan/01-engine-generic.md](../plan/01-engine-generic.md)).

## Влияние
Утечка секретов в агентский контекст и в spill-файлы; `--detail full`,
`--expand`, `--raw` и `cmd` также содержат значение.

## Ограничение
`../plan/08-release.md` фиксирует решение пользователя «политику защиты секретов пока не
менять». Дефект остаётся открытым до согласования redaction vs raw-exactness.

## Проверка
```bash
PYTHONPATH=$PWD python3 -m pytest -q --no-cov -k "secret or protected"
```