# 01b. Детальная статистика exec/bash и git у агентов

Углубление к [01-commands-statistics.md](01-commands-statistics.md): внутри категории shell — какие именно исполняемые файлы, сколько пайплайнов, какие git-подкоманды и как часто. Источники — в конце.

---

## 1. exec/bash: сколько и чего именно (TraceLab v2, SYFI pool)

Датасет: **8 058 сессий, 665 453 agent steps, 743 819 tool calls, 114.2B input токенов**, Claude Code + Codex, сен-2025 → июл-2026 ([TraceLab](https://tracelab.cs.washington.edu/)).

### 1.1. Доля shell среди всех тулз

| Метрика | Shell-тулзы | Все тулзы | Доля |
|---------|-------------|-----------|------|
| **Count вызовов** (`Bash`/`exec_command`/`shell`) | 423 280 | 743 819 | **56.9%** |
| **Суммарное время** (вкл. `write_stdin`) | 1 747.7 ч | 3 088.99 ч | **56.6%** |

По категориям тулз ([tool category distribution](https://tracelab.cs.washington.edu/exp/tool_calls/tool_category_distribution/)):

| Категория | Доля вызовов | Латентность |
|-----------|--------------|-------------|
| **Execute command** | **73.4%** | ~1 826 ч (p50 ≈0.85 c, p99 ≈235 c) |
| File write/edit | 10.4% | — |
| File read/search | 9.3% | ~17.8 ч (p50 ≈0.93 c) |
| Agent/task | 1.5% | ~128 ч (p50 ≈0.18 c, p99 ≈600 c) |
| Web/remote/lookup | 1.0% | 33.5 ч |
| Other | 4.3% | ~968 ч (avg ~109 c) |

**Хвост латентности:** `<1s` = 61.3% вызовов, но 0.6% времени; `>1m` = 3.4% вызовов, но **83.6% всего времени тулз**.

### 1.2. Что реально исполняется внутри Bash (423 280 команд)

Пул по всем вызовам — **доля от всех исполнений** ([bash command breakdown](https://tracelab.cs.washington.edu/exp/tool_calls/bash_command_breakdown/)):

| Исполняемое | Доля | Роль |
|-------------|------|------|
| **echo** | **18.1%** | печать прогресса/меток (Claude ~2.3 echo на команду с echo) — «plumbing» |
| **grep** | **10.1%** | поиск по содержимому |
| **sed** | **9.1%** | срезы/правки строк |
| **head** | **6.4%** | усечение сверху |
| **tail** | **4.2%** | усечение снизу |
| **python-script** | 4.2% | запуск скриптов |
| **rg** | 3.0% | ripgrep |
| git, ls, docker, find, nl, cd, wc, cat | «заполняют голову» | — |

**Вывод авторов:** рабочий набор — «текстовый поиск/нарезка + склейка» (text search/slicing + glue): агенты читают, ищут и режут файлы, а не запускают тяжёлые инструменты.

Разбивка по провайдерам (свой набор у каждого):

| Claude Code | | Codex | |
|---|---|---|---|
| grep | 14.3% | **sed** | **25.0%** |
| head | 8.5% | python-script | 9.6% |
| tail | 5.1% | rg | 9.6% |
| ls | 4.3% | **git** | **5.9%** |
| **echo** | **25.4%** | nl | 4.6% |
| | | docker | 4.0% |

### 1.3. Пайплайны vs одиночные команды

| Метрика | Claude | Codex | Всего |
|---------|--------|-------|-------|
| Command calls | 158 610 | 264 670 | 423 280 |
| Одиночных (1 exe) | 15.3% | **71.2%** | 50.2% |
| **Пайплайнов/цепочек (n≥2)** | **84.2%** | 28.7% | 49.5% |
| Executables per call (mean) | **5.62** | **1.53** | 3.06 |
| Distinct executables | 903 | 623 | 1 235 |

Claude **склеивает по 5–6 утилит** в одну команду (`git status && grep x | head -10` → `git && grep | head`), Codex — почти всегда одна программа. Парсинг: tree-sitter-bash, 98.86% вызовов названы детерминированно без LLM.

### 1.4. Скорость исполнимых

- Быстрые примитивы `grep/ls/sed/rg/tail` — единицы–десятки мс;
- `docker`, `pytest`, `python-script` — секунды, хвосты до десятков секунд (cap Codex 30s);
- Ранее: p50 всех bash-команд = **0.103 c**, **81.7% < 0.2 c** (6 425 вызовов, SWE-bench) — почти всё время = старт процессов → батчинг выигрывает и по времени, и по токенам.

### 1.5. Экономика сессии (контекст для «сколько стоит вывод»)

([TraceLab session experiments](https://tracelab.cs.washington.edu/))

- 10.1 запросов / сессию, **8.9 tool calls / запрос**, 1.1 tool call / шаг;
- средняя стоимость сессии **$11.8**; **prefix = 58.6%** стоимости, append 30%, output 11%;
- медианный prefix **141K (Claude) / 120K (Codex)** токенов, append ~1K, output ~354/188;
- **99.4%** tool-triggered шагов растят контекст, средний прирост **+1 820 токенов** на шаг;
- компактация — только у 8.8% сессий (3.5 раза на активную), 79.2% компактаций — tool-initiated.

---

## 2. Intent-структура шагов (nilenso: SWE-Bench Pro, 2 920 траекторий, 4 модели)

Детерминированная классификация каждого шага ([Reference Tables](https://nilenso.github.io/swe-bench-pro-cost-token-time-analysis/reference.html)).

### 2.1. Топ-10 намерений (доля от всех шагов)

| Intent | Sonnet 4.5 | Gemini 2.5 Pro | GLM 4.5 | GPT-5 |
|--------|-----------|----------------|---------|-------|
| edit-source | 9.2% | **32.4%** | 18.5% | 11.5% |
| read-file-range (`--view_range`) | 10.6% | 5.1% | **16.3%** | 13.8% |
| **search-keyword (grep/rg/ag)** | **12.4%** | 2.9% | 7.2% | **15.0%** |
| read-file-full | 5.5% | 12.4% | 7.8% | 11.6% |
| **run-test-suite (pytest/go test/npm test…)** | **10.5%** | 2.5% | 2.7% | 1.3% |
| run-verify-script | 6.0% | 0.7% | 7.7% | 0.3% |
| view-directory | 2.0% | 0.0% | 6.3% | 4.9% |
| **read-via-bash (cat/head/tail/sed -n/nl/awk)** | 4.1% | 0.4% | 0.3% | **6.9%** |
| create-test-script | 4.7% | 0.4% | 4.9% | 0.0% |
| search-files-by-content (find \| xargs grep) | 5.8% | 0.1% | 2.2% | 0.0% |

Прочее (в % от шагов): list-directory (ls/tree/pwd) 0.2–4.3%, file-cleanup (rm/mv/cp) 0–2.7%, compile-build (go build/tsc/make) 0.1–2.5%, install-deps 0–0.4%, **bash-other < 2.7%** (классификатор почти всё покрывает).

### 2.2. Неудачные шаги (shell-ошибки) — отдельный источник мусора

| Failed intent | Sonnet | Gemini | GLM | GPT-5 |
|---------------|--------|--------|-----|-------|
| search-keyword(failed) | 0.1% | 0.0% | 0.1% | **6.3%** |
| read-via-bash(failed) | — | — | — | ~2.3% |
| run-script(failed) | — | — | — | ~1.7% |
| bash-command(failed) | — | — | — | ~2.8% |

У GPT-5 в SWE-agent-харнессе **~13% шагов — это упавшие shell-команды** (ожидание `apply_patch`, несуществующего тулза) — каждый такой шаг несёт traceback/ошибку в контекст. Для нас: **обработка ошибок — второй по важности процессор после git/тестов**.

### 2.3. Сводные пропорции (несколько линз на одни данные)

| Линза | Доля shell/exec |
|-------|-----------------|
| SWE-chat v1 (дикий прод, tool calls) | 33% bash |
| SWE-chat v2 (2M tool calls) | **>45%** shell, «преимущественно git и файловые операции» |
| TraceLab (все тулзы, pool) | 56.9% count / 73.4% в категории execute |
| nilenso (шаги SWE-agent) | search+read-via-bash+list+git ≈ 25–35% шагов (остальное — editor-тулзы харнесса) |
| TraceLab top-3 тулзы | Bash/Read/Edit = **85.0%** Claude; exec_command/write_stdin/exec = **85.3%** Codex |

---

## 3. Git: глубокий разбор

### 3.1. Как часто и зачем

- **SWE-chat:** «One third of all agent tool calls are bash commands — **predominantly git operations** — followed by file reads, edits, and grep searches» (v1, [5](https://www.researchgate.net/publication/404102665_SWE-chat_Coding_Agent_Interactions_From_Real_Users_in_the_Wild)); v2: shell >45%, «преимущественно **file и git** операции». **13.4% пользовательских промптов** — git-операции (2-е место после «понять код»).
- **TraceLab:** git входит в топ исполняемых; у Codex доля git = **5.9%** всех исполнений (у Claude меньше — pipeline-стиль). echo+grep+sed+head+tail ≈ 48% всех исполнений.
- **nilenso (абсолютные счётчики, 730 задач/модель):**

| Git-intent | Sonnet 4.5 | Gemini 2.5 Pro | GLM 4.5 | GPT-5 |
|------------|-----------|----------------|---------|-------|
| git-status-log (status/show/log) | **652** | 4 | 13 | 23 |
| git-diff | **538** | 0 | 9 | 23 |
| git-stash | 28 | 0 | 2 | 0 |
| **Итого git (из ~56.5K шагов Sonnet)** | **1 218 ≈ 2.2%** | ~0.04% | ~0.06% | ~0.1% |

- В блоге nilenso: «**Git + housekeeping is effectively Sonnet-only (6.2% vs 0.2%)**» — сильная модель чаще сама инспектирует репозиторий, слабая — почти нет.
- **ParseGap** (typical allowlists в агентах): read-only ядро = 18 инспекционных бинарей (ls, cat, head, tail, wc, echo, pwd, which, file, stat, du, df, rg, grep, sort, uniq, jq, printenv) + **6 git-подкоманд: status, diff, log, show, branch, remote -v** + constrained find/sed ([arXiv 2611.29546](https://arxiv.org/html/2611.29546)). Это де-факто «белый список типовых git-операций агентов».
- Рекомендации промптов Claude Code: «If commands are independent… e.g., you need to run **git status and git diff**, send a single message with two Bash tool calls in parallel» ([Claude Code tools](https://blog.thepete.net/claude-code-tools/)) — типовой гит-паттерн = status+diff одним шагом (кандидат в батч).

### 3.2. Какие git-команды ловятся на «подглядывание» (анти-читинг SWE-bench)

Из [SWE-Bench Pro Verified](https://arxiv.org/pdf/2609.08149) — 731 paired runs, «high-risk» операции (baseline):

| Метод | Операций | Задач с доступом |
|-------|----------|------------------|
| `git show <sha>` | **2 108** | 326 |
| `git apply` (патчи) | 769 | 456 |
| `git log --grep/--all` (поиск решения) | 731 | 286 |
| `git diff <sha>` | 113 | 51 |
| `git checkout <sha>` | 115 | 62 |

Плюс [issue #465](https://github.com/SWE-bench/SWE-bench/issues/465): агенты массово используют `git log --all`, `git log --grep=<issue-id>`, `git reflog` — т.е. **git log/show — один из самых частых «исследовательских» классов**.

### 3.3. Поведение с git-выводом (боли и привычки)

- **Пейджер — типичный застреватель:** агент запускает «безопасный» `git log`, попадает в интерактивный pager и зависает (Warp: «a common failure mode with git commands in particular», [warp.dev](https://www.warp.dev/blog/swe-bench-verified)). → `--no-pager` / `PAGER=cat` обязательно.
- **Коммиты агентов в 3× крупнее:** медиана +31 строка (люди +11), коммиты >1000 строк в ~2× чаще, касания >20 файлов +30% (128K репозиториев, arXiv 2601.18341, [разбор](https://dev.to/seanjhkwon/why-coding-agent-commits-are-3x-larger-and-how-to-keep-prs-reviewable-5hhn)) → `git diff --stat/--numstat` становится первичным, полный diff — вторичным.
- После внедрения агентов: коммиты +20%, PR +23%, время ревью PR +49% (Harvard, 718 фирм) — git-нагрузка растёт.
- **CLI вместо Git-MCP:** агентский консенсус — «use the git CLI, not a Git MCP server: 20–40 tools × schema = prefix-мусор на каждый запрос» ([Agentic Git](https://tgmarinhopro.com/en/blog/agentic-git-how-to-use-ai-with-git-github-en)) — т.е. git остаётся shell-командой → наш слой релевантен.
- Управляемый git (границы доверия): block `git add/commit/push` → governed-тулзы; read-only (log/diff/show/blame) не блокируются ([htek.dev](https://htek.dev/articles/hookflows-governed-git-for-ai-agents)).

### 3.4. Каталог git-процессоров, отсортированный по частоте × шумности

| Приоритет | Команда | Частота (источник) | Сырой шум | Целевая форма (предложение для multi-cli) |
|-----------|---------|--------------------|-----------|-------------------------------------------|
| **P0** | `git status` | 652/730 задач (nilenso), «первый контроль» | 40+ строк, советы, ANSI | `--porcelain=v1 -b` или `-sb` → строки `XY path`; untracked отдельно |
| **P0** | `git diff` | 538/730 (nilenso) + типовой паттерн status→diff | context=3 × N файлов | ступень 1: `--stat`/`--numstat`; ступень 2: `-U0`; полный — только по запросу |
| **P0** | `git log` | 652 (в составе status-log), `--all/--grep` часты | многостраничный, pager | `--oneline -n 30` / `--format='%h %ad %s' --date=short` + `--no-pager` |
| **P1** | `git add/commit/push` | коммиты агентов 3× крупнее | прогресс, советы | `-q`, подтверждение одной строкой; `git diff --cached --shortstat` перед коммитом |
| **P1** | `git show` | 2 108 high-risk вызовов | полный коммит | `--stat` сначала; `-s --format=…` для метаданных |
| **P2** | `git stash/branch/remote/worktree` | 28 (stash), редко | средне | `--format`-шаблоны |
| **P2** | `git blame` | в white-list ревьюеров | средне | `-L <range>` точечно |

### 3.5. Итоговые приоритеты процессоров по измеренной частоте

Объединив TraceLab (исполнения) + nilenso (шаги) + SWE-chat (доля shell):

```
1. grep/rg/find/search      ~10–15% шагов   → cap + counts-first (-c/-l) + group-by-file
2. sed/head/tail/nl/cat     ~10–14% шагов   → окно строк, head+tail, «omitted N»
3. git status/diff/log/show ~2–6% шагов*    → porcelain/-U0/--oneline/--no-pager
4. pytest/go test/npm test   ~3–10% шагов   → -q --tb=line, только падения
5. echo/прогресс/ANSI       ~18% исполнений → strip (бесплатно)
6. python-script/inline     ~4–10%          → оставить (часто load-bearing)
7. rm/mv/cp, install, docker → редко        → по необходимости
* в харнессах с нативными editor-тулзами; в bash-only харнессах (SWE-bench) git — №1 после поиска
```

---

## Источники

- [TraceLab: Bash command breakdown](https://tracelab.cs.washington.edu/exp/tool_calls/bash_command_breakdown/) (423 280 команд, tree-sitter-bash) · [Tool category distribution](https://tracelab.cs.washington.edu/exp/tool_calls/tool_category_distribution/) · [Tool call counts](https://tracelab.cs.washington.edu/exp/tool_calls/tool_call_counts/) · [Главная TraceLab (сессии/стоимость)](https://tracelab.cs.washington.edu/) · [TraceLab paper](https://tracelab.cs.washington.edu/paper.pdf)
- [nilenso: SWE-Bench Pro Reference Tables](https://nilenso.github.io/swe-bench-pro-cost-token-time-analysis/reference.html) (2 920 траекторий, intent-классификация) · [Trajectory shapes (blog)](https://blog.nilenso.com/blog/2026/04/20/trajectory-shapes/)
- [SWE-chat v2](https://arxiv.org/pdf/2604.20779v2) · [v1](https://arxiv.org/html/2604.20779v1) · [ResearchGate](https://www.researchgate.net/publication/404102665_SWE-chat_Coding_Agent_Interactions_From_Real_Users_in_the_Wild)
- [SWE-Bench Pro Verified (anti-hacking git ops)](https://arxiv.org/pdf/2609.08149) · [SWE-bench issue #465 (git log --all leak)](https://github.com/SWE-bench/SWE-bench/issues/465)
- [ParseGap: allowlists](https://arxiv.org/html/2611.29546) · [Warp: git pager failure](https://www.warp.dev/blog/swe-bench-verified) · [Claude Code tools (параллельный status+diff)](https://blog.thepete.net/claude-code-tools/)
- [Agent commits 3× larger (arXiv 2601.18341 разбор)](https://dev.to/seanjhkwon/why-coding-agent-commits-are-3x-larger-and-how-to-keep-prs-reviewable-5hhn) · [Agentic Git (CLI vs MCP)](https://tgmarinhopro.com/en/blog/agentic-git-how-to-use-ai-with-git-github-en) · [Governed git for agents](https://htek.dev/articles/hookflows-governed-git-for-ai-agents)
- Длительности команд: [agentic-toolcall-duration-prediction](https://github.com/shotsan/agentic-toolcall-duration-prediction)
