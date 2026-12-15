# Snip — детерминированные YAML-фильтры для 100+ команд

**Слой:** 1 (CLI output). **Репо:** [edouard-claude/snip](https://github.com/edouard-claude/snip).

## Технологии

- Локальные **YAML-описания фильтров** на каждую команду: шаблоны строк, правила группировки, трuncation — без LLM и без сети.
- Интеграция в контур агента (хук/обвязка), детерминированно: одинаковый вход → одинаковый выход.
- Философия «очень простая и лёгкая»: минимум движущихся частей вместо универсального движка.

## Плюсы

- Прозрачность: YAML-правило можно прочитать глазами и поправить за минуту (у rtk — YAML-стратегии, у Token-Saver — код процессора).
- Ноль зависимостей от моделей, стабильная стоимость.
- Охват 100+ команд из коробки.

## Минусы

- Заявленная экономия **во многом не верифицирована независимо** ([computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)) — класс evidence: first-party, слабый.
- Нет (по описанию) ratio-gate/critical-line recovery уровня Token-Saver и нет dedup-референсов sqz.
- Мало данных по интеграции с конкретными харнессами.

## Доказательства

- first-party: заявки на сайте/репо; independent — не найдены.

## Сравнение с multi-cli

Близок нам по духу (детерминизм, без LLM), но: у нас уже есть spill+sha256, BM25-поиск, батчинг, hints/errlog — у Snip их нет; у Snip есть per-command фильтры — у нас нет. YAML-описания Snip — готовый формат для наших `multi-cli.json`-профилей (см. [03](../03-gaps-and-recommendations.md)).

**Что взять:** саму идею декларативных per-command правил в YAML как конфигурации multi-cli (не кода).

**Источники:** [GitHub snip](https://github.com/edouard-claude/snip) · [computalis](https://www.computalis.cc/p/token-saving-tools-for-coding-agents)

## Кодовый разбор (декабрь 2026, исходники `edouard-claude/snip`, Go)

Клон `references/rivals/snip` (Go, `internal/{filter,engine,discover,learn,tee,tracking,trust,verify,hookaudit,economics}`; YAML-фильтры в `filters/*.yaml`, 133 штуки — см. `SOURCES.md`).

**Схема YAML-фильтра** (`filter/types.go`):
```yaml
match: {command: cargo, subcommand: check, exclude_flags: [], require_flags: []}  # флаго-зависимый матч
inject: {args: ["-json"], defaults: {...}, skip_if_present: [...]}                 # ДЕКЛАРАТИВНАЯ перезапись!
streams: [stdout, stderr]                                                          # какой поток обрабатывать
pipeline: [{action: keep_lines, pattern: "..."}, {action: head, n: 50, overflow_msg: "..."},
           {action: on_empty, message: "ok (no errors)"}]
tests: [{name: "...", input: "...", expected: "..."}]                              # golden внутри фильтра
on_error: "passthrough"                                                            # fail-open декларативно
```

**20 встроенных actions** (`filter/actions.go`): `keep_lines, remove_lines, truncate_lines, truncate_bytes, strip_ansi, head, tail, group_by, dedup, json_extract, json_schema, ndjson_stream, regex_extract, state_machine, aggregate, format_template, compact_path, replace, match_output, on_empty`.
- **`state_machine` в YAML** — states `{until/keep/next}` regex-переходы: **state-machine парсеры (pytest!) декларативны**, Python-код не нужен.
- **`aggregate: {name: regex}`** — счётчики по именованным паттернам → `N×pattern`.
- **`inject.skip_if_present`** — формализованный conflict-детект для rewrite («не отменять волю пользователя»).
- `format_template` — шаблон итога (text/template).

**Прочее:** `economics/tiers.go` — прайс-лист тиров ($/1M: Haiku 1, Sonnet 3, Opus 5, Fable 10) → **`gain --quota` считает сэкономленные токены в долларах** (настраиваемо); `learn` — сканирует session-файлы Claude, извлекает команды + `resultIsError/isNotRun` → **coverage-анализ: какие команды агенты реально гоняют и где фильтров не хватает**; `TrackUnfiltered` — учёт проходящих мимо команд; `tee`/`trust`/`verify`/`hookaudit` — спилл, доверие к хукам, проверка установки.

**Что взяли в plan:** line-ops + `tests:` + `on_empty` в манифесте (formats §3), `inject.skip_if_present` как поле (formats §3), state_machine в YAML вместо Python (04), coverage-анализ → метрики `--gain` (01/06).
