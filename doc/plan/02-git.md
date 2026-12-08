# Нереализованное: git-плагины

Только открытые требования. Реализованное поведение — в
[../state/06-plugin-catalog.md](../state/06-plugin-catalog.md) (git) и
[../state/05-plugin-engine.md](../state/05-plugin-engine.md).

## 1. `git diff`: stat-проекция и `-U0` только в view
**Сейчас:** `git/diff` убирает `index`-строки и сводит lockfile-блоки; stat и
`-U0` отсутствуют.
**Как сделать:**
1. В `git/manifests/diff.yml` `defaults.args: ["--stat"]` для команд без
   аргументов пути; полный diff не выполнять по умолчанию.
2. `-U0` применять только к view: в `_lineops` добавить `recontext` (оставлять
   `+/-`-строки и ближайший hunk-header), не меняя `cmd_executed`.
3. При `--detail full`/`--expand` отдавать исходный diff.
4. Тесты: `git diff` без аргументов → stat; `--expand` → полный; `-U4 file`
   не ломается.
**Приёмка:** view ≤ raw на диффе 5 файлов; user-флаги не перезаписываются.

## 2. Адаптивный контекст и per-file cap
**Сейчас:** нет.
**Как сделать:**
1. Если diff < 200 строк → `context=1`; иначе `context=min(cfg,3)`.
2. На файл — не более 100 строк с маркером `<TRUNCATED N lines>` и ссылкой на
   `--expand`.
3. `Binary files … differ` — отдельной строкой, без бинарного тела.
4. Тесты: большой diff, бинарный файл, несколько файлов.
**Приёмка:** ни один файл не превышает cap; маркер виден.

## 3. `git log`: oneline + нормализация
**Сейчас:** defaults `-n 10` без `--oneline`; удаляется `<email>`, метка `Date:`
нормализуется; hash/дата не сокращаются.
**Как сделать:**
1. `defaults.args: ["--oneline","-n","30"]` (если нет `--format/-n/--max-count`).
2. В view: hash 10–12 символов уникален в наборе (при коллизии 12→14→16);
   дата → `YYYY-MM-DD`; автор → `@login` (до `@`, без домена).
3. Прогресс push/fetch (`Counting objects`, `Receiving objects`, `Resolving
   deltas`, `Transmitting`) вырезать.
4. Тесты: `-1`/`-n1` не перезаписываются; hash-коллизии; даты.
**Приёмка:** log −70…−79% на фикстуре; 40-символьный hash только в `--expand`.

## 4. `git show`: stat-оглавление
**Сейчас:** `head:80`/`tail:20` сырого вывода.
**Как сделать:** при отсутствии `--stat/-s` строить view = `git show --stat`
(метаданные + список файлов) + первые 40 строк патча; полный патч — `--expand`.
**Приёмка:** шапка коммита и имена файлов в view; патч не раздут.

## 5. `git status`: группировка по каталогам
**Сейчас:** `group_by` по XY-кодам.
**Как сделать:** header (branch/conflicts) + файлы по директориям, канонические
символы `M A D R C ? U T I`; untracked отдельно; всё — детерминированно.
**Приёмка:** конфликтные секции не теряются; view ≤ raw на 40+ файлах.

## 6. add/commit/push: одна строка подтверждения
**Сейчас:** `add` — `on_empty`; `commit` — strip/truncate.
**Как сделать:** синтезировать «Committed abc123: msg (N files, +A −B)» из вывода
или `git show --shortstat`; при ошибке — оригинал. Мутирующие команды — view
только при exit 0.
**Приёмка:** успешный commit → 1 строка; ошибка → полный stderr.

## 7. branch/remote: `--format`-шаблоны
**Сейчас:** strip/обрезка.
**Как сделать:** `git branch --format='%(refname:short) %(upstream:short)'`,
`git remote -v` → компактные строки; не трогать URL.
**Приёмка:** список читаем, URL сохранены.

## 8. blame: счётчик + head/tail 20
**Сейчас:** `truncate_line_at: 200`.
**Как сделать:** view = счётчик авторов/строк + первые/последние 20 строк; полный
— `--expand`; хинт `-L range`.
**Приёмка:** blame ≤ raw; хинт на диапазон.

## 9. env-наследование и pager для всех git
**Сейчас:** `GIT_PAGER=cat` только у `git/log`.
**Как сделать:** задать `env` в `git/_parent` (`GIT_PAGER=cat`, `NO_COLOR=1`,
`PAGER=cat`) и/или `--no-pager` в inject; убедиться, что parallel-allowlist
матчится по оригиналу до rewrite.
**Приёмка:** pager-симуляция не зависает; `git status` в parallel проходит.

## 10. ratchet-пороги git
**Сейчас:** проценты не проверяются; `git/status` −0.8%, `git/branch` 11.1%,
`git/commit` 0% — FAIL (см. [../../benchmark/16-ratchet-inventory.md](../../benchmark/16-ratchet-inventory.md)).
**Как сделать:** настроить группировку/фильтры под фикстуры, включить порог ≥20%
в ratchet-гейт ([01](01-engine-generic.md) §7).
**Приёмка:** status/diff/log проходят порог; остальные — обоснованный SKIP.