"""Pont MCP : expose les outils de serveurs MCP distants comme outils de l'agent.

Les serveurs sont déclarés dans ``mcp_servers.json``. Au démarrage, on liste les
outils de chaque serveur activé et on les enregistre sous le nom
``mcp_<serveur>_<outil>``, avec le schéma d'entrée fourni par le serveur.
Les appels passent par le cache disque (``src/cache.py``).

Appel direct possible depuis vos propres outils :

    from src.mcp_bridge import call_mcp_tool
    call_mcp_tool("datagouv", "search_datasets", {"query": "ORIAS"})
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import warnings
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from .cache import cached, redact
from .config import MCP_CONFIG_PATH
from .registry import ToolSpec, register_spec
from .trace import add_source

TIMEOUT_S = 30
MCP_STATUS: dict[str, str] = {}


class MissingEnv(RuntimeError):
    pass


def _expand(value: str) -> str:
    def repl(m: re.Match) -> str:
        var = m.group(1)
        if not os.environ.get(var):
            raise MissingEnv(f"variable d'environnement {var} absente")
        return os.environ[var]
    return re.sub(r"\$\{(\w+)\}", repl, value)


def load_servers() -> dict[str, dict]:
    if not MCP_CONFIG_PATH.exists():
        return {}
    return json.loads(MCP_CONFIG_PATH.read_text(encoding="utf-8")).get("servers", {})


def _run(coro):
    """Exécute une coroutine même si une boucle asyncio tourne déjà (Jupyter...)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box: dict[str, Any] = {}

    def target():
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as e:  # noqa: BLE001
            box["error"] = e

    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box["value"]


@asynccontextmanager
async def _session(server: dict):
    """Ouvre une session MCP (compatible SDK mcp 1.x et 2.x)."""
    from mcp import ClientSession

    url = _expand(server["url"])
    headers = {k: _expand(v) for k, v in (server.get("headers") or {}).items()} or None
    try:  # SDK >= 2 : streamable_http_client(url, http_client=...) -> (read, write)
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client

        http_client = create_mcp_http_client(headers=headers)
        async with http_client, streamable_http_client(url, http_client=http_client) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                yield session
    except ImportError:  # SDK 1.x : streamablehttp_client(url, headers=...) -> (read, write, get_id)
        from mcp.client.streamable_http import streamablehttp_client

        async with streamablehttp_client(url, headers=headers, timeout=timedelta(seconds=TIMEOUT_S)) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                yield session


async def _list_tools(server: dict):
    async with _session(server) as session:
        return (await asyncio.wait_for(session.list_tools(), TIMEOUT_S)).tools


async def _call_tool(server: dict, tool_name: str, arguments: dict):
    async with _session(server) as session:
        return await asyncio.wait_for(session.call_tool(tool_name, arguments), TIMEOUT_S)


def _parse_result(result) -> Any:
    texts = [c.text for c in result.content if hasattr(c, "text")]
    payload = "\n".join(texts)
    if getattr(result, "is_error", None) or getattr(result, "isError", False):
        return {"error": payload or "Erreur renvoyée par le serveur MCP"}
    try:
        return json.loads(payload)
    except (json.JSONDecodeError, TypeError):
        return payload


def call_mcp_tool(server_name: str, tool_name: str, arguments: dict | None = None) -> Any:
    """Appelle l'outil ``tool_name`` du serveur ``server_name`` (avec cache)."""
    servers = load_servers()
    if server_name not in servers:
        return {"error": f"Serveur MCP inconnu : {server_name}"}
    server = servers[server_name]
    arguments = {k: v for k, v in (arguments or {}).items() if v is not None}
    add_source(f"mcp://{server_name}/{tool_name} {json.dumps(arguments, ensure_ascii=False)}")

    def fetch():
        try:
            return _parse_result(_run(_call_tool(server, tool_name, arguments)))
        except Exception as e:
            return {"error": f"Échec de l'appel MCP {server_name}/{tool_name} : {redact(str(e))}"}

    return cached("mcp", {"server": server_name, "tool": tool_name, "args": arguments}, fetch)


def _tool_name(server_name: str, tool_name: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_-]", "_", f"mcp_{server_name}_{tool_name}")
    return name[:64]


def register_mcp_tools() -> None:
    """Enregistre les outils de chaque serveur MCP activé. Les échecs sont signalés, pas bloquants."""
    for server_name, server in load_servers().items():
        if not server.get("enabled", True):
            MCP_STATUS[server_name] = "désactivé"
            continue
        try:
            tools = _run(_list_tools(server))
        except MissingEnv as e:
            MCP_STATUS[server_name] = f"ignoré : {e}"
            continue
        except Exception as e:
            MCP_STATUS[server_name] = f"injoignable : {redact(str(e))[:200]}"
            warnings.warn(f"Serveur MCP '{server_name}' injoignable : {redact(str(e))[:200]}")
            continue
        include, exclude = server.get("include"), set(server.get("exclude") or [])
        count = 0
        for t in tools:
            if (include and t.name not in include) or t.name in exclude:
                continue
            schema = dict(getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {})
            schema.setdefault("type", "object")
            schema.setdefault("properties", {})

            def fn(_server=server_name, _tool=t.name, **kwargs):
                return call_mcp_tool(_server, _tool, kwargs)

            register_spec(ToolSpec(
                name=_tool_name(server_name, t.name),
                description=f"[MCP {server_name}] " + (t.description or t.name).strip(),
                parameters=schema,
                fn=fn,
                source=f"mcp:{server_name}",
            ))
            count += 1
        MCP_STATUS[server_name] = f"{count} outil(s)"
