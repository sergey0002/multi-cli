# Этап 6 — Интеграция, дедуп, продвинутые метрики

Закрывает оставшиеся недоработки: Н4 (дедуп), Н7 (хуки), Н8 (токен-лимиты), Н10 (символы), Н11 (поиск по spill), замыкает Н5 (метрики → A/B).

## 6.1. Дедуп повторных выводов (sqz-паттерн)

- Индекс дня: `cli-results/<date>/_index.jsonl` → `{sha256: path}`.
- При записи spill: совпадение sha256 с уже существующим → row.stdout = `{dup_of, sha256, bytes, path: null}`; hint: «identical to id=… — не перечитывать».
- **Range-референсы (sqz):** вывод — диапазон уже прочитанного файла → `{dup_of, lines: [40,80]}` вместо тела; **TTL** (`dedup.ttl_hours`, по умолчанию 0.5ч = окно «оригинал ещё в контексте»); правка файла после чтения → отдаём **дифф** (изменённые строки ±1), разбросанные правки → полный текст (P2).
- **Не индексировать lossy+секреты (sqz safe-mode):** вывод, попавший в safe-list, в `_index.jsonl` не пишется — в lossy-кэше не должно лежать того, что нельзя восстановить.
- Опция `dedup.enabled` (дефолт on). Экономия по замерам sqz: повтор status −78%, повторное чтение −87%, повтор тестов −89%; их честные priors: whole-file re-read — 1/542, line-range — 8.4% → **приоритет: командный вывод > диапазоны > правки**.
- **Не ломает stateless:** индекс — производный, пересобираем обходом каталога.
- **Reuse view ([REF]-паттерн paritok):** если `based_on`-sha256 уже есть в индексе → отдать существующий view без пересчёта (не сжимать дважды); оригиналы всегда в spill (shadow storage).

## 6.2. Поиск по архиву spill (context-mode-паттерн)

```
multi-search --results "AssertionError" --root cli-results
```
- Обход `cli-results/**/*.{stdout,stderr,view}` существующим rg-движком + BM25 + дерево (наш код уже готов).
- **Каскад ошибок (step 2 из C1.11):** `multi-search --results "npm error" --root cli-results --include "*.errors"` — ошибки всех прогонов одной командой; view error-плагинов само подсказывает этот вызов в hint.
- **P2, rule-based ранжирование** (context-mode/CCE: RRF k=60, confidence = BM25 0.5 + keyword 0.3 + recency 0.2 по mtime файла) — чистые формулы, **никаких эмбеддингов** (граница: см. 00 «Вне scope»).
- Экономия: агент находит нужный прошлый вывод вместо **перезапуска** команды (закрывает восстановительные циклы из 2607.12161).

## 6.3. Токен-бюджет (Codex #6426, aider)

- `_meta.tokens_est` (bytes/4) — уже с этапа 1; здесь — **жёсткий потолок**: `max_output_tokens` в конфиге; при превышении — авто head+tail на границах токенов (не строк), маркер `omitted ~N tokens`.
- Приоритет сохранения хвоста (итоги тестов/сборок в конце) — trimhook 60/40.

## 6.4. Символы (MVP) — reads-слой

- `multi-search --symbols --include '*.py'` → view `path:line def|class name` (rg-паттерны `^\s*(def|class|async def|function|fn|func)\b`), group-by-file; без tree-sitter (вне scope), без LSP.
- `--read signatures <path>` — только сигнатуры (lean-ctx signatures-режим).
- Полный tree-sitter/repo-map (aider PageRank) — отдельный эпик, НЕ в этой поставке.

## 6.5. Хуки агентов (opt-in) — Н7

```
multi_cli/hooks/
├── claude-pre.sh    # PreToolUse matcher Bash: безопасные rewrite (только из allowlist
│                    #  манифестов с rewrite_report) → updatedInput; иначе pass-through
├── claude-post.sh   # PostToolUse: если вывод > порога → обёртка через engine → updatedToolOutput
└── README.md        # установка: settings.json hooks, Codex hooks.json, OpenCode
```
- **Правило Paritok:** core-тулзы харнесса (Read/Grep/Glob) не трогаем; shell — только из allowlist.
- **Правило trimhook:** для OpenCode/Codex предпочитаем PostToolUse (не ломаем permission-матчинг); rewrite в PreToolUse — только консервативные дефолты из манифестов.
- Всё выключаемо; без хуков инструмент работает как раньше (явный вызов).

## 6.6. A/B-бенч `multi-bench` — метрика успеха

```
multi-bench --tasks tasks/ --baseline raw --with plugins --runs 3
→ JSON: {tokens_raw, tokens_with, tool_calls, reruns, success_rate, cost_per_success}
```
- Методология computalis/2607.12161: **cost per successful task** — главный показатель; % сжатия — вторичный.
- ≥10 репрезентативных задач (git-цикл, правка+тесты, разбор ошибки сборки, поиск по репо).
- **`must_preserve` на задачу** (token-saver QualityPolicy): список литералов/фактов (имя ошибки, file:line, hash), обязанных пережить оба режима — факт-проверка до объявления победы.
- **Паритет-гейты** (agentgrep bench): exit-code parity, stderr parity, raw exactness при bypass, видимость truncation-маркеров — нарушение = бенч невалиден.
- **≥60% savings-гейт** только для «достаточно большого» вывода (agentgrep) — на мелком выводе проценты не имеют смысла.
- Фиксируем в README плана: честные классы evidence (first-party/independent/research).

## 6.7. Документация и распространение

- README-секция «Плагины»: таблица каталога + форматы (ссылка на plan/formats.md).
- Snippets для `CLAUDE.md`/`AGENTS.md`: «используй multi-exec для батчей; git/тесты сжимаются автоматически».
- `multi-exec --gain` — отчёт для пользователя («что сэкономлено в этом прогоне»).

## Приёмка

- [ ] Дедуп: 2 одинаковых `git status` подряд → второй с `dup_of`, `tokens_saved_est` корректен.
- [ ] `--results` находит «AssertionError» в архиве за 1 вызов.
- [ ] `max_output_tokens` срабатывает на 10K-строчный лог: head+tail с токен-маркером.
- [ ] `--symbols` возвращает сигнатуры с group-by-file.
- [ ] Хуки: установка по README в песочнице, git status через Claude Code → view; `hooks.enabled=false` → ничего не меняется.
- [ ] `multi-bench` отчитал cost_per_success на ≥10 задачах (с/без).
- [ ] Итоговая приёмка поставки: все этапы, ratchet зелёный, coverage 100%, честные метрики в README.
