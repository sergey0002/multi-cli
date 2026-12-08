# Этап 5 — Плагины сборки, пакетов, gh/CI, docker/k8s

**Почему:** npm install −99.9%, cargo build −98%, docker build −88%, curl-прогресс −100% (Token-Saver); gh/kubectl — field projection (−70…90%). echo/прогресс вообще = 18% всех исполнений (TraceLab) — отсекается generic-шумом, здесь — специфика.

## 5.1. Плагин `build/`

| Команда | Дефолты/view |
|---------|--------------|
| **npm/pnpm/yarn (run/build/test-скрипты)** | шум-фильтр: `npm WARN`, audit/fund-строки, прогресс; view = summary + ошибки (если есть). Для `npm install` см. pkg/ |
| **cargo build/check** | view = `error[E0432]: …` блоки + `Finished … in Xs`; без progress |
| **docker build** | view = шаги одним словом + ошибки (`ERROR: …`); `--progress=plain` сырой — в spill |
| **make/cmake** | ошибки + `make: *** […] Error N`; тихий успех = 1 строка |
| **curl/wget** | прогресс отбрасывается всегда (−100%); view = headers/status если запрошен |
| **компиляторы (gcc/cc)** | `file:line: error:` строки — в view, лог — spill |

Общее: **успех без изменений → 1 строка** («build ok in 12.3s»); ошибка → error-блоки + head+tail.

## 5.2. Плагин `pkg/` (пакеты и зависимости)

| Команда | View |
|---------|------|
| **pip/uv install** | `-q`-эквивалент: 1 строка «installed N packages»; полный лог — spill |
| **npm install** | **дефолт-аргументы**: `--no-audit --no-fund --loglevel=error` (пользовательские не отменяем); view: «added 220 packages» (−99.9%); при ошибках — **авто-группировка лога** (formats §2 `group`): `errors: 3 · warnings: 12 · progress: 4800` + errors-sidecar (C1.11) |
| **npm audit / pip-audit** | итог severity-счётчики + критичные уязвимости |
| **uv tree / pipdeptree** | depth-limit в view (глубина 2), полное дерево — spill |
| **pip list / npm ls** | сортировка + только name/версия (без верхнего «Package Version»-мусора при повторах) |

## 5.3. Плагин `gh/` (GitHub CLI)

| Команда | View |
|---------|------|
| `gh pr list / issue list` | дефолт-проекция: `--json number,title,state`-эквивалент (field selection — Anthropic: «высокосигнальные поля»); view = строки `#N [state] title` |
| `gh pr view / issue view` | шапка (title/state/author) + тело по `--detail`; комментарии — по запросу |
| `gh pr diff` | как git diff: `--stat` первым шагом |
| `gh run list` | `#id status conclusion workflow time` |
| `gh run view --log` | **дефолт-режим: только failed jobs** (`--log-failed`-эквивалент) — «только упавшее» (best practice CI) |
| `gh api` | если JSON → json_compact (generic) |

## 5.4. Плагин `docker/` (+ kubectl light)

**Граница приёмки:** по решению пользователя реальный Kubernetes-кластер проверять не требуется. Проверка работы kubectl в кластере не заявляется и не блокирует завершение аудита; доступные клиентские и изолированные проверки сохраняются.

| Команда | View |
|---------|------|
| `docker ps/images` | `--format`-поля: `ID IMAGE STATUS PORTS N` (без created-простыней) |
| `docker logs` | дефолт `--tail 100`-эквивалент: tail-окно в view + «full: --expand» |
| `docker inspect` | только ключевые поля (Status.RestartCount, Mounts…) или json_compact |
| `kubectl get *` | `--no-headers`-эквивалент + `NAME READY STATUS`-колонки; `describe` → view = Events-секция + Warning |
| `kubectl logs` | tail-окно как docker logs |

## 5.5. Форматы

View install: `[view by pkg/npm | …] added 220 packages in 31s` (1 строка).
View run-failed: `[view by gh/run | …] run #4512 FAILED — 2 jobs failed: lint, e2e. Logs: --expand` + хинт `gh run view --log-failed`.

## Приёмка

- [ ] Ratchet: npm install 220 пакетов → view ≤ 10 токенов; cargo build success → 1 строка.
- [ ] `npm install --no-audit` пользователем → дубль флагов НЕ добавляется (defaults_used: false).
- [x] По решению пользователя `gh run list` с 3 упавшими из 20 сохраняет все 20, а не только упавшие. Явный filter по-прежнему доступен; такая гарантия не обеспечивает −20% на этой фикстуре.
- [ ] docker ps без ANSI/колонки-простыни; kubectl get без headers.
- [ ] Ошибка сборки → в view есть `file:line` и итоговая строка Error (fact-recall).
