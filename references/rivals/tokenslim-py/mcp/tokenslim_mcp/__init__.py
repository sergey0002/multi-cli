"""TokenSlim MCP — TokenSlim as an MCP server.

Exposes the TokenSlim token-reduction library (audit / compress / trim /
compact) as MCP tools any agent can call, so the saving happens inside
the agent's own loop — and every tool returns the before/after token
counts, so the saving is verifiable from the result itself.
"""

__version__ = "0.1.0"
