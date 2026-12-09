"""The gateway itself: a lowlevel MCP server in front of a ClientSession.

Topology
--------
    MCP client  <--stdio-->  [ gateway server | gateway client ]  <--stdio-->  upstream

The gateway connects to the upstream server FIRST (the CLI does this
before serving), reads its ``InitializeResult``, and only then builds
its own server — registering handlers exclusively for the capabilities
the upstream actually advertised. A client of the gateway therefore
sees the upstream's feature set (tools / prompts / resources / logging),
the upstream's ``instructions``, and list_changed flags mirrored from
the upstream's capabilities.

Forwarding rules
----------------
* ``tools/list`` passes through unchanged (unless ``--trim-descriptions``
  caps over-long descriptions).
* ``tools/call`` results are trimmed by :mod:`tokenslim_gateway.trim`.
* ``prompts/list`` + ``prompts/get``, ``resources/list`` +
  ``resources/templates/list`` + ``resources/read`` and
  ``logging/setLevel`` are transparent forwards.
* Progress: when the client attaches a ``progressToken`` to a tool
  call, upstream progress notifications are re-emitted to the client
  under that token, scoped to the client's request.
* Notifications: upstream notifications (logging, list-changed,
  resource-updated, progress) are forwarded to the client as-is via the
  client session's ``message_handler``; ``notifications/cancelled`` and
  ``notifications/roots/list_changed`` from the client are forwarded
  upstream. All notification forwarding is best-effort — a failed
  forward is logged and dropped, never raised into the protocol.
* Errors: an upstream JSON-RPC error (unknown tool, bad arguments)
  propagates to the client as the same error; the SDK's runner turns
  handler exceptions into error responses, so the protocol stays valid
  no matter what upstream does.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import mcp_types as types
from mcp.client.session import ClientSession
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from mcp.server.session import ServerSession
from tokenslim import count_tokens, smart_truncate

from . import __version__
from .trim import TrimStats, trim_call_result

logger = logging.getLogger("tokenslim_gateway")


class Gateway:
    """Binds one upstream ClientSession to one downstream Server."""

    def __init__(
        self,
        *,
        tool_max_tokens: int = 400,
        trim_descriptions: int | None = None,
        on_trim=None,
    ) -> None:
        self.tool_max_tokens = tool_max_tokens
        self.trim_descriptions = trim_descriptions
        # on_trim(tool_name, tokens_before, tokens_after) — the CLI uses
        # it to write --stats lines to stderr as calls happen.
        self.on_trim = on_trim
        self.stats = TrimStats()
        self._upstream: ClientSession | None = None
        self._init_result: types.InitializeResult | None = None
        self._downstream_session: ServerSession | None = None

    # -- wiring ------------------------------------------------------------

    def bind_upstream(
        self, session: ClientSession, init_result: types.InitializeResult
    ) -> None:
        self._upstream = session
        self._init_result = init_result

    @property
    def upstream(self) -> ClientSession:
        assert self._upstream is not None, "bind_upstream() must be called first"
        return self._upstream

    # -- upstream -> downstream notifications --------------------------------

    async def on_upstream_message(self, message: Any) -> None:
        """ClientSession message_handler: tee upstream notifications down.

        Receives every server notification the upstream sends (plus
        transport exceptions, which are not notifications and are left
        for the next request/response cycle to surface properly).
        """
        if not isinstance(message, types.ServerNotification):
            return
        session = self._downstream_session
        if session is None:
            return
        try:
            await session.send_notification(message)
        except Exception:
            logger.debug("failed to forward upstream notification", exc_info=True)

    async def _capture_downstream_session(self, ctx, call_next):
        """Middleware: remember the connection's session for forwarding.

        ServerSession is per-request in this SDK, but its standalone
        channel is the connection's — a captured session can therefore
        deliver notifications between requests, which is exactly what
        upstream -> downstream forwarding needs.
        """
        self._downstream_session = ctx.session
        return await call_next(ctx)

    # -- server construction --------------------------------------------------

    def build_server(self) -> Server:
        assert self._init_result is not None, "bind_upstream() must be called first"
        caps = self._init_result.capabilities
        handlers: dict[str, Any] = {}
        if caps.tools is not None:
            handlers["on_list_tools"] = self._list_tools
            handlers["on_call_tool"] = self._call_tool
        if caps.prompts is not None:
            handlers["on_list_prompts"] = self._list_prompts
            handlers["on_get_prompt"] = self._get_prompt
        if caps.resources is not None:
            handlers["on_list_resources"] = self._list_resources
            handlers["on_list_resource_templates"] = self._list_resource_templates
            handlers["on_read_resource"] = self._read_resource
        server = Server(
            "tokenslim-gateway",
            version=__version__,
            instructions=self._init_result.instructions,
            **handlers,
        )
        if caps.logging is not None:
            server.add_request_handler(
                "logging/setLevel", types.SetLevelRequestParams, self._set_logging_level
            )
        server.add_notification_handler(
            "notifications/cancelled",
            types.CancelledNotificationParams,
            self._on_cancelled,
        )
        server.add_notification_handler(
            "notifications/roots/list_changed",
            types.NotificationParams,
            self._on_roots_list_changed,
        )
        server.middleware.append(self._capture_downstream_session)
        return server

    def initialization_options(self, server: Server) -> InitializationOptions:
        """Init options whose list_changed flags mirror the upstream's."""
        assert self._init_result is not None
        caps = self._init_result.capabilities
        return server.create_initialization_options(
            notification_options=NotificationOptions(
                prompts_changed=bool(caps.prompts and caps.prompts.list_changed),
                resources_changed=bool(caps.resources and caps.resources.list_changed),
                tools_changed=bool(caps.tools and caps.tools.list_changed),
            )
        )

    # -- request handlers ------------------------------------------------------

    async def _list_tools(self, ctx, params):
        result = await self.upstream.list_tools(params=params)
        if self.trim_descriptions is None:
            return result
        tools = []
        for tool in result.tools:
            desc = tool.description
            if desc and count_tokens(desc) > self.trim_descriptions:
                try:
                    desc = smart_truncate(desc, max_tokens=self.trim_descriptions)
                except Exception:
                    pass  # a description is cosmetic; never fail the list over it
                tool = tool.model_copy(update={"description": desc})
            tools.append(tool)
        return result.model_copy(update={"tools": tools})

    async def _call_tool(self, ctx, params):
        progress_callback = None
        meta = ctx.meta if isinstance(ctx.meta, Mapping) else {}
        token = meta.get("progressToken", meta.get("progress_token"))
        if token is not None:
            session, request_id = ctx.session, ctx.request_id

            async def progress_callback(progress, total, message):
                try:
                    await session.send_notification(
                        types.ProgressNotification(
                            params=types.ProgressNotificationParams(
                                progress_token=token,
                                progress=progress,
                                total=total,
                                message=message,
                            )
                        ),
                        related_request_id=request_id,
                    )
                except Exception:
                    logger.debug("failed to forward progress", exc_info=True)

        result = await self.upstream.call_tool(
            params.name,
            params.arguments,
            progress_callback=progress_callback,
            input_responses=params.input_responses,
            request_state=params.request_state,
            allow_input_required=True,
        )
        if isinstance(result, types.CallToolResult):
            result, totals = trim_call_result(result, self.tool_max_tokens)
            if totals is not None:
                before, after = totals
                self.stats.record(params.name, before, after)
                if self.on_trim is not None:
                    try:
                        self.on_trim(params.name, before, after)
                    except Exception:
                        pass  # stats reporting must never break a call
        return result

    async def _list_prompts(self, ctx, params):
        return await self.upstream.list_prompts(params=params)

    async def _get_prompt(self, ctx, params):
        return await self.upstream.get_prompt(
            params.name,
            params.arguments,
            input_responses=params.input_responses,
            request_state=params.request_state,
            allow_input_required=True,
        )

    async def _list_resources(self, ctx, params):
        return await self.upstream.list_resources(params=params)

    async def _list_resource_templates(self, ctx, params):
        return await self.upstream.list_resource_templates(params=params)

    async def _read_resource(self, ctx, params):
        return await self.upstream.read_resource(
            str(params.uri),
            input_responses=params.input_responses,
            request_state=params.request_state,
            allow_input_required=True,
        )

    async def _set_logging_level(self, ctx, params):
        await self.upstream.set_logging_level(params.level)
        return types.EmptyResult()

    # -- client -> upstream notifications ---------------------------------------

    async def _on_cancelled(self, ctx, params):
        try:
            await self.upstream.send_notification(
                types.CancelledNotification(params=params)
            )
        except Exception:
            logger.debug("failed to forward cancellation", exc_info=True)

    async def _on_roots_list_changed(self, ctx, params):
        try:
            await self.upstream.send_notification(types.RootsListChangedNotification())
        except Exception:
            logger.debug("failed to forward roots/list_changed", exc_info=True)
