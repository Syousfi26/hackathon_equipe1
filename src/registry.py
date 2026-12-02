"""Registre des outils de l'agent.

Trois façons d'ajouter un outil :

1. **Fonction Python** dans un fichier ``src/tools/<votre_nom>.py`` décorée par
   ``@tool``. Le fichier est découvert automatiquement au démarrage (les
   fichiers commençant par ``_`` sont ignorés). Le schéma envoyé au LLM est
   déduit des annotations de type et de la docstring (format NumPy) : soignez
   les deux, c'est tout ce que le LLM voit.

       from src.registry import tool

       @tool
       def ma_fonction(siren: str, annee: int | None = None) -> dict:
           '''Résumé de ce que fait l'outil et QUAND l'utiliser.

           Parameters
           ----------
           siren : str
               SIREN à 9 chiffres.
           annee : int, optional
               Année visée.
           '''

2. **Fonction existante** : ``register(f1, f2, ...)``.

3. **Serveur MCP** : déclarez-le dans ``mcp_servers.json`` ; ses outils sont
   ajoutés automatiquement (voir ``src/mcp_bridge.py``).

Un fichier d'outils qui plante à l'import est ignoré avec un avertissement : un
outil cassé ne fait pas tomber tout le chatbot.
"""

from __future__ import annotations

import importlib
import inspect
import json
import pkgutil
import re
import sys
import types
import typing
import warnings
from dataclasses import dataclass
from typing import Any, Callable, Literal, Union, get_args, get_origin

from .config import MAX_TOOL_OUTPUT_CHARS


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    fn: Callable[..., Any]
    source: str  # module Python ou "mcp:<serveur>"

    def openai_schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


TOOLS: dict[str, ToolSpec] = {}
LOAD_ERRORS: dict[str, str] = {}
_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


# --------------------------------------------------------------------------------
# Schéma à partir des annotations et de la docstring
# --------------------------------------------------------------------------------

def _json_type(annotation: Any) -> dict:
    origin, args = get_origin(annotation), get_args(annotation)
    if origin in (Union, types.UnionType):
        non_none = [a for a in args if a is not type(None)]
        return _json_type(non_none[0]) if non_none else {"type": "string"}
    if origin is Literal:
        return {"type": "string" if all(isinstance(a, str) for a in args) else "number", "enum": list(args)}
    if origin in (list, tuple, set) or annotation in (list, tuple, set):
        return {"type": "array", "items": _json_type(args[0]) if args else {"type": "string"}}
    if origin is dict or annotation is dict:
        return {"type": "object"}
    return {"type": {str: "string", int: "integer", float: "number", bool: "boolean"}.get(annotation, "string")}


def _parse_numpy_doc(doc: str | None) -> tuple[str, dict[str, str]]:
    """Sépare une docstring NumPy en (description, {paramètre: description})."""
    lines = inspect.cleandoc(doc or "").splitlines()
    head: list[str] = []
    sections: dict[str, list[str]] = {}
    order: list[str] = []
    current = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip() and i + 1 < len(lines) and re.fullmatch(r"-{3,}", lines[i + 1].strip()):
            current = line.strip()
            sections[current] = []
            order.append(current)
            i += 2
            continue
        (head if current is None else sections[current]).append(line)
        i += 1

    params: dict[str, str] = {}
    description = "\n".join(head).strip()
    for title in order:
        body = sections[title]
        if title.lower() == "parameters":
            name = None
            for line in body:
                m = re.match(r"^(\w+)\s*:", line)
                if m and not line.startswith((" ", "\t")):
                    name = m.group(1)
                    params[name] = ""
                elif name and line.strip():
                    params[name] = (params[name] + " " + line.strip()).strip()
        elif title.lower() not in ("returns", "raises", "yields"):
            description += f"\n\n{title}\n" + "\n".join(body).rstrip()
    return description.strip(), params


def _schema_from_function(fn: Callable) -> tuple[str, dict]:
    description, param_docs = _parse_numpy_doc(fn.__doc__)
    try:
        hints = typing.get_type_hints(fn)
    except Exception:
        hints = {}
    properties, required = {}, []
    for pname, param in inspect.signature(fn).parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        prop = _json_type(hints.get(pname, str))
        if param_docs.get(pname):
            prop["description"] = param_docs[pname]
        if param.default is not inspect.Parameter.empty and param.default is not None:
            prop["default"] = param.default
        properties[pname] = prop
        if param.default is inspect.Parameter.empty:
            required.append(pname)
    return description or fn.__name__, {"type": "object", "properties": properties, "required": required}


# --------------------------------------------------------------------------------
# Enregistrement
# --------------------------------------------------------------------------------

def register_spec(spec: ToolSpec) -> None:
    if not _NAME_RE.match(spec.name):
        raise ValueError(f"Nom d'outil invalide pour le LLM : {spec.name!r} (a-z, 0-9, _ et -, 64 max)")
    if spec.name in TOOLS and TOOLS[spec.name].source != spec.source:
        warnings.warn(f"Outil '{spec.name}' redéfini par {spec.source} (écrase {TOOLS[spec.name].source})")
    TOOLS[spec.name] = spec


def register(*fns: Callable, name: str | None = None) -> None:
    for fn in fns:
        description, parameters = _schema_from_function(fn)
        register_spec(ToolSpec(name or fn.__name__, description, parameters, fn, fn.__module__))


def tool(fn: Callable | None = None, *, name: str | None = None):
    """Décorateur : ``@tool`` ou ``@tool(name="autre_nom")``."""
    def decorate(f: Callable) -> Callable:
        register(f, name=name)
        return f
    return decorate(fn) if fn is not None else decorate


def discover(include_mcp: bool = True) -> dict[str, ToolSpec]:
    """Importe tous les modules de ``src/tools`` puis les serveurs MCP déclarés."""
    from . import tools as tools_pkg

    for module in pkgutil.iter_modules(tools_pkg.__path__):
        if module.name.startswith("_"):
            continue
        full_name = f"{tools_pkg.__name__}.{module.name}"
        try:
            if full_name in sys.modules:
                importlib.reload(sys.modules[full_name])
            else:
                importlib.import_module(full_name)
        except Exception as e:
            LOAD_ERRORS[full_name] = f"{type(e).__name__}: {e}"
            warnings.warn(f"Module d'outils ignoré ({full_name}) : {e}")
    if include_mcp:
        from .mcp_bridge import register_mcp_tools
        register_mcp_tools()
    return TOOLS


def schemas() -> list[dict]:
    return [spec.openai_schema() for spec in TOOLS.values()]


# --------------------------------------------------------------------------------
# Exécution
# --------------------------------------------------------------------------------

def _to_text(result: Any) -> str:
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > MAX_TOOL_OUTPUT_CHARS:
        text = text[:MAX_TOOL_OUTPUT_CHARS] + (
            f"\n[... sortie tronquée à {MAX_TOOL_OUTPUT_CHARS} caractères : affinez la requête]"
        )
    return text


def call(name: str, arguments: dict) -> str:
    """Exécute un outil et renvoie un texte pour le LLM. Ne lève jamais d'exception."""
    spec = TOOLS.get(name)
    if spec is None:
        return _to_text({"error": f"Outil inconnu '{name}'. Outils disponibles : {sorted(TOOLS)}"})
    try:
        return _to_text(spec.fn(**(arguments or {})))
    except TypeError as e:
        return _to_text({"error": f"Arguments invalides pour {name} : {e}"})
    except Exception as e:
        return _to_text({"error": f"{type(e).__name__} dans {name} : {e}"})
