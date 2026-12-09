"""tokenslim-gateway — an MCP proxy that trims tool results.

Code Mode shrinks tool definitions. TokenSlim Gateway shrinks tool
results: put it between your MCP client and any upstream MCP server,
and every tool-call result is trimmed by TokenSlim before it reaches
the model's context.
"""

from __future__ import annotations

# Defined before the submodule imports: gateway.py reads __version__
# from the package, and it must exist while the package initialises.
__version__ = "0.1.0"

from .gateway import Gateway
from .trim import TrimStats, trim_call_result, trim_text

__all__ = ["Gateway", "TrimStats", "trim_call_result", "trim_text", "__version__"]
