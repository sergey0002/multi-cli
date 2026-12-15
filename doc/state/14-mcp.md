# 14. MCP-фасад (`multi_cli/mcp_server.py`)

Консольный скрипт `multi-cli-mcp` (`pyproject.toml`) — stdio JSON-RPC 2.0
сервер без сети и внешних зависимостей (конституция 4.21, ред. 2.8).
Инструменты: `exec_batch` (семантика `multi-exec`) и `expand` (чтение spill).

## 1. Протокол

- Построчный JSON-RPC 2.0 на stdin/stdout; в stdout только сообщения
  протокола (диагностика — stderr). Пустые строки игнорируются.
- Методы: `initialize` (возвращает `protocolVersion` клиента из
  `2024-11-05/2025-03-26/2025-06-18`, иначе `2025-06-18`; `capabilities.tools`,
  `serverInfo {name: multi-cli, version}`), `ping` → `{}`, `tools/list`
  (`exec_batch`, `expand`), `tools/call`.
- Notifications (`id` отсутствует) ответа не дают.
- Ошибки: `-32700` parse error, `-32600` invalid request, `-32601` method not
  found, `-32602` invalid params; ошибка инструмента — `result.isError=true` с
  текстом `{"error": "..."}`.

## 2. `exec_batch`

Аргументы: `commands` (строки или `{id?, cmd}`), `reads` (строки-спецификации
`path +offset limit` или `{id?, file, offset?, limit?}`), `detail`
(`meta|preview|full`, дефолт `meta`), `timeout`, `cursor` (int ≥ 0).
Команды передаются в `multi-exec` как `--cmd 'id=<id> :: <cmd>'` (id по
умолчанию `c1…`/`r1…`), чтения — `--read`.

Ответ (`content[0].text` — JSON):
`{rows, meta, cursor, next_cursor, total_rows, truncated}`.
Строки усекаются по границе строки при превышении `mcp.max_tokens` (дефолт
4000); при наличии строк выбирается хотя бы одна; `next_cursor` передаётся
следующим вызовом. `rc` 2 или невалидный JSONL — `isError`.

## 3. `expand`

Аргументы: `id` (непустой), `channel` (`stdout|stderr|read|view|errors`,
дефолт `stdout`), `offset` (int ≥ 0, дефолт 0).
Читает `store.day_dir() / f"{storage_id(id)}.{channel}"`, ограничивает окно
`mcp.max_bytes` (16000; 0 — без байтового лимита) и `mcp.max_tokens`
(4000; 0 — без токенного), декодирует UTF-8 с заменой. Ответ:
`{id, channel, offset, bytes, total_bytes, truncated, next_offset, text}`.
Секреты не маскируются (2.6); неизвестный id/канал — `isError`.

## Как проверить по коду

```bash
# MCP handshake + список инструментов через stdio
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | python3 -m multi_cli.mcp_server
# exec_batch + expand по id (spill в cli-results/)
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"exec_batch","arguments":{"commands":[{"id":"m1","cmd":"printf ok"}]}}}' \
  | python3 -m multi_cli.mcp_server
# тесты (100% покрытие модуля)
python3 -m pytest tests/test_mcp_server.py -q
```

Ссылки: `multi_cli/mcp_server.py` (`dispatch`, `_tool_exec_batch`,
`_tool_expand`, `_paginate`, `main`), конфиг `mcp.*` —
[02-cli-config.md](02-cli-config.md), конституция §4.21.
