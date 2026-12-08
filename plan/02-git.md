# Этап 2 — Плагин git (родитель + подкоманды)

**Почему первым содержательным:** 13.4% промптов агентов — git-операции; внутри shell — «преимущественно git» (SWE-chat); `status/show/log` + `diff` = самые частые git-шаги (652/538 на 730 задач, nilenso). View-форматы — по Token-Saver (git diff −76%, --stat −96%, log −79%).

## 2.1. Родитель `git/`

`_parent.yml` + `_parent.py`:
- **Env-наследование:** `GIT_PAGER=cat`, `NO_COLOR=1`, `--no-pager` в префикс (борьба с pager-зависаниями — Warp: «common failure mode with git»).
- Общие хинты (как читать вывод), общий strip ANSI (делегирует generic).
- `match: ^git\b`, specificity низкий — дети перебивают.

## 2.2. Подкоманды (дочерние плагины)

| Подкоманд | Дефолты (консервативные) | View | Hint (суть) |
|-----------|--------------------------|------|-------------|
| **status** | `--porcelain=v1 -b` (если не передан `-s/--porcelain/-b`) | строки `XY path`, untracked отдельно, счётчики в хинте | как читать XY-коды; «после правок — git add» |
| **diff** | ступень 1: `--stat` inline-агрегат; полный diff — только при `--detail full` или `--expand`; для `cmd` без аргументов добавляем `-U0` только в view (не в выполненную команду!) | stat-таблица + ссылка на оригинал | «сузить: `-- <file>`, staged: `--staged`» |
| **log** | `--oneline -n 30` если не задан `--format/-n`; всегда `--no-pager` | `hash date subject` | «тело коммита: `git show <hash>`» |
| **show** | если не задан `--stat/-s`: view = `--stat`-оглавление + первые 40 строк патча (head+tail) | метаданные + патч-превью | «полный: --expand» |
| **add/commit/push** | `-q/--quiet` в view-режиме (команда выполняется как есть, если пользователь не сказал иначе — только вывод сжимаем!) | 1 строка подтверждения («Committed abc123: msg (3 files, +40 −6)») | предложение `git diff --cached --shortstat` до коммита |
| **stash** | без изменений → view = «No stash entries» | список `stash@{n}: msg` | «возврат: stash pop» |
| **branch/remote** | `--format`-шаблоны в view | компактный список | — |
| **blame** | view = счётчик + первые/последние 20 строк | head+tail | «тело: -L range» |

**Особые правила git:**
0. **Parallel-режим:** whitelist `PARALLEL_ALLOW` (exec.py:22, `git (log|diff|show|blame|status)`) матчит **оригинал** команды; перезаписанный `git --no-pager status` regex не пройдёт → rewrite строго после probe (см. 01, п. pre). При `--mode parallel` дефолтные аргументы НЕ добавляются, если это ломает whitelist — только post-view.
1. Мутирующие команды (add/commit/push/reset/checkout) — **view только после успешного выполнения**; при ошибке — оригинал (safe: не прячем причину).
2. Перед коммитом хинт всегда предлагает `git diff --cached --shortstat` (агент-коммиты в 3× крупнее — research/01b).
3. `git log --all/--grep` — не трогать (исследовательская функция), только strip pager/ANSI.
4. View пишется всегда при `state: applied`; оригинал в spill — неприкосновенен.
5. **Lockfile-дифф → сводка** (token-saver): `package-lock.json/yarn.lock/pnpm-lock.yaml/poetry.lock/Pipfile.lock/Cargo.lock/composer.lock/Gemfile.lock` → одна строка `(lockfile changed, N lines)` вместо тысяч строк.
6. **Адаптивный контекст diff:** diff < 200 строк → `context = min(cfg, 1)`; per-file cap 100 строк + `<TRUNCATED>` (tokenslim MAX_DIFF_LINES); `Binary files` — пропуск.
7. **Лог-нормализация** (tokenslim): автор → `@prefix` (до @, без домена); hash → **короткий уникальный 10–12** (при коллизии 12→14→16; полный 40 — только `--expand`); даты → `YYYY-MM-DD` (без weekday/month/tz); прогресс-шум push/fetch (`Counting objects`, `Receiving objects:`, `Resolving deltas:`, `Transmitting…`) вырезается всегда; **каноничные porcelain-символы** `M A D R C ? U T I` без выдуманных.
8. **Статус-группировка по каталогам** (token-saver `_process_status`): header (branch/conflicts) + файлы, сгруппированные по директориям; конфликт-секции (Unmerged/both modified) не теряются.

## 2.3. Форматы

Манифесты + строки — [formats.md](formats.md) §1–3. Плагин: `multi_cli/plugins/git/{_parent,status,diff,log,show,add,commit,push,stash}.yml|.py`.

## Приёмка

- [ ] Ratchet-бейзлайны: `git status` (40+ строк → ≤10), `git diff` 5 файлов (−76% как Token-Saver), `git log -50` (−79%).
- [ ] Конфликт флагов: `git status -s` → дефолт не применён, `defaults_used: false`.
- [ ] `cmd` vs `cmd_executed` в JSON при rewrite; без `plugins.rewrite` — перезаписи нет.
- [ ] Пейджер-симуляция (`GIT_PAGER` установлен) → view без зависаний.
- [ ] Ошибка `git diff HEAD~999` → fail-open, оригинал, hint с причиной.
- [ ] Lockfile-дифф (package-lock.json) → 1 сводная строка; log без email-домена и 40-символьного hash; прогресс push вырезан.
