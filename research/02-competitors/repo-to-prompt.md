# Repo-to-prompt: Repomix, gitingest, code2prompt (+ files-to-prompt)

**Слой:** 3 (repo → prompt). Инструменты «положить репозиторий в один промпт» — противоположность дедупликации, но важный класс: их поведение и ловушки нужно знать.

## Сравнительная таблица (данные независимых замеров)

| Инструмент | Звёзды | Токены на ~10K-строчный репо | Ядро | Особенности |
|------------|--------|------------------------------|------|-------------|
| **Repomix** ([yamadashy/repomix](https://github.com/yamadashy/repomix)) | 23K | 50K–500K (full dump) | Node CLI/web/MCP | `--compress` = tree-sitter: оставляет сигнатуры, режет тела; `--token-count-tree`, `--remove-comments` |
| **gitingest** | 14K | 50K–500K | Web + CLI (Python) | синхронный digest URL; tiktoken-подсчёт; `--token` для приватных |
| **code2prompt** | 7K | 50K–500K | Rust CLI/SDK/MCP | **шаблоны** вывода (свой layout для повторяющихся задач) |
| **files-to-prompt** | 2.6K | 50K–500K | Python CLI | конкат в XML |

Замер FileConcat на **60 репозиториях** (median bundle / vs самый дешёвый на том же репо / p90):

| Инструмент | Median | vs cheapest | p90 |
|------------|--------|-------------|-----|
| FileConcat | 160K?* | 1.0× | 1.19× |
| Repomix | 239 861 | 1.21× | 1.90× |
| gitingest | 258 790 | 1.04× | 2.11× |
| code2prompt | 432 539 | 1.40× | 3.83× (worst 16.4×) |

\* цифры — по таблице обзора; главное: **дефолты сильно различаются**, сравнение нужно делать одним токенизатором.

## Ключевые факты и ловушки

- **Repomix `--compress` нестабилен по языкам:** независимый замер на Nuxt-проекте: TypeScript **−79%** (133 146 → 28 402), но Vue SFC **+30%** (72 298 → 94 096 — шаблон повторялся фрагментами); суммарно −40%, а не заявленные ~70% ([balazscsorba](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)).
- Vendor/скрытые каталоги: у одного инструмента 90.4% бандла был vendored код (FileConcat, KDE ghostwriter) — нужен дефолтный exclude `vendor/third_party`.
- Wrapper-накладные: 24–364 токена на бандл (0.17% от median) — несущественны.
- **Токены full-dump 50–500K vs repo-map aider 1–4K** — разница в 2 порядка.

## Плюсы класса

- Простота, «всё и сразу», пригодно для разовых задач (review, генерация доков).
- Универсальность языков без индексов.

## Минусы класса

- Жгут токены и окно контекста на средних репо; часто просто не влезают.
- Нет структурного интеллекта — агенту всё равно приходится парсить.
- Повторные бандлы в multi-turn = квадратичная потеря (см. Paritok).

## Сравнение с multi-cli

multi-cli — антипод: не «всё репо в контекст», а «точечный запрос + дерево + BM25 top-N». Наш выигрывает на 1–4K против 50–500K. Единственное, что стоит позаимствовать — **tree-sitter-сжатие как опция** (`--format symbols`) и exclude-дефолты для vendor.

**Источники:** [stacklit discussion (сравнение)](https://github.com/glincker/stacklit/discussions/13) · [repo2txt: 8 лучших](https://repo2txt.com/blog/best-github-repo-to-text-tools/) · [FileConcat: 60 репо](https://fileconcat.com/blog/repomix-vs-gitingest-vs-code2prompt) · [balazscsorba top-20](https://balazscsorba.com/blog/token-saving-tools-coding-agents-top-20)

## Кодовый разбор (декабрь 2026, исходники `yamadashy/repomix`, TypeScript)

Клон `.rivals-src/repomix`; разобран `src/core/file/*`.

- **StripCommentsManipulator** — языко-специфичные манипуляторы вырезания комментариев: `CssManipulator`, `HashCommentManipulator` (yaml/shell), `SfcManipulator` (Vue), с сохранением директив (`/*! … */`), CSS hex-цветов и JS private fields — **комментарии режутся по-разному на языках, а не одним regex**.
- **fileSearch** — include/exclude-паттерны с учётом ignore-правил (возвращает полный набор файлов, затем фильтрует); **fileTreeGenerate** — multi-root дерево секциями.
- **Security check** (по умолчанию включён): **Secretlint** сканирует пакет на секреты и показывает предупреждения после сборки — «положить репо в промпт» обязано предупреждать об утечках.
- Конфиг: `security.enableSecurityCheck=true` по умолчанию; использование как библиотеки + MCP.

**Что в multi-cli:** (1) safe-list секретов — уже наш; **предупреждение при обнаружении** в выводе (не молча) — в `--expand`/метриках; (2) комментарии — отдельные манипуляторы на языке (P2 для generic `strip-comments`, опция tamp).
