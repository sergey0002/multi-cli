# references/hints-playbook.md — подсказки и плагины как рычаг поведения

Как формулировать `hint` (в `multi_cli/hints.yml`, в манифестах плагинов и в
`_meta`/`row.hint`), чтобы агент **не читал полный вывод**, и какие плагины
закрывают текущие провалы. Фактура — `planaudit_2.md`.

## Почему текущие подсказки не работают

Замер: 128 вызовов с полным чтением, из них **111 при всех `ok`**. При этом
подсказка `ok N/N. Do NOT read stdout/stderr/view unless a row hint asks for
it` показывалась 58 раз.

Причины:

1. **Запрет без альтернативы.** «Не читай» не отвечает на вопрос «а как
   получить нужные строки». В ~55% строк view отсутствует
   (`skipped_not_smaller`), то есть дешёвого артефакта нет вообще.
2. **Нет цены.** Агент не знает, что `.stdout` 19 479 B ≈ 4.9k токенов, а
   окно `+120 60` ≈ 0.6k. Сравнивать нечем.
3. **Подсказка сама ведёт к полному чтению:** `re-run: pytest -k <name>;
   full: stdout.path` (30 показов).
4. **Нет сигнала на повторное чтение** (21 событие, ~15.9k токенов).
5. **Нет сигнала на анти-паттерны в команде** (`| tail`, `2>&1`, `--raw`,
   `&&`) — именно они обнуляют экономию.
6. **Нет сигнала на убыточную пачку** (130 батчей с `net_saved <= 0`).
7. `_meta.hint` одинаков для всех строк и не различает дешёвые/дорогие случаи.

## Шаблон подсказки

```text
<что случилось> → <самый дешёвый следующий шаг> → <цена шага>
```

Требования:

- конкретная команда, а не абстракция («--read 'id=x :: PATH +120 60'», а не
  «используй окна»);
- цена в токенах для обеих сторон (чтение целиком vs дешёвый шаг);
- один шаг, не список из пяти;
- если дешёвой альтернативы нет — сказать прямо и предложить
  `--filter`/`--detail preview`.

## Готовые подсказки (кандидаты в `hints.yml` и манифесты)

### Успех, вывод большой, view есть

```text
ok {ok}/{total}. stdout {stdout_kb} KB ≈ {stdout_tok} tok; view {view_kb} KB ≈ {view_tok} tok.
Need specific lines? --read 'id={id} :: {stdout_path} +{off} {lim}' (≈{win_tok} tok).
Do NOT read the whole file.
```

### Успех, view отсутствует (плагин `skipped_not_smaller`)

```text
plugin {plugin} made no view (saves <10%). Cheaper than reading stdout:
--filter '|error|FAILED' or --detail preview, or --read window +{off} {lim}.
stdout {stdout_kb} KB ≈ {stdout_tok} tok.
```

### Повторное чтение

```text
{path} already read ({n} times, ≈{tok} tok spent). Do not re-read; take another
window: --read 'id={new_id} :: {path} +{off} {lim}'.
```

### Убыточная пачка

```text
batch cost {emitted} tok > raw output {baseline} tok (net {net}). Next time run
this directly without multi-exec, or add more positions to the batch.
```

### Анти-паттерн в команде

```text
cmd has "| tail" — plugin {plugin} disabled and spill truncated. Drop the pipe:
full output goes to spill; narrow with --filter or view.
```

```text
cmd is compound ("&&"/";"): plugin sees only "{first_verb}". Split into separate
--cmd positions and use --require/--stop-on-error.
```

```text
--raw bypasses plugins and view. Use it only when byte-exact output is required.
```

### Тесты (заменить текущий pytest-хинт)

```text
tests passed — nothing to inspect. On failure: pytest -k <name>, --tb=short,
--filter '|FAILED|ERROR', or --detail preview. Full stdout only as a last resort
({stdout_kb} KB ≈ {stdout_tok} tok).
```

### Маленький вывод

```text
output {bytes} B — already inline, no spill. Nothing to read.
```

## Что добавить в строки ответа (данные для подсказок)

Без этих полей подсказки не могут быть конкретными:

- `stdout.bytes`, `view.bytes` (или `view: null` + причина:
  `skipped_not_smaller` / `raw_bypass` / `no_plugin`);
- `total_lines` для read-строк и готовый `next_offset`;
- `processing.plugin`, `processing.state` — уже есть, но не используются в
  подсказках;
- стоимость чтения целиком vs окна.

## Дефекты движка, которые надо починить до подсказок

1. **Нормализация команды в `multi_cli/plugins/_dispatch.py:72`.**
   `match_manifest` сравнивает первые N токенов `tokenize(cmd.strip())`.
   Нужно срезать ведущие `VAR=VAL`, `env`, `time`, `sudo`, `cd DIR &&`,
   `command -v` и матчить первый «настоящий» глагол. За сутки это вернуло бы
   ~30 вызовов из generic (`LOG=…; ls`, `PYTHONPATH=$PWD python3 -m pytest`).
2. **Детектор составных команд и пайпов** в `--cmd`: hint + отказ от
   молчаливого «плагин видит только первый глагол».
3. **View больше исходника** (`grep.stdout` 11 819 B → `grep.view` 14 674 B;
   `d4.stdout` 5 958 B → `d4.view` 7 784 B). `ratio_gate` должен считаться по
   байтам и запрещать view, который больше источника.
4. **Ledger прочитанных spill-путей** (`cli-results/<day>/_reads.jsonl`,
   сигнал — `--expand` и чтение через `--read`), чтобы подсказка могла
   предупредить о повторном чтении.
5. **`read/*`, `search/ls`, `search/find` почти всегда `skipped_not_smaller`**
   (55 + 46 + 16 строк). Для коротких выводов плагин должен давать не превью,
   а компактную строку: `total_lines`, `bytes`, готовое следующее окно.

## Плагины-кандидаты (по фактическим командам за сутки)

Глаголы: `python3` 191, `grep` 86, `git` 79, `sed` 73, `ls` 51, `cat` 20,
`find` 18, `rg` 13.

| Плагин | Команды | Что даёт |
| --- | --- | --- |
| `python/script` | `python3 - <<EOF`, `python3 -c`, `python3 file.py` | exit, число строк, строки `Traceback`/`Error`, head/tail; сейчас всё уходит в generic |
| `sys/wc`, `sys/du`, `sys/df`, `sys/ps`, `sys/env`, `sys/date` | `wc`, `du`, `df`, `ps`, `env`, `date` | компактная строка вместо простыни |
| `git/rev-parse`, `git/ls-files`, `git/worktree`, `git/tag`, `git/fetch`, `git/pull`, `git/checkout`, `git/restore`, `git/clean`, `git/reflog`, `git/describe`, `git/shortlog`, `git/config` | отсутствующие подкоманды | сейчас generic |
| `pkg/pip-list`, `pkg/pip-show`, `pkg/pip-freeze`, `pkg/uv`, `pkg/poetry` | pip/uv/poetry | списки пакетов → счётчики + нужные строки |
| `test/coverage`, `test/vitest`, `test/unittest`, `test/tox` | coverage/vitest/unittest | сводка покрытия и падений |
| `lint/pylint`, `lint/flake8`, `lint/shellcheck`, `lint/black`, `lint/phpstan` | соответствующие линтеры | группировка по файлам/правилам |
| `build/make`, `build/cmake`, `build/gradle`, `build/mvn` | сборки | только ошибки + хвост |

Приоритет: сначала `python/script` (191 глагол), затем `git/*` (79) и
`read/sed` (73 — плагин есть, но почти всегда отключается gate'ом).

## Чего не делать в подсказках

- Не писать «не читай» без указания, чем заменить.
- Не предлагать `full: stdout.path` как первый шаг.
- Не дублировать `_meta.hint` в каждую строку — одна строка ответа, одна
  конкретная рекомендация.
- Не считать `view` доказательством полноты (это уже есть в SKILL.md, но
  подсказки не должны это ослаблять).
