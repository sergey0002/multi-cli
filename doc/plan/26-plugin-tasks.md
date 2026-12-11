# 26-T. Задачи реализации плагинов (к плану 26)

**Статус:** ВЫПОЛНЕН (T00.1–T00.6, T01–T13, T20–T25; гейты зелёные, coverage 100%) · **Дата:** 2026-12-11 · **Связан:** [26-plugin-development.md](26-plugin-development.md)
(обоснование, аудит конституции, матрица ответов), `doc/constitution.md` 6.17–6.37,
`doc/state/06-plugin-catalog.md`.

Этот файл — исполнительная спецификация: по каждой задаче указаны файлы,
атрибуты класса, алгоритм `transform`, состав ответа, golden-кейсы,
ratchet-сэмпл, тесты и команды приёмки. Нумерация задач стабильна и
используется в коммитах (`T01: ...`).

## 0. Как читать карточку

| Поле | Смысл |
|---|---|
| **Приоритет** | P0 — движок; P1 — проектные скрипты; P2 — точечные плагины; P3 — digest-апгрейды |
| **Зависимости** | задачи, которые должны быть готовы до начала |
| **Оценка** | S ≤ 0.5 дня, M 1–2 дня, L 3–5 дней |
| **Файлы** | точные пути создания/изменения |
| **Атрибуты** | значения атрибутов класса `Plugin` (6.1, 6.34–6.35) |
| **transform** | пошаговый алгоритм, regex и edge cases |
| **Ответ** | канонический `answer` (6.19): `verdict`, `counts`, `items`, `where` |
| **Golden** | ≥4 кейса; для не-exempt плагинов в каждом есть `answers`/`expect_answer` |
| **Ratchet** | сэмпл с `must_contain` и экономией ≥20% (`tests/test_ratchet.py`) |
| **Приёмка** | команды, которые обязаны быть зелёными |

Общие требования ко всем задачам:

1. Плагин — папка `multi_cli/plugins/<domain>/<name>/plugin.py` с классом-наследником
   `Plugin`; без `__init__.py`, без YAML (6.1).
2. `caption` — ASCII English, ≤ 80 символов (6.35).
3. `on_empty` — явно (`ok|warn|error|original|message`), default `warn` (6.34).
4. `answers` — slug из закрытого списка 6.18 либо законное `none` (D4).
5. `hint` — статический справочник; `hint_ok` — без путей к выводу (6.16, 6.18, 6.37).
6. Никакого I/O, времени, случайности (6.29); плагин работает только с `doc.text`,
   `doc.raw_text`, `doc.stderr_text`, `doc.argv`, `doc.attrs`.
7. Golden обновляется только через `scripts/gen_plugin_golden.py --update` после
   явного решения; `--check` — в CI (byte-for-byte).
8. Новый плагин регистрируется: `tests/ratchet_known_plugins.json`,
   `doc/state/06-plugin-catalog.md`, сэмпл в `tests/samples/`.
9. Coverage новых модулей — 100% (`--cov-fail-under=100`).
10. Гейты: `audit_plugins.py --strict` = 0, `audit_sufficiency.py --strict` = 0,
    `gen_plugin_golden.py --check` = ok.

### 0.1. Инварианты: не оставить агента без вывода

Аудит каждой задачи обязан проверять пять сценариев. «Тупик» — агент видел
команду, но не получил ни содержимого, ни ответа, ни ссылки на оригинал.

| Сценарий | Что обязано быть в row | Запрет |
|---|---|---|
| **Успех, вывод пустой** | `verdict: empty` или `on_empty`-сообщение; hint | молчаливое пустое view без hint (6.21, 6.34) |
| **Успех, вывод есть** | digest-окно **или** answer, содержащий все решающие факты; при усечении — `omitted` + `where`/hint с `stdout.path` | answer `ok lines=N items:none`, заменяющий digest и теряющий stdout (6.20, 6.23) |
| **Падение** | `verdict: failed`, строки ошибок в `items` или errors-sidecar; `where`/hint | «failed» без причины; потеря stderr (6.20, 6.22) |
| **Отказ плагина** | `doc.refuse` → original (6.27); либо `skipped_no_answer` + hint с самым дешёвым способом (`--read`, `--expand`, `stdout.path`) | `skipped_no_answer` без hint и без original (6.24, 6.37) |
| **Усечение** | маркер `… [N lines omitted]` / `omitted: N` + `where` | молчаливое обрезание (6.31) |

**Правило content-delivery:** если stdout команды — сам результат (скрипт,
`diff`, файл на ревизии, `docker exec`), digest остаётся, а answer строится
только для падения/пустоты. Это не отказ: `applied: answer_kept_digest`,
`state: applied`, `processing.verdict` по exit (6.20, 6.24).

**Правило экономии:** экономия ≥20% (ratchet) достигается только за счёт
служебного шума и дублирования; `must_contain` обязан включать все факты,
меняющие решение, `check_fact_recall: true`. «Экономия» удалением нужных
строк — дефект, а не оптимизация (6.20, 6.31).

**Правило ссылки:** `hint_ok` не содержит путей к выводу; `hint` может
содержать `stdout.path`/`--expand`/`--read` только при усечении, отказе или
ошибке (6.37). Если ответ самодостаточен, ссылка не публикуется.

### 0.2. Сводный аудит тупиков по задачам

| Задача | Успех с выводом | Падение | Пусто | Усечение | Оригинал |
|---|---|---|---|---|---|
| T01–T04 (script) | digest 100+20; answer не подменяет | answer: `errors` + строки | `verdict: empty` | `omitted` + маркер | `stdout.path` в `hint` |
| T05, T09 (tests) | answer: counts passed/failed | answer: `FAIL:`/`not ok` + traceback | `verdict: empty` | `where` | stderr-sidecar |
| T06 (`git grep`) | digest-группы; answer нет (D4) | digest + stderr | пусто + hint (`-c`) | маркер + `stdout.path` | `stdout.path` |
| T07 (`docker exec`) | digest (content_delivery) | answer: `container=` + errors | `verdict: empty` | `omitted` | `stdout.path` |
| T08 (`wc`) | answer: все файлы (≤20) | `verdict: failed` + stderr | `verdict: empty` | `omitted` + `where` | `where.full` |
| T10 (`ps`) | answer: top-20 + counts | — (exit 0) | `verdict: empty` | `where` (proc > 20) | `where.full` |
| T11 (`compose`) | answer: states (≤20) | `verdict: failed` + stderr | `verdict: empty` | `omitted` + `where` | `where.full` |
| T12 (`diff`) | digest (content_delivery) | `verdict: failed` (exit 2) | `verdict: empty` | маркер | `stdout.path` |
| T13 (`ls-files`) | digest-список; answer нет (D4) | digest + stderr | `verdict: empty` | маркер + `stdout.path` | `stdout.path` |
| T20–T25 (upgrades) | digest с маркерами окна | stderr + hint | `verdict: empty` | `omitted`/`next` | `stdout.path` |

**Проверка на «тупик»:** для каждого golden-кейса с непустым `input` и
`exit=0` в `view` обязана быть хотя бы одна содержательная строка (не только
`verdict`/`counts`), либо `hint` с путём. Кейсы, где view пуст, обязаны
содержать `on_empty`-политику и hint. Это добавляется в
`tests/test_audit_plugins.py` как отдельная проверка (T00.5).


## 1. Общие задачи (обязательные до плагинов)

### T00.1. `script_result` в движке ответов

**Приоритет:** P0 · **Зависимости:** нет · **Оценка:** S

**Зачем:** 6.18 уже содержит `script_result`, но в `_answers.SLUGS` и `_BUILDERS`
его нет — плагины P1 не смогут построить ответ, движок вернёт `skipped_no_answer`.

**Файлы:**
- `multi_cli/plugins/_answers.py` — добавить slug и строитель;
- `tests/test_answers.py` — unit-тесты;
- `tests/test_plugin_answers.py` — e2e.

**Изменения:**

```python
SLUGS = frozenset({..., "script_result"})

def _script_result(doc: OutputDoc) -> bool:
    text = _raw(doc)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    errors = _error_lines(text)
    if not errors and doc.exit_code == 0 and lines:
        # Успешный вывод — сам результат команды: digest остаётся,
        # answer не должен заменять его строкой «ok lines=N» (6.20).
        doc.provenance["content_delivery"] = True
        return False
    verdict = ("failed" if doc.exit_code != 0 or errors else
               ("empty" if not lines else "ok"))
    _finish(doc, verdict, {"lines": len(lines), "errors": len(errors)},
            errors[:20] or None)
    return True

_BUILDERS["script_result"] = _script_result
```

**Тесты:** ok с непустым stdout → digest остаётся, `content_delivery`;
error → answer с ошибками; empty → `verdict: empty`; traceback; exit≠0 без
stderr; длинный вывод.

**Тупик и экономия:** builder не строит answer на успешный непустой stdout
(иначе `ok lines=N` заменил бы digest и лишил агента результата); на failure
— строки ошибок в items; на empty — `verdict: empty`.
**Приёмка:** `PYTHONPATH=$PWD python3 -m pytest -q tests/test_answers.py tests/test_plugin_answers.py --no-cov`.

### T00.2. Wrapper-aware dispatch (P0)

**Приоритет:** P0 · **Зависимости:** нет · **Оценка:** M

**Зачем:** 31.8% токенов — `cd … && …`; существующие плагины не матчатся.

**Файлы:**
- `multi_cli/plugins/_dispatch.py` — `unwrap_wrappers(tokens)`;
- `multi_cli/plugins/_pyplugin.py` — `build_doc(..., match_argv=...)`, `apply(..., match_argv=...)`;
- `multi_cli/plugins/_engine.py` — передача развёрнутого argv;
- `doc/state/11-data-formats.md` — новые `applied`;
- `tests/test_dispatch_unwrap.py` — новый;
- `tests/test_plugin_answers.py` — матчи через обёртки.

**Алгоритм `unwrap_wrappers(tokens) -> (argv, meta)`:**

1. Пока первый токен — известная обёртка, снять её и записать метаданные:
   - `cd DIR &&` → `meta["cwd"]=DIR`, удалить `cd`, `DIR`, `&&`;
   - `env A=B … CMD` → все токены с `=` до первого без `=` → `meta["env"]`,
     удалить их;
   - `timeout N CMD` → `meta["timeout"]=N`;
   - `nohup`/`nice`/`exec` → удалить;
   - `bash -c '…'` / `sh -lc '…'` → токенизировать внутреннюю строку через
     `tokenize`, рекурсивно применить `unwrap_wrappers`.
2. После снятия ведущих обёрток разрезать остаток по `&&`, `||`, `;`, `|`
   и взять первый непустой сегмент — это `argv` для матчинга.
3. Нераспознанная обёртка — вернуть исходные токены; поведение не меняется.

**Запреты (6.2, 6.6):** не менять исполнение команды, не подставлять `cwd`/`env`
в subprocess, не редактировать `exit`/`status`/`timeout`. Shell сам применяет
обёртки. `row["argv"]` остаётся исходным; развёрнутый argv живёт только в
`doc.argv` и в `match()`.

**Новые `applied`:** `unwrap:cd`, `unwrap:env`, `unwrap:timeout`, `unwrap:shell`
(по одному на применённую обёртку, в порядке применения). Описать в
`doc/state/11-data-formats.md`; новых `status`/`state`/`format` не вводить (6.15).

**Тесты:** каждая обёртка; комбинация `cd X && env A=B timeout 10 sh -lc 'sed …'`;
`cd X && echo done` (внутренняя — не команда плагина); `row.argv` не изменился;
exit 124 от `timeout` сохранён; без обёрток — byte-for-byte как раньше.

**Golden:** `cd … && sed`, `env … python3`, `timeout … python3`,
`bash -c 'grep …'`, `python3 --version` (refuse), `git show rev:path`
(content-delivery fallback).

**Тупик и экономия:** разворачивание не должно «съесть» вывод: если плагин
не может разобрать команду, остаётся digest; если transform отказался —
original (T00.3); `skipped_no_answer` без hint запрещён. Экономия — на
служебных строках, не на содержимом.

**Приёмка:** `pytest tests/test_dispatch_unwrap.py tests/test_plugin_answers.py`;
`cd X && sed -n '1,10p' f` → `read/sed`; `cd X && git status` → `git/status`;
`row.argv` исходный; golden без обёрток не изменился.

### T00.3. Refuse-safe answers и content-delivery fallback

**Приоритет:** P0 · **Зависимости:** T00.2 · **Оценка:** S–M

**Зачем:** движок считает «нет ответа» отказом и не публикует view. Это ломает
два случая: (а) широкий префикс + guard (`python3 --version`); (б) `git show
REV:PATH`, где digest — правильная форма, а `history`-ответ вводит в заблуждение.

**Файлы:** `multi_cli/plugins/_pyplugin.py`, `_engine.py`, `_doc.py`,
`tests/test_plugin_answers.py`, `tests/test_git_plugins.py`.

**Правки:**

1. **Refuse-safe (6.27):** если `transform` вернул `doc.refuse(reason)`,
   `_pyplugin.apply` не вызывает `_answers.build`; движок публикует `original`
   (форма `refuse`), `applied.append("refuse:<reason>")`, `state="applied"`.
   Ветка `skipped_no_answer` на такой документ не действует.
2. **Content-delivery fallback (6.24):** новый маркер
   `doc.provenance["content_delivery"]=True`. Если ответ не построен, но маркер
   стоит — движок оставляет digest, `applied.append("answer_kept_digest")`,
   `state="applied"`, `processing.verdict` = `ok|failed` по exit. Это не отказ.

**Тесты:** `python3 --version` → original, без `skipped_no_answer`;
`git show HEAD:README.md` → digest-окно, без `commits=0`;
`git show HEAD` → `history`-ответ как раньше.

**Тупик и экономия:** refuse → original (не пустой row); content-delivery →
digest; `skipped_no_answer` → только вместе с hint, содержащим `--read`/`--expand`/
`stdout.path`. Это главный предохранитель от «команда была, вывода нет».

**Приёмка:** `pytest tests/test_plugin_answers.py tests/test_git_plugins.py`;
`audit_sufficiency --strict` = 0; `git show rev:path` не теряет окно.

### T00.4. Правки конституции (A1, A17)

**Приоритет:** P0 · **Зависимости:** T00.3 · **Оценка:** S

**Файл:** `doc/constitution.md`.

1. **6.17:** после абзаца про обязательный `answers` добавить исключение D4:
   «Единственное исключение — content-delivery домены: `read/*`, `gh/api`,
   `search/*`, `git/grep`, `git/ls-files`. Для них digest — основная форма,
   `answers` не объявляется; audit принимает `answers: none` только по этому
   перечню».
2. **6.24:** уточнить, что content-delivery инвокация (digest — форма ответа)
   не является отказом; `skipped_no_answer` применяется только когда ответ
   невозможен и digest не является формой ответа.

**Тупик и экономия:** D4-whitelist не расширяется на произвольные плагины;
уточнение 6.24 гарантирует digest при content delivery, а `skipped_no_answer`
без hint остаётся запрещённым.

**Приёмка:** `verify_docs` ok; `audit_plugins.py --strict` = 0; текст согласован
с `doc/state/06-plugin-catalog.md`.

### T00.5. Whitelist и проверка доменов в аудите

**Приоритет:** P0 · **Зависимости:** T00.4 · **Оценка:** S

**Файл:** `scripts/audit_plugins.py`.

- `ANSWER_EXEMPT` += `git/grep`, `git/ls-files`.
- Проверить `answers` по доменам 6.18 (ошибка, если slug не соответствует
  домену), с явными исключениями: `search/ls-la` → `inventory`,
  `read/*` → `none`, `git/grep`/`git/ls-files` → `none`.

**Тесты:** `tests/test_audit_plugins.py` — новый плагин с неверным slug даёт
ошибку; exempt-плагин — info.

**Тупик и экономия:** аудит проверяет не только slug, но и «пустой view без
hint» (6.20/6.21) и рекламу пути в `hint_ok` (6.37).

**Приёмка:** `python3 scripts/audit_plugins.py --strict` = 0 на текущем
наборе; новый тест на неверный домен — красный до исправления.

### T00.6. Процедура регистрации плагина (шаблон)

**Приоритет:** P0 · **Зависимости:** нет · **Оценка:** S (выполняется в каждой задаче)

Для каждого нового плагина:

1. Создать папку и `plugin.py`.
2. Добавить имя в `tests/ratchet_known_plugins.json` (алфавитный порядок).
3. Создать `tests/golden/manifests/<domain>__<name>.json` с ≥4 кейсами
   (`input`, `stderr`, `exit`; `view`/`state`/`hint`/`applied` заполняет
   генератор).
4. Создать `tests/samples/<slug>/{input.txt,baseline.json}`; `cmd` в baseline
   обязан матчиться новым плагином; `must_contain` — непустые факты, включая
   решающие строки вывода; `check_fact_recall: true`; экономия ≥20%
   (`len(view)*5 <= len(raw)*4`) и `view.bytes <= source.bytes` (6.23).
5. Добавить строку в `doc/state/06-plugin-catalog.md` в раздел домена.
6. `python3 scripts/gen_plugin_golden.py --update`; проверить diff вручную.
7. Прогнать гейты (см. §4).

**Тупик и экономия:** сэмпл обязан проверять `must_contain` и
`check_fact_recall`; экономия ≥20% не должна достигаться удалением фактов —
иначе ratchet-тест красный.

## 2. Карточки плагинов

### T01. `script/python-file` — `python3 <script>.py`

**Приоритет:** P1 · **Зависимости:** T00.1, T00.3 · **Оценка:** M

**Цель:** 2 612 вызовов / 1.07M токенов (3.77%) `python3 <script>`; вместо
полного чтения — verdict, счётчики и строки ошибок.

**Файлы:**
- `multi_cli/plugins/script/python-file/plugin.py`;
- `tests/golden/manifests/script__python-file.json`;
- `tests/samples/python-script-output/`;
- `tests/ratchet_known_plugins.json`, `doc/state/06-plugin-catalog.md`.

**Атрибуты:**

```python
class ScriptPythonFile(Plugin):
    name = "script/python-file"
    argv_prefix = ("python3", "*")
    exclude_argv = ("-c", "-m")
    answers = "script_result"
    streams = "both"
    handles_failure = True
    on_empty = "warn"
    caption = "python script output summary"
    hint = "полный вывод: stdout.path; traceback: stderr.path"
    hint_ok = "script finished; output summarized"
```

**transform:**

1. Guard: `argv[1]` начинается с `-` или не заканчивается на `.py` →
   `return doc.refuse("not a script file")` (T00.3).
2. Digest: первая строка-факт `lines: N errors: M`, затем `doc.head_tail(100, 20)`;
   если stderr непуст — `== stderr ==` + последние 20 строк; `truncate_lines(300)`.
   Заголовок нужен, чтобы ratchet-сэмпл проверял счётчики, а не только хвост.
3. Ответ строит `_answers._script_result` (T00.1). При exit 0 и непустом
   stdout builder ставит `content_delivery` и **не** строит answer — digest
   остаётся (6.20). При ошибке — answer с `counts lines/errors` и строками
   ошибок; при пустом stdout — `verdict: empty`.

**Ответ:** `_script_result`: counts `lines=N errors=M`; items — только строки
ошибок; `where` при усечении. Успех с выводом — digest, не answer.

**Тупик и экономия:** успех с выводом → digest 100+20 (середина — с маркером
omitted), полный вывод доступен по `stdout.path` из `hint`; падение → answer
с ошибками и `stderr.path`; пусто → `verdict: empty`. Экономия >20% — за счёт
служебного шума и хвоста, `must_contain` — `lines=`, `errors=` и ключевые
строки stdout из head/tail.

**Golden (≥6):** small (10 строк, exit 0) / large (500 строк, exit 0) /
empty (exit 0) / error (exit 1 + traceback) / `--version` (refuse) /
`-c` (не матчится, exclude).

**Ratchet:** `input.txt` — 400–600 строк stdout; digest 100+20 → экономия >20%;
`must_contain`: `lines=`, `errors=`.

**Тесты:** guard refuse; exit 0/1; traceback в stderr; пустой stdout;
длинный вывод; ANSI; sufficiency (ответ без `stdout.path`).

**Приёмка:** карточные гейты + `pytest tests/test_ratchet.py -k python-script-output`.

### T02. `script/bash-file` — `bash <script>.sh`

**Приоритет:** P1 · **Зависимости:** T00.1, T00.3 · **Оценка:** S

**Цель:** 592 вызова / 361K токенов проектных `.sh`.

**Файлы:** `multi_cli/plugins/script/bash-file/plugin.py`, golden
`script__bash-file.json`, сэмпл `bash-script-output/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("bash","*")`, `exclude_argv=("-c",)`,
`answers="script_result"`, `streams="both"`, `handles_failure=True`,
`on_empty="warn"`, `caption="bash script output summary"`,
`hint="полный вывод: stdout.path; stderr: stderr.path"`,
`hint_ok="script finished; output summarized"`.

**transform:** guard — `argv[1]` заканчивается на `.sh`/`.bash`, иначе
`doc.refuse("not a script file")`; далее как T01 (digest 100+20, stderr tail;
успех с выводом → digest, answer только при ошибке/пустоте).

**Ответ:** `_script_result`: counts `lines=N errors=M`; items — строки ошибок.

**Тупик и экономия:** успех с выводом → digest + `stdout.path` в `hint`;
падение → answer с ошибками; пусто → `verdict: empty`. `must_contain` —
`lines=`, `errors=`, ключевые строки stdout.

**Golden:** ok / error / empty / `bash -c` (не матчится) / `.sh` без вывода.

**Ratchet:** 400+ строк stdout; `must_contain`: `lines=`, `errors=`.
**Приёмка:** общие гейты.

### T03. `script/pwsh-file` — `pwsh -File <script>.ps1`

**Приоритет:** P1 · **Зависимости:** T00.1, T00.3 · **Оценка:** M

**Цель:** 547 вызовов / 199K токенов `pwsh`/`powershell`.

**Файлы:** `multi_cli/plugins/script/pwsh-file/plugin.py`, golden
`script__pwsh-file.json`, сэмпл `pwsh-script-output/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("pwsh","*")`, `answers="script_result"`,
`streams="both"`, `handles_failure=True`, `on_empty="warn"`,
`caption="powershell script output summary"`,
`attributes={"action": "Action", "task": "TaskNumber", "branch": "ReleaseBranch"}`,
`hint="полный вывод: stdout.path; stderr: stderr.path"`,
`hint_ok="script finished; output summarized"`.

**transform:** guard — наличие `-File`, иначе `doc.refuse("not a script file")`;
digest 100+20 + stderr tail; ответ `_script_result` (успех с выводом → digest,
answer только при ошибке/пустоте); `attrs` отражаются в `applied` как
`attr:action`, `attr:task`, `attr:branch` (6.12).

**Ответ:** `_script_result`: counts `lines=N errors=M`; items — строки ошибок;
attrs — в `applied`.

**Тупик и экономия:** успех с выводом → digest + `stdout.path`; падение →
answer с ошибками; пусто → `verdict: empty`. `must_contain` — `lines=`,
`errors=`, ключевые строки stdout, `attr:action`.

**Golden:** ok / error / empty / `-Command` (refuse) / JSON-вывод.

**Ratchet:** 400+ строк; `must_contain`: `lines=`, `errors=`.
**Приёмка:** общие гейты.

### T04. `php` — generic PHP-скрипты

**Приоритет:** P1 · **Зависимости:** T00.1, T00.3 · **Оценка:** S–M

**Цель:** 480 вызовов / 179K токенов; generic-ответ без специализации.

**Файлы:** `multi_cli/plugins/php/plugin.py`, golden `php.json`, сэмпл
`php-script-output/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("php",)`, `answers="script_result"`,
`streams="both"`, `handles_failure=True`, `on_empty="warn"`,
`caption="php script output summary"`,
`hint="полный вывод: stdout.path; stderr: stderr.path"`,
`hint_ok="script finished; output summarized"`.

**transform:** guard — `argv[1]` существует, не начинается с `-` и содержит
`.php` или `/`; иначе `doc.refuse("not a script file")` (`php -v`, `-m`,
`--ini`). Digest 100+20 + stderr tail; ответ `_script_result` (успех с
выводом → digest, answer только при ошибке/пустоте).

**Ответ:** `_script_result`: counts `lines=N errors=M`; items — строки ошибок.

**Тупик и экономия:** успех с выводом → digest + `stdout.path`; падение →
answer с ошибками; пусто → `verdict: empty`. `must_contain` — `lines=`,
`errors=`, ключевые строки stdout.

**Golden:** ok / error / empty / `php -v` (refuse) / `tools/phpunit.php`
(generic, без разбора тестов).

**Ratchet:** 400+ строк; `must_contain`: `lines=`, `errors=`.
**Приёмка:** общие гейты.

### T05. `test/unittest` — `python -m unittest`

**Приоритет:** P2 · **Зависимости:** T00.1 · **Оценка:** S–M

**Цель:** 253 вызова / 166K токенов; verdict + счётчики + падения.

**Файлы:** `multi_cli/plugins/test/unittest/plugin.py`, golden
`test__unittest.json`, сэмпл `unittest-failures/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("*","-m","unittest")`,
`answers="verdict_failures"`, `streams="both"`, `handles_failure=True`,
`on_empty="warn"`, `caption="unittest summary and failures"`,
`hint="подробно: -v; один тест: python -m unittest module.Class.test"`,
`hint_ok="tests passed; no output to inspect"`.

**transform:** digest — сохранить `Ran N tests`, `OK`/`FAILED`, блоки
`FAIL:`/`ERROR:` и первые строки traceback; убрать точки прогресса.

**Ответ:** `_answers._failures`, новая ветка `kind="unittest"`:
`passed` из `Ran N tests` при `OK`; `failed` из `FAILED (failures=F, …)`;
`errors` из `errors=E`; `skipped` из `skipped=N`; items — `FAIL:`/`ERROR:` +
traceback head.

**Golden:** OK / FAIL / ERROR / import-error / `-q` / пустой discovery.
**Ratchet:** 300+ тестов с 20 падениями; `must_contain`: `passed=`, `failed=`,
`FAIL:`.
**Тупик и экономия:** успех → answer `passed=N failed=0` (результата теста
достаточно, digest можно заменить); падение → answer с `FAIL:`/`ERROR:` и
traceback head, `where` при усечении; пусто → `verdict: empty`; stderr не
теряется (`handles_failure`). Экономия — на прогресс-строках, не на падениях.
**Приёмка:** общие гейты + `audit_sufficiency --strict`.

### T06. `git/grep` — `git grep`

**Приоритет:** P2 · **Зависимости:** T00.4, T00.5 · **Оценка:** S

**Цель:** 235 вызовов / 164K токенов; digest-группы по файлам, без answer (D4).

**Файлы:** `multi_cli/plugins/git/grep/plugin.py`, golden `git__grep.json`,
сэмпл `git-grep-matches/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("git","grep")`, `answers=None`,
`streams="both"`, `handles_failure=True`, `on_empty="warn"`,
`caption="git grep matches grouped by file"`,
`hint="полный список: stdout.path; счётчик: git grep -c"`,
`hint_ok="matches grouped by file; nothing else to read"`.

**transform:** `doc.group_by_lines(r"^([^:]+):")`, `truncate_lines(300)`;
заголовок группы — `path (N)`; при пустом выводе — digest пуст, hint
(`git grep -c`, `--include`).

**Ответ:** не строится (`answers: none`, D4); digest — группы по файлам.

**Golden:** совпадения / нет совпадений (exit 1) / rev / ошибка (exit 2).
**Ratchet:** 300+ совпадений в 40 файлах; `must_contain`: `path`, `(`.
**Тупик и экономия:** нет совпадений (exit 1, пусто) → пустой digest + hint
(`git grep -c`, `--include`), читать нечего; совпадения → digest-группы, при
усечении — маркер и `stdout.path` в `hint`; ошибка (exit 2) → digest с stderr.
Ответ не строится (D4), поэтому digest обязан сохранить все группы до cap.
**Приёмка:** общие гейты; golden без `expect_answer` (exempt).

### T07. `docker/exec` — `docker exec`

**Приоритет:** P2 · **Зависимости:** T00.1 · **Оценка:** S–M

**Цель:** 790 вызовов / 165K токенов; verdict внутренней команды + ошибки.

**Файлы:** `multi_cli/plugins/docker/exec/plugin.py`, golden
`docker__exec.json`, сэмпл `docker-exec-output/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("docker","exec")`, `answers="inventory"`,
`streams="both"`, `handles_failure=True`, `on_empty="warn"`,
`caption="docker exec result and errors"`,
`hint="полный вывод: stdout.path; stderr: stderr.path"`,
`hint_ok="inner command finished; output summarized"`.

**transform:** контейнер — первый не-флаг после `exec`; digest — первая строка
`container=<name> exit=<code> lines=<N> errors=<M>`, затем stdout tail 80+20 +
stderr tail 20. При exit 0 и непустом stdout — `content_delivery=True`
(digest остаётся, answer не строится: stdout внутренней команды — сам
результат). При ошибке/пустоте — answer:

```python
counts = {"exit": doc.exit_code, "lines": <non-empty stdout>, "errors": <error lines>}
items = [f"container={name}"] + error_lines[:10] + key_stdout_lines[:10]
doc.answer("failed" if doc.exit_code else "empty", counts, items, where)
```

**Ответ:** `inventory`: counts `exit=N lines=M errors=K`; items — `container=…`, строки ошибок, ключевые строки stdout.

**Golden:** ok / inner-error / container-not-running / `-i` + pipes.
**Ratchet:** 300+ строк внутренней команды; `must_contain`: `container=`,
`exit=`.
**Тупик и экономия:** успех с выводом → digest + `stdout.path` (не answer
`exit=0 lines=N`); падение → answer с `container=`, строками ошибок и
ключевым stdout; пусто → `verdict: empty`. Экономия — на хвосте, не на
ошибках.
**Приёмка:** общие гейты.

### T08. `sys/wc` — `wc`

**Приоритет:** P2 · **Зависимости:** нет · **Оценка:** S

**Цель:** 272 вызова / 159K токенов; счётчики по файлам.

**Файлы:** `multi_cli/plugins/sys/wc/plugin.py`, golden `sys__wc.json`,
сэмпл `wc-many-files/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("wc",)`, `answers="inventory"`, `streams="both"`,
`handles_failure=True`, `on_empty="warn"`, `caption="wc line word byte counts"`,
`hint="полный список: stdout.path; только итог: wc -l --total=only"`,
`hint_ok="counts complete; nothing else to read"`.

**transform:** parse `LINES WORDS BYTES FILE` / `LINES FILE`; stdin — без имени;
counts `files/lines/words/bytes`; items `file=<path> lines=N words=… bytes=…`.

**Ответ:** `inventory`: counts `files=N lines=M words=K bytes=B`; items — `file=<path> lines=N words=… bytes=…`.

**Golden:** один файл / несколько / stdin / missing (exit 1).
**Ratchet:** 200 файлов; `must_contain`: `files=`, `lines=`.
**Тупик и экономия:** ≤20 файлов → answer содержит все строки; >20 →
`omitted` + `where` (полный список доступен); missing → `verdict: failed` +
stderr. Экономия — на повторяющихся путях, не на счётчиках.
**Приёмка:** общие гейты.

### T09. `test/node-test` — `node --test`

**Приоритет:** P2 · **Зависимости:** T00.1 · **Оценка:** S

**Цель:** 87 вызовов / 85K токенов; TAP/spec/dot.

**Файлы:** `multi_cli/plugins/test/node-test/plugin.py`, golden
`test__node-test.json`, сэмпл `node-test-failures/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("node","--test")`, `answers="verdict_failures"`,
`streams="both"`, `handles_failure=True`, `on_empty="warn"`,
`caption="node test summary and failures"`,
`hint="полный отчёт: stdout.path; один тест: --test-name-pattern"`,
`hint_ok="tests passed; no output to inspect"`.

**transform:** сохранить `# tests/# pass/# fail/# skipped`, `not ok` строки,
diagnostic; убрать dot-прогресс.

**Ответ:** `_answers._failures`, ветка `kind="node-test"`: TAP summary,
fallback к `ok`/`not ok`; counts `passed/failed/skipped/errors`; items —
`not ok` + diagnostic.

**Golden:** TAP / spec / dot / fail.
**Ratchet:** 300+ тестов с 15 падениями; `must_contain`: `pass=`, `fail=`,
`not ok`.
**Тупик и экономия:** успех → counts (результата достаточно); падение →
`not ok` + diagnostic, `where` при усечении; пусто → `verdict: empty`.
Экономия — на dot-прогрессе, не на падениях.
**Приёмка:** общие гейты.

### T10. `sys/ps` — `ps`

**Приоритет:** P2 · **Зависимости:** нет · **Оценка:** S

**Цель:** 83 вызова / 91K токенов; p95 8.8K — digest cap 50.

**Файлы:** `multi_cli/plugins/sys/ps/plugin.py`, golden `sys__ps.json`,
сэмпл `ps-many-processes/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("ps",)`, `answers="inventory"`, `streams="both"`,
`handles_failure=False`, `on_empty="warn"`,
`caption="ps process table and top cpu"`,
`hint="полная таблица: stdout.path; конкретный pid: ps -p <pid>"`,
`hint_ok="processes listed; top rows included"`.

**transform:** заголовок → колонки; digest cap 50 + маркер; ответ:
`counts: processes=N`; items top-20 `pid=… cpu=… mem=… cmd=…`; `where` при
усечении.

**Ответ:** `inventory`: counts `processes=N`; items — top-20 `pid=… cpu=… mem=… cmd=…`; `where` при усечении.

**Golden:** `-eo` / `--sort` / `aux` / пусто.
**Ratchet:** 200+ процессов; `must_contain`: `processes=`, `pid=`.
**Тупик и экономия:** ≤20 процессов → answer содержит все; >20 → `where`
(полный список в digest/spill), top-CPU/MEM — в items. Пусто →
`verdict: empty`. Экономия — на «прочих» процессах, не на топе.
**Приёмка:** общие гейты.

### T11. `docker/compose` — `docker compose`

**Приоритет:** P2 · **Зависимости:** T00.1 · **Оценка:** S–M

**Цель:** 53 вызова / 43K токенов; состояние сервисов.

**Файлы:** `multi_cli/plugins/docker/compose/plugin.py`, golden
`docker__compose.json`, сэмпл `docker-compose-ps/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("docker","compose")`, `answers="inventory"`,
`streams="both"`, `handles_failure=True`, `on_empty="warn"`,
`caption="docker compose service states"`,
`hint="логи: docker compose logs; состояние: docker compose ps"`,
`hint_ok="service states listed; nothing else to read"`.

**transform:** parse `Container <name> <State>`, `Running`, `Healthy`,
`Exited`; counts `services/started/failed`; items
`service=<name> state=<state>`.

**Ответ:** `inventory`: counts `services=N started=M failed=K`; items — `service=<name> state=<state>`.

**Golden:** up / down / ps / logs / error.
**Ratchet:** 30+ сервисов; `must_contain`: `services=`, `service=`.
**Тупик и экономия:** ≤20 сервисов → answer содержит все состояния; >20 →
`omitted` + `where`; ошибка → `verdict: failed` + строки stderr. Экономия —
на повторяющихся `Container …` строках.
**Приёмка:** общие гейты.

### T12. `sys/diff` — `diff`

**Приоритет:** P2 · **Зависимости:** нет · **Оценка:** S

**Цель:** 28 вызовов / 41K токенов; hunks и счётчики.

**Файлы:** `multi_cli/plugins/sys/diff/plugin.py`, golden `sys__diff.json`,
сэмпл `diff-large/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("diff",)`, `answers="inventory"`, `streams="both"`,
`handles_failure=False` (exit 1 — норма), `on_empty="warn"`,
`caption="diff hunk and line counts"`,
`hint="полный diff: stdout.path; без контекста: diff -U0"`,
`hint_ok="diff summarized; changes preserved"`.

**transform:** parse `NcN`, `NaN,N`, `NdN`, `<`/`>`; counts `hunks/added/deleted`.
Digest начинается строкой `hunks=N added=M deleted=K`, затем сам diff (cap +
маркер). При наличии различий (exit 1) и непустом diff — `content_delivery=True`:
digest остаётся, answer не строится (содержимое diff — сам результат).
Answer — только для пустого diff (exit 0) и ошибки (exit 2):
`items` — `hunk=<n> added=<a> deleted=<d>` или строки ошибки.

**Ответ:** `inventory`: counts `hunks=N added=M deleted=K`; items — `hunk=<n> added=<a> deleted=<d>`.

**Golden:** различия (exit 1) / одинаковы (exit 0) / missing (exit 2).
**Ratchet:** 200+ строк diff; `must_contain`: `hunks=`, `added=`.
**Тупик и экономия:** различия → digest + `stdout.path` (не answer только со
счётчиками); одинаковы → `verdict: empty`; missing → `verdict: failed` +
stderr. Экономия — на служебных строках, не на изменениях.
**Приёмка:** общие гейты.

### T13. `git/ls-files` — `git ls-files`

**Приоритет:** P2 · **Зависимости:** T00.4, T00.5 · **Оценка:** S

**Цель:** 61 вызов / 10K токенов; список путей, без answer (D4).

**Файлы:** `multi_cli/plugins/git/ls-files/plugin.py`, golden
`git__ls-files.json`, сэмпл `git-ls-files-many/`, реестр/каталог.

**Атрибуты:** `argv_prefix=("git","ls-files")`, `answers=None`,
`streams="both"`, `handles_failure=False`, `on_empty="warn"`,
`caption="git ls-files path list"`,
`hint="полный список: stdout.path; изменённые: git ls-files --modified"`,
`hint_ok="paths listed; nothing else to read"`.

**transform:** путь на строку, `truncate_lines(300)`, маркер omitted;
`--modified`/`--others` — заголовки секций.

**Ответ:** не строится (`answers: none`, D4); digest — путь на строку.

**Golden:** все / `--modified` / `--others` / пусто.
**Ratchet:** 500+ путей; `must_contain`: `src/`, `tests/`.
**Тупик и экономия:** ≤300 путей → digest полный; >300 → маркер omitted +
`stdout.path` в `hint`; пусто → `verdict: empty`. Ответ не строится (D4),
поэтому digest обязан сохранить пути до cap.
**Приёмка:** общие гейты; golden без `expect_answer`.

## 3. P3 — digest-апгрейды существующих плагинов

Эти задачи не вводят `answers` (D4). Каждая меняет digest и требует
byte-for-byte обновления golden явным коммитом.

### T20. `read/sed`: окна и chained-диапазоны

**Файлы:** `multi_cli/plugins/read/sed/plugin.py`, golden `read__sed.json`.
**Что сделать:** в digest добавить маркеры `window: A-B`, `lines: N`,
`eof: yes|no`, `omitted: N`, `next: A+K`; chained `---;` — отдельные блоки
`window 1`, `window 2`. **Golden:** `1,200p`, `1,$p`, `/pat/,/pat/`, EOF,
missing (exit 2). **Оценка:** S–M.

**Тупик и экономия:** digest сохраняет окно целиком; при усечении —
`omitted` + `next:` и `stdout.path` в `hint`; EOF явный (`eof: yes`);
missing (exit 2) — ошибка в stderr, не пустое окно. Answer не строится
(D4), поэтому окно не может быть заменено на `counts`.

**Приёмка:** golden обновлён явно (`gen_plugin_golden.py --update`),
`test_manifest_golden.py` зелёной; окно в digest содержит `window:` и `lines:`.

### T21. `search/grep`, `search/rg`: контекст и счётчики

**Файлы:** `search/grep/plugin.py`, `search/rg/plugin.py`, golden.
**Что сделать:** заголовок группы `path (N)`, контекст `-A/-B/-C` с `--`,
cap + omitted; без answer. **Golden:** `-n`, `-A 3`, `-l`, `-c`, no-match
(exit 1), error (exit 2). **Оценка:** M.

**Тупик и экономия:** нет совпадений → пустой digest + hint (`grep -c`),
читать нечего; совпадения — группы и контекст сохраняются до cap, при
усечении — маркер и `stdout.path`; ошибка regex (exit 2) — stderr в digest.
Answer не строится (D4).

**Приёмка:** golden обновлён явно; `search/grep`/`rg` не объявляют `answers`
(D4); `audit_sufficiency --strict` = 0.

### T22. `read/cat`, `read/head`, `read/tail`: окна и нумерация

**Файлы:** соответствующие `plugin.py`, golden.
**Что сделать:** маркеры окна, `-n` сохраняет нумерацию, `tail -f` исключить.
**Golden:** small / large / binary / `-n` / missing. **Оценка:** S.

**Тупик и экономия:** окно и маркеры усечения в digest; `-n` сохраняет
номера; binary не режется по строкам (иначе теряются данные); missing —
ошибка stderr + hint `--read`; полный файл доступен по `stdout.path`.

**Приёмка:** golden обновлён явно; `-n` сохраняет нумерацию; binary не
режется по строкам.

### T23. `search/find`, `search/ls`: типы и листинг

**Файлы:** `search/find/plugin.py`, `search/ls/plugin.py`, golden.
**Что сделать:** find — `total/files/dirs`, cap 200, permission denied →
`verdict: partial` (errors); ls — парсер `ls-la` для `-l`/`-la`.
**Golden:** `-name`, `-type`, `-maxdepth`, permission; plain, `-l`, `-la`,
empty. **Оценка:** M.

**Тупик и экономия:** пути сохраняются до cap 200, дальше `omitted` +
`stdout.path`; permission denied — `verdict: partial` и строка stderr, а не
пустой список; `ls -la` отдаёт inventory, обычный `ls` — имена + счётчики.

**Приёмка:** golden обновлён явно; permission denied даёт `verdict: partial`,
а не пустой результат.

### T24. `git/diff`, `git/log`: `--stat`, `--check`, `-L`

**Файлы:** `git/diff/plugin.py`, `git/log/plugin.py`, `_answers.py`.
**Что сделать:** `--stat` — counts по файлам; `--check` — items
`<path>:<line> trailing whitespace`, verdict failed при exit 1; `-L` —
items с диапазоном. **Golden:** обычный / `--stat` / `--check` / `-U0` /
binary; `--oneline` / `-L` / `--stat` / пусто. **Оценка:** M.

**Тупик и экономия:** содержимое diff остаётся в digest; answer `change_set`
публикуется только если не проигрывает digest (6.23), иначе `where` указывает
на полный diff; `--check` при exit 1 — `verdict: failed` + path:line;
`-L` сохраняет диапазон. Потеря строк diff без `where` — дефект.

**Приёмка:** golden обновлён явно; `--check` при exit 1 даёт `verdict: failed`
и items с путём/строкой.

### T25. `git/show`: исправление `REV:PATH`

**Файлы:** `git/show/plugin.py`, `_engine.py` (T00.3), golden.
**Что сделать:** для `REV:PATH` ставить `doc.provenance["content_delivery"]=True`;
digest-окно остаётся, ответ `history` не строится. **Golden:** `rev:path` /
commit / `--stat` / missing (exit 128). **Оценка:** S.

**Тупик и экономия:** `rev:path` — digest-окно файла (не `commits=0`);
полный файл — `stdout.path`; commit-форма — `history`-ответ как раньше;
missing (exit 128) — stderr + hint. Answer не подменяет содержимое.

**Приёмка:** golden обновлён явно; `rev:path` сохраняет digest-окно;
ответ `history` не появляется для файловой формы.

## 4. Порядок, зависимости и приёмка

**Порядок:** T00.1 → T00.2 → T00.3 → T00.4 → T00.5 → T01–T04 (P1) →
T05–T13 (P2) → T20–T25 (P3).

**Граф зависимостей:**

```text
T00.1 ─┬─ T01 T02 T03 T04 T05 T07 T09 T11
T00.2 ─┴─ T00.3 ─┬─ T25
T00.4 ─ T00.5 ─┬─ T06 T13
              └─ T00.3
```

**Общая приёмка этапа:**

```bash
PYTHONPATH=$PWD python3 -m pytest -q --no-cov
PYTHONPATH=$PWD python3 scripts/audit_plugins.py --strict
PYTHONPATH=$PWD python3 scripts/audit_sufficiency.py --strict
PYTHONPATH=$PWD python3 scripts/gen_plugin_golden.py --check
PYTHONPATH=$PWD python3 scripts/verify_docs.py
bash ./multi-exec.sh --help; echo "rc=$?"
```

**Критерии:**

1. Все новые плагины проходят ratchet-тест (`test_new_plugins_require_nonvacuous_ratchet`).
2. `audit_plugins --strict` = 0: `answers`/`caption`/`on_empty`/golden у всех.
3. `audit_sufficiency --strict` = 0: ответ достаточен без `stdout.path`.
4. Coverage новых модулей 100%.
5. Byte-for-byte golden обновлён только явными коммитами.
6. Повторный замер `F`/`realized` на новом окне — в `benchmark/kilo-command-coverage.md`.
