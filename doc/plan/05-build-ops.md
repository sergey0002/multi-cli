# Нереализованное: build, pkg, gh, docker

Реализованное — в [../state/06-plugin-catalog.md](../state/06-plugin-catalog.md)
(build, pkg, gh, docker).

## 1. Отсутствующие build-плагины
**Сейчас:** только cargo/cargo build/npm install|i|run/docker build/curl.
**Как сделать:** манифесты `build/make`, `build/cmake`, `build/gcc`, `build/cc`,
`build/pnpm`, `build/yarn`:
- `match.argv_prefix`; `state_machine` по `error:`/`Error N`;
- `line_ops` — оставить `file:line: error`, `make: *** … Error N`,
  `BUILD SUCCESS/FAILED`; тихий успех → `on_empty: "build ok"`.
**Приёмка:** golden-тесты; ratchet ≥20% или SKIP.

## 2. Отсутствующие pkg-плагины
**Сейчас:** `npm-ls`, `pip-install`, `pip3-install`.
**Как сделать:** `pkg/npm-audit`, `pkg/pip-audit` (severity-счётчики + критические
уязвимости), `pkg/uv-tree`/`pkg/pipdeptree` (глубина 2), `pkg/pip-list`
(только name/version, сортировка).
**Приёмка:** счётчики/списки в view; полный лог в spill.

## 3. gh: field projection
**Сейчас:** `gh/pr` — `keep_lines` по regex; `gh pr diff` не обрабатывается.
**Как сделать:**
1. Для `gh pr list/issue list` добавить `defaults.args: ["--json",
   "number,title,state,updatedAt"]` (если нет `--json`) и рендер строк
   `#N [state] title`.
2. `gh pr diff` — как `git diff`: stat первым шагом, полный — `--expand`.
3. Не перезаписывать пользовательский `--json`.
**Приёмка:** проекция применяется; пользовательский формат сохранён.

## 4. `gh run view --log`: только упавшие
**Сейчас:** только hint.
**Как сделать:** для `gh run view --log` по умолчанию добавлять
`--log-failed`-эквивалент (или фильтровать jobs по `conclusion=failure`); полный
лог — `--expand`. `gh run list` по решению пользователя сохраняет все запуски.
**Приёмка:** view содержит только failed jobs + хинт; полный лог доступен.

## 5. docker/kubectl: проекция полей
**Сейчас:** strip пустых + truncate.
**Как сделать:**
1. `docker ps/images` → `--format` (`ID IMAGE STATUS PORTS NAMES`);
2. `docker logs` → `--tail 100` по умолчанию;
3. `docker inspect` → ключевые поля (`Status.RestartCount`, `Mounts`);
4. `kubectl get` → `--no-headers` + колонки `NAME READY STATUS`;
   `kubectl describe` → секция Events + Warning; `kubectl logs` → tail.
**Приёмка:** view без «простыней»; факты (имена/статусы) сохранены.

## 6. «Успех → 1 строка»
**Сейчас:** нет.
**Как сделать:** `on_empty`/правило: успешная сборка/установка → `build ok in Xs`
/ `added N packages` (из вывода); при ошибке — error-блоки + head/tail.
**Приёмка:** npm install 220 пакетов → ≤10 токенов; cargo build success → 1 строка.

## 7. Ratchet-пороги build/ops
**Сейчас:** `build/cargo` 0%, `docker/*` 0%, `gh/run`/`gh/run-view` 0%,
`git/add` н/д — FAIL (см.
[../../benchmark/16-ratchet-inventory.md](../../benchmark/16-ratchet-inventory.md)).
**Как сделать:** фикстуры/правила под порог; для `gh run list` — обоснованный
SKIP (сохраняет все строки по решению пользователя).
**Приёмка:** нет `FAIL` по росту; SKIP задокументирован.