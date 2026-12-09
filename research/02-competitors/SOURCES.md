# 02b. Исходники конкурентов: карта клонов для разбора кода

**Дата установки:** 2026-12-09 · **Корень:** `references/rivals/` — **включены в ветку** (коммитятся).
Каждый проект — в своей папке; вложенный `.git` удалён (иначе git добавил бы gitlink вместо файлов).
Commit исходного репозитория на момент установки — в таблице ниже.

```bash
# обновить один клон (пересоздать: история не хранится)
rm -rf references/rivals/<name>
git clone --depth 1 <url> references/rivals/<name>
rm -rf references/rivals/<name>/.git
git add references/rivals/<name>
```

## Установленные клоны (12)

| Каталог | Репозиторий | Commit | Дата | Язык | Файлов | Размер | Где смотреть |
|---|---|---|---|---|---|---|---|
| `rtk` | `rtk-ai/rtk` | `15bbde2` | 2026-12-06 | Rust | 1038 | 22M | `engine/builtin` (TOML-фильтры), `src/{filters,hooks,learn,parser,discover}`, `src/llm_proxy.rs`, `proxy/`, `plugin/` |
| `token-saver` | `ppgranger/token-saver` | `bc05857` | 2026-11-05 | Python | 253 | 3.0M | `src/engine.py`, `src/processors/`, `src/chain_utils.py`, `src/command_policy.py` (denylist), `src/delta*.py`, `src/quality_cli.py`, `src/replay.py`, `hooks/` |
| `agentgrep` | `winterrx/agentgrep` | `3dc6b35` | 2026-09-28 | Rust | 70 | 841K | `src/`, `tests/`, `fixtures/{discovery,traces}` (parity-гейты, drain-then-decide) |
| `sqz` | `ojuschugh1/sqz` | `68cccfb` | 2026-11-12 | Rust | 321 | 14M | `sqz_engine/src` (104 `.rs` — движок), `sqz-mcp/`, `presets/`, `python/`, `extension/` |
| `snip` | `edouard-claude/snip` | `e600de4` | 2026-12-02 | Go | 321 | 2.4M | `filters/` (**133 YAML-фильтра**), `internal/{filter,engine,discover,learn,tee,tracking,economics}`, `cmd/snip`, `pkg/` |
| `trimhook` | `Allan-Nava/trimhook` | `fee171b` | 2026-10-03 | Node | 88 | 1.9M | `hooks/`, `bin/lib/`, `codex/`, `evals/results`, `test/` |
| `context-mode` | `mksglu/context-mode` | `143b33c` | 2026-12-09 | TS | 907 | 40M | `src/`, `hooks/`, `plugins/`, `bench/{a-sandbox,c-batch}`, `skills/` (Elastic 2.0 — код не заимствовать) |
| `lean-ctx` | `yvgude/lean-ctx` | `2255088` | 2026-12-08 | Rust | 5695 | 101M | `rust/`, `packages/`, `integrations/`, `kits/`, `clients/`, `product/`, `specs/`, `ARCHITECTURE.md`, `CONTRACTS.md` |
| `headroom` | `headroomlabs-ai/headroom` | `6f1cd68` | 2026-12-08 | Rust+Py | 2997 | 119M | `crates/`, `headroom/`, `plugins/`, `sdk/`, `sql/`, `benchmarks/results`, `server.json` |
| `tokenslim` | `nuoyazhizhou/tokenslim` | `3b69248` | 2026-09-11 | Rust | 3880 | 35M | `COMPRESSION.md` («законы сжатия»), `crates/{plugin-interface,tokenslim-py}`, `src/`, `config/{frameworks,languages,plugins}`, `samples/`, `mcp-server/` |
| `tokenslim-py` | `kamalmosadegh/tokenslim` | `58af797` | 2026-12-01 | Python | 140 | 2.0M | `core/`, `gateway/`, `mcp/`, `langgraph/` (fact-recall тесты, кэш повторов) |
| `tamp` | `sliday/tamp` | `d49920a` | 2026-12-01 | Node | 449 | 11M | `compress.js`, `detect.js`, `providers.js`, `session-graph.js`, `lib/`, `sidecar/`, `plugin/` |

Итого в ветке: 15 696 файлов, 261 МБ. Медиа (gif/png/mp4/wasm) — 41 МБ, файлов крупнее 20 МБ нет.

## Уточнения к прежним карточкам

- **`sqz`** — в [05](../05-rivals-code-study.md) §7 записан как «pip-обёртка, не релевантен». Неверно: в клоне
  полноценный Rust-движок `sqz_engine/src` (104 `.rs`), MCP-сервер, пресеты. Пометку в 05 нужно исправить.
- **`snip`** — фильтров **133**, а не ~90 (карточка [snip](snip.md) занижена).
- **`tokenslim`** — два разных проекта с одним именем: `nuoyazhizhou/tokenslim` (Rust, `COMPRESSION.md`,
  клон `tokenslim`) и `kamalmosadegh/tokenslim` (Python-библиотека, клон `tokenslim-py`).

## Не устанавливались (вне класса «библиотеки сжатия CLI»)

Харнессы/агенты (`anthropics/claude-code` — исходников нет, `openai/codex`, `google-gemini/gemini-cli`,
`anomalyco/opencode`, `Aider-AI/aider`), repo-индексация (`oraios/serena`, `yamadashy/repomix`,
`elara-labs/code-context-engine`), наука (`SWE-agent/SWE-agent`, LLMLingua), прокси-архивы
(`DanielSaric/sqz` — удалён). Добавляются по запросу в тот же `references/rivals/`.
