# 01. Статистика команд типовых при кодинге + предложения по сокращению

> **Углубление по exec/bash и git** — в [01b-exec-bash-git-statistics.md](01b-exec-bash-git-statistics.md): какие именно исполняемые файлы внутри shell (grep 10.1%, sed 9.1%, echo 18.1%…), пайплайны vs одиночные команды, intent-таблицы по 2 920 траекториям, частота git-подкоманд и целевые формы их сжатия.

## Часть A. Что реально запускают агенты (статистика)

### A.1. Датасеты и метрики

| История | Объём | Что важно для нас |
|---------|-------|--------------------|
| **SWE-chat v2** (Stanford, COLM 2026) — реальные сессии из дикого прода, 8 агентов, ≈85% Claude Code | **18 000 сессий, 229 000 промптов, 2 млн tool calls**, 11.6M событий, 700+ репозиториев | **>45% tool calls — shell** (в v1 было 33%), дальше file reads, edits, grep ([2](https://arxiv.org/pdf/2604.20779v2), [1](https://arxiv.org/html/2604.20779v1)) |
| **TraceLab** (UW) — кросс-провайдерный трейс Claude Code + Codex | 4 300 сессий, **430 000 tool calls**, 43 разработчика, 8 мес., 20+ моделей | **Топ-3 тулзы = 80–85% всех вызовов**; в среднем 10.8 tool calls и 8.8 LLM-вызовов на один запрос пользователя ([3](https://tracelab.cs.washington.edu/paper.pdf)) |
| **Nebius "Interpreting Coding Agents"** — 143 209 траекторий, 125 конфигураций | 134K Python + 9K мультиязычных задач | Модели **уже сами сжимают вывод**: `sed -n` для чтения диапазонов 6.9%→57.7%, `pytest -q` 22.7%→99.8% (Opus 4.6→5); новые GPT сокращают число операций с 24.4 до 12.8 на задачу ([4](https://arxiv.org/html/2611.17440v1)) |
| **SWE-agent ACI** (NeurIPS 2024) — абляции интерфейса | SWE-bench Lite/Full | Качество интерфейса = +10.7 п.п. resolve rate только за счёт сжатия/ограничения вывода ([9](https://clarvia.dev/blog/harness-is-everything), [2](https://proceedings.neurips.cc/paper_files/paper/2024/file/5a7c947568c1b1328ccc5230172e1e7c-Paper-Conference.pdf)) |
| **Длительности команд** (mini-SWE-agent, SWE-bench Verified) | 6 425 реальных bash-вызовов | p50 = 0.103 c, 81.7% команд < 0.2 c — почти всё время это старт процессов → **батчинг выигрывает и по токенам, и по латентности** ([10](https://github.com/shotsan/agentic-toolcall-duration-prediction)) |

### A.2. Распределение tool calls (топ-3 — 80–85%)

По трейсу TraceLab ([7](https://tracelab.cs.washington.edu/exp/tool_calls/tool_call_counts/)):

| Провайдер | Топ-3 тулзы | Доля |
|-----------|-------------|------|
| Claude Code | **Bash** (159K), **Read** (64K), **Edit** (37K) | **85.0%** |
| Codex | **exec_command** (252K), **write_stdin** (76K), **exec** (47K) | **85.3%** |

Дальше — длинный хвост из ~80+ тулз и MCP. Внутри Bash доминируют **git-операции и файловые операции**, затем grep/поиск, сборка/тесты (SWE-chat, [5](https://www.researchgate.net/publication/404102665_SWE-chat_Coding_Agent_Interactions_From_Real_Users_in_the_Wild)).

**Следствие для multi-cli:** приоритет процессоров сжатия — git, файловые операции (ls/cat/read), grep/rg, тесты, сборка. Всё остальное — вторично.

### A.3. Намерения пользователей (промпты) — SWE-chat

| Намерение | Доля промптов |
|-----------|---------------|
| Понять существующий код / поведение | **19.0%** |
| Создать новый код | 13.4% |
| Git-операции | 13.4% |
| Отладка (debugging) | 13.0% |
| Рефакторинг, тесты, подключения | реже |
| «Прочее» | 26.6% |

Траектории типично идут: **чтение/поиск → правки → сборка/тесты** (Figure 21a). В 48% сессий Claude Code используются субагенты, в 28% — скиллы. «Vibe coding» (агент пишет >99% кода) — 40.8% сессий; пользователь вмешивается/пушбэчит в ~50% турнов ([2](https://arxiv.org/pdf/2604.20779v2)).

### A.4. Формы, которые агенты уже используют для экономии

Поведенческий сдвиг по данным Nebius ([4](https://arxiv.org/html/2611.17440v1)):

| Привычка | Рост | Суть |
|----------|------|------|
| Чтение `sed -n 'A,Bp'` вместо cat | 6.9% → **57.7%** | только нужный диапазон строк |
| Тихие тесты `pytest -q` | 22.7% → **99.8%** | без подробного прохода |
| Инлайн-Python для правок | до 72.1% у GPT-5.6 | структурированная правка вместо heredoc |
| Сокращение числа операций | 24.4 → 12.8 на задачу | меньше, но точнее |

Это подтверждает тезис ACI-исследований: **интерфейс, спроектированный под модель, важнее сырах shell** ([1](https://github.com/SWE-agent/SWE-agent/blob/main/docs/background/aci.md)).

### A.5. Куда уходят токены сессии (важно для приоритизации)

Четыре источника токенов на турн (по [balazscsorba, Top 20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)):

1. **Prefix** — system prompt, определения тулз, CLAUDE.md/MCP-схемы (5 MCP-серверов ≈ 55K токенов до начала работы);
2. **Reads** — файлы и результаты поиска;
3. **Tool output** — shell-вывод, тесты, сборки;
4. **Model output** — thinking + ответ.

История умножает всё это на число турнов. Ключевые количественные факты:

- Инструменты схем (tool-schema filtering) экономят **~21–57K токенов/турн** фиксированно; content-сжатие — ~2%/турн префикса, но накопительно **≈3 350·N²** токенов (Paritok, [6](https://arxiv.org/pdf/2609.22114));
- Доступные к удалению компоненты — **≈6% стоимости** сессии; верхний порог экономии на видимых токенах **≈5%** (калькуляция токен≠деньги, [7](https://arxiv.org/html/2607.12161));
- ANSI-коды одного «громкого» билд-лога — **25% байт**; убрать ANSI + warnings + списки = **−97.5% токенов** при сохранении всех значимых строк (замер на реальном логе, 15 100 → 370 токенов, [3](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20));
- Средняя цена Claude Code ≈ $13/разработчик/активный день (официальный cost guide) — проблема не в одном счёте, а в «тонком утечке» на турнах.

### A.6. Что говорят измерения конкурентов (чтобы обещать честно)

| Утверждение | Класс доказательства |
|-------------|----------------------|
| RTK: −60–90% CLI-вывода (заявка) / **−48% в среднем** на 126K команд (independent) / **~3.7% реального spend** | first-party / independent ([8](https://byteiota.com/rtk-cli-proxy-llm-token-savings/)) |
| Token-Saver: git diff −76%, pytest −95…98%, npm install −99.9%, tree −93%, ruff −87% | first-party, но с CI-рatchet на бейзлайнах ([1](https://github.com/ppgranger/token-saver)) |
| Squeez: 92% сжатия, recall 0.86 / F1 0.80 на 11K примеров (evidence extraction) | research (peer-reviewed, [10](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)) |
| Context editing (Anthropic API): −84% токенов на 100-турновом eval, +29% качества | vendor research ([3](https://claude.com/resources/articles/context-management?s=08)) |
| LLMLingua: до 20× сжатия промпта при −1.5 п.п. качества | research (EMNLP 2023) |
| JetBrains: агрессивное сжатие ↑траектории на 13–15% | independent negative result ([10](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)) |

**Вывод:** обещать нужно «−X% вывода конкретных команд при сохранении фактов», мерить — «стоимость успешной задачи», а не громкий процент.

---

## Часть B. Каталог типовых команд и предложения по сокращению

Легенда «multi-cli»: ✅ уже есть · ⚠️ частично · ❌ нет (предложение в [03](03-gaps-and-recommendations.md)).

### B.1. Git (доминирует внутри shell-вызовов)

| Команда | Проблема сырого вывода | Практика сжатия | Ожидание* | multi-cli |
|---------|------------------------|-----------------|-----------|-----------|
| `git status` | 40+ строк, цвета, «мусорные» подсказки | `git status --porcelain=v1 -b` / `-sb` — компактная таблица | −70…80% | ⚠️ обёртка есть, процессора нет |
| `git diff` | context=3 строки × N файлов, ANSI | `-U0` (без контекста) + `--stat` сначала; полный diff — по требованию | −50…76% | ⚠️ |
| `git diff --stat` | уже компактен | оставить как «первая ступень» (drill-down) | −96% (token-saver) | ⚠️ |
| `git log` | многостраничный | `--oneline -n 30`, `--format='%h %ad %s' --date=short` | −79% | ⚠️ |
| `git add/commit/push` | прогресс, советы, colour | `-q`/`--quiet`, `--no-verify` по необходимости; одна строка подтверждения | −90%+ | ❌ нет «confirmation-only» |
| `git status` повторный | дубликат прошлого вывода | dedup-референс (как sqz: «без изменений, как раньше») | −78% на повторе | ❌ |
| прочее (`branch -vv`, `stash list`, `remote -v`, `show --stat`) | небольшое | формат-шаблоны `--format` | умеренно | ⚠️ |

### B.2. Поиск и список файлов

| Команда | Проблема | Практика сжатия | Ожидание | multi-cli |
|---------|----------|-----------------|----------|-----------|
| `rg/grep` | тысячи совпадений, длинные строки | сначала `rg -c`/`-l` (счётчики/файлы), потом точечный запрос; лимиты `--max-per-file/--max-total`; `--max-columns=200` для минифайлов; cap + «уточните запрос» (SWE-agent: 50 совпадений) | −50…90% | ✅ tree+BM25+лимиты; ⚠️ нет max-columns/cap-подсказки |
| `find` | ненужные каталоги (node_modules), нет .gitignore | `fd`/`rg --files`/`git ls-files` — git-aware | −75% (token-saver: find −75%) | ⚠️ |
| `ls -la` | права/владельцы/точки | `ls -1` или `eza`-счётчики; `--color=never` | умеренно | ⚠️ |
| `tree` | сотни строк | `tree -L 2`, лимит `max_files_per_dir` + overflow | −93% (token-saver) | ✅ (`max_files_per_dir`) |
| повторный поиск тех же паттернов | полный дубль | cache/dedup-референс | −70…90% на повторе | ❌ |

### B.3. Чтение файлов

| Команда | Проблема | Практика сжатия | Ожидание | multi-cli |
|---------|----------|-----------------|----------|-----------|
| `cat` большого файла | весь файл в контекст | окно **100 строк** (оптимум SWE-agent: 30→14.3%, 100→18%, full→12.7% resolve), line numbers, «пропущено N строк до/после», scroll/goto | критично | ✅ `--read +offset limit` |
| повторное чтение того же файла | полный дубль | референс «читали раньше, L41-80» (sqz: −87%) | −78…87% | ❌ |
| `head/tail/wc` | небольшие | оставить как есть | — | ✅ через `--read` |
| репо-структура целиком | 50K–400K токенов (repomix full) | repo-map: tree-sitter + PageRank в 1–4K токенов (aider) | −95%+ к full-dump | ❌ нет символического представления |

### B.4. Редактирование

| Подход | Токены | Качество | Статус в индустрии |
|--------|--------|----------|---------------------|
| Переписать весь файл | максимум | риск потери изменений | плохо |
| SEARCH/REPLACE-блоки (aider) | только дифф-хунк | высокое | стандарт |
| `apply_patch` / unified diff (Codex, Claude Code Edit) | минимум | высокое | стандарт ACI |
| правка диапазона строк `edit(start,end,text)` (SWE-agent) + линтер-гард | минимум | высокое (+8 п.п. к resolve) | research-proven |

**Предложение для multi-cli:** нативного редактора в инструменте нет (и не нужен — это делает харнесс), но `multi-exec` может валидировать правки: `--cmd "id=e :: git apply --check p.diff"` + `--cmd "id=v :: python -m py_compile f.py"` одним батчем.

### B.5. Тесты

| Команда | Практика сжатия | Ожидание | multi-cli |
|---------|-----------------|----------|-----------|
| `pytest` | `-q --tb=line` (или `--tb=no` + `--lf` перезапуск упавших); агрегат: `--co -q \| wc -l` | −95% (6744→307 при 2 падениях) | ❌ нет процессора |
| `jest/vitest` | `--silent --onlyFailures`, `--reporter=dot`, JSON → jq-фильтр failed | −94% | ❌ |
| `go test` | `-count=1` + фильтр `--- FAIL`, только падения | высокое | ❌ |
| `cargo test` | только fail-блоки (rtk: −91.8…94.2%) | −90%+ | ❌ |
| повторный прогон без изменений | dedup-референс (sqz: −89%) | −89% | ❌ |

**Уже есть у нас:** spill-файл полного лога + inline только метаданные + `stderr.tail` при ошибке — правильная база; не хватает **агрегированной сводки падений в inline** (чтобы агент не читал spill при 1 failing test).

### B.6. Линтеры и типизация

| Команда | Практика | Ожидание | multi-cli |
|---------|----------|----------|-----------|
| `ruff check` | `--output-format concise` (одна строка на дефект), группировка по правилу | −87% | ❌ |
| `eslint` | `-f unix --quiet` (только errors) | −89% | ❌ |
| `tsc` | `--pretty false` (без ANSI-дерева) | заметно | ❌ |
| `mypy/pyright` | `--no-pretty` / `--outputjson \| jq` | заметно | ❌ |
| `clippy` | `--message-format short` | заметно | ❌ |
| `prettier/black --check` | `--list-different` (только имена) | почти 100% | ❌ |

### B.7. Сборка и пакеты

| Команда | Практика | Ожидание | multi-cli |
|---------|----------|----------|-----------|
| `npm install` | `--no-audit --no-fund --loglevel=error` | −99.9% (3843→4) | ❌ |
| `pip/uv install` | `-q`/`--quiet` | −95% | ❌ |
| `cargo build` | `--message-format=short`, `-q` | −98% | ❌ |
| `docker build` | `--progress=plain` фильтровать / только ошибки | −88% | ❌ |
| прогресс/спиннеры/ANSI в любом билде | strip ANSI (25% байт!), `--no-progress`, `CI=1`, `NO_COLOR=1`, `TERM=dumb`, `PAGER=cat` | −25%…−97% | ❌ **нет strip ANSI вообще** |
| `curl/wget` прогресс | `-sS`, `-q` | −100% (2122→0) | ❌ |

### B.8. Зависимости, репозитории, CI (gh), JSON

| Кейс | Практика | Ожидание | multi-cli |
|------|----------|----------|-----------|
| дерево зависимостей | `uv tree`, `pipdeptree -q`, `npm ls --parseable` | компактно | ❌ |
| `gh pr/issue/run list` | `--json number,title,state -q '...'` — field selection | −70…90% | ❌ |
| CI-логи | `gh run view --log-failed` (только упавшее) vs полный `--log` | −90%+ | ❌ |
| JSON вообще | `jq -c` (компакт вместо pretty ~2×); `gron` для grep; «сначала keys/length, потом drill-down» | −50%+ | ⚠️ (spill может быть, но рекомендации нет) |
| повторный JSON-ответ | strip null/пустых/trace-id (sqz JSON-процессор) | −17…57% | ❌ |
| логи | `journalctl -o cat`, `docker logs --tail`, `sort\|uniq -c\|sort -rn` (частотная сводка), duckdb/xsv-агрегация | −74% на повторах | ❌ |

### B.9. Docker / K8s / облачные CLI

| Кейс | Практика | multi-cli |
|------|----------|-----------|
| `docker ps/images/inspect` | `--format '{{.ID}} {{.Image}} {{.Status}}'` — только нужные поля | ❌ |
| `kubectl get` | `--no-headers`, `-o custom-columns=...`, `-o name` | ❌ |
| `kubectl describe` | избегать, `get -o yaml \| yq` точечно | ❌ |
| `aws/gcloud` | `--query ... --output text` (field projection) | ❌ |
| `terraform plan` | `-json \| jq` c фильтром `change` | ❌ |

### B.10. Общие правила «дешёвого вывода» (чек-лист для агента)

1. **Никогда не гонять интерактив/пейджер/цвета в контекст:** `--no-pager`, `PAGER=cat`, `NO_COLOR=1`, `--color=never`, `TERM=dumb`, `CI=1`, `-y/--yes`, без TTY (`docker run` без `-t`).
2. **Ступенчатый drill-down:** сначала агрегат (`--stat`, `-c`, `--json | jq keys`), потом точечный запрос. Не «сразу всё».
3. **Лимиты до показа, не после:** `--max-per-file/--max-total`, `grep -m`, `head -n`, cap + подсказка «уточните» (SWE-agent: 50 совпадений).
4. **Только сигнал при падении:** `--tb=line`, `--onlyFailures`, `-q`, `--log-failed`.
5. **Head+tail, не обрезка хвоста:** итог тестов/сборки обычно в конце — глупо терять его первым (trimhook: 60% head / 40% tail).
6. **Полный вывод — в файл, в контекст — путь + превью:** ровно то, что уже делает spill в multi-cli.
7. **Дедупликация повторов:** «без изменений, как на прошлом шаге» вместо полного повтора.
8. **Batch:** несколько команд одним tool call (10.8 вызовов/запрос в среднем — каждый лишний = overhead схемы + ассистент-токенов).

---

## Источники (часть A)

- [2](https://arxiv.org/pdf/2604.20779v2) SWE-chat v2 (COLM 2026) · [1](https://arxiv.org/html/2604.20779v1) версия v1 · [5](https://www.researchgate.net/publication/404102665_SWE-chat_Coding_Agent_Interactions_From_Real_Users_in_the_Wild)
- [3](https://tracelab.cs.washington.edu/paper.pdf) TraceLab: Characterizing Coding Agent Workloads · [7](https://tracelab.cs.washington.edu/exp/tool_calls/tool_call_counts/) детали tool-call counts
- [4](https://arxiv.org/html/2611.17440v1) Interpreting Coding Agents Through Their Behavioral Trajectories (Nebius)
- [9](https://clarvia.dev/blog/harness-is-everything) · [2](https://proceedings.neurips.cc/paper_files/paper/2024/file/5a7c947568c1b1328ccc5230172e1e7c-Paper-Conference.pdf) SWE-agent (NeurIPS 2024)
- [10](https://github.com/shotsan/agentic-toolcall-duration-prediction) длительности команд
- [6](https://arxiv.org/pdf/2609.22114) Paritok: Empirical Cost Attribution of Context-Compression Gateways
- [7](https://arxiv.org/html/2607.12161) Token Reduction Is Not Cost Reduction
- [8](https://byteiota.com/rtk-cli-proxy-llm-token-savings/) RTK: измерения · [1](https://github.com/ppgranger/token-saver) Token-Saver (бейзлайны)
- [10](https://www.computalis.cc/p/token-saving-tools-for-coding-agents) Token-Saving Tools: Evidence-Led Comparison
- [balazscsorba.com/blog/token-saving-tools-coding-agents-top-20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20) Top-20 (замеры ANSI-лога, инструменты reads-слоя)
- [3](https://claude.com/resources/articles/context-management?s=08) Anthropic context management (−84%)
