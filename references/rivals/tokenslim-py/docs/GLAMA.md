# Glama listing note

Glama (glama.ai/mcp/servers) indexes MCP servers from public GitHub
repositories. Once this project is published at
https://github.com/kamalmosadegh/tokenslim-mcp it is Glama-ready
without extra files:

- `server.json` (repo root) carries the MCP registry metadata: name
  `io.github.kamalmosadegh/tokenslim-mcp`, the PyPI package
  `tokenslim-mcp`, stdio transport.
- The server starts with a single command (`tokenslim-mcp`, i.e.
  `python -m tokenslim_mcp.server`) over stdio, needs **no environment
  variables, no API keys and no network access**, and installs from
  PyPI (`pip install tokenslim-mcp`) — so Glama's automated checks and
  the inspector can run it as-is.
- The README documents the four tools, install, and client configs.

Claiming the listing after publication: sign in at glama.ai, claim the
auto-created server page for the repository, and confirm the name,
description and tool list match `server.json` and the README.
