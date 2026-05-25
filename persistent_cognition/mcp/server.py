from __future__ import annotations

import argparse
import json
import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from persistent_cognition.memory import DynamicSegmentedMemory
from persistent_cognition.ux_mapping import UXMapping
from persistent_cognition.visualize import (
    generate_category_tree_text,
    generate_graph_stats_text,
    generate_html_visualization,
    generate_mermaid_graph,
)

JSON = dict[str, Any]
PROTOCOL_VERSION = "2024-11-05"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: JSON
    handler: Callable[[JSON], JSON]


class DsmMcpServer:
    def __init__(self, store: str | Path = ".dsm/mcp-memory.json"):
        self.store = Path(store)
        self.memory = DynamicSegmentedMemory(self.store)
        self.ux_mapper = UXMapping(self.memory)
        self.tools = self._build_tools()

    def handle(self, message: JSON) -> JSON | None:
        request_id = message.get("id")
        method = message.get("method")
        params = ensure_object(message.get("params", {}), "params")

        try:
            if method == "initialize":
                return self.response(request_id, self.initialize(params))
            if method == "notifications/initialized":
                return None
            if method == "ping":
                return self.response(request_id, {})
            if method == "tools/list":
                return self.response(request_id, self.list_tools())
            if method == "tools/call":
                return self.response(request_id, self.call_tool(params))
            return self.error(request_id, -32601, f"unknown method: {method}")
        except Exception as exc:
            return self.error(
                request_id,
                -32603,
                str(exc),
                {"traceback": traceback.format_exc(limit=6)},
            )

    def initialize(self, params: JSON) -> JSON:
        client = ensure_object(params.get("clientInfo", {}), "clientInfo")
        return {
            "protocolVersion": params.get("protocolVersion", PROTOCOL_VERSION),
            "capabilities": {"tools": {}},
            "serverInfo": {
                "name": "dsm-persistent-cognition",
                "version": "1.0.0",
                "client": client.get("name", "unknown"),
            },
        }

    def list_tools(self) -> JSON:
        return {
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "inputSchema": tool.input_schema,
                }
                for tool in self.tools.values()
            ]
        }

    def call_tool(self, params: JSON) -> JSON:
        name = require_str(params, "name")
        arguments = ensure_object(params.get("arguments", {}), "arguments")
        tool = self.tools.get(name)
        if tool is None:
            raise ValueError(f"unknown tool: {name}")
        result = tool.handler(arguments)
        
        # Format result as readable text instead of JSON dump
        if isinstance(result, dict):
            text = self._format_result(result)
        else:
            text = str(result)
        
        return {
            "content": [
                {
                    "type": "text",
                    "text": text,
                }
            ],
            "isError": False,
        }

    def _build_tools(self) -> dict[str, ToolSpec]:
        tools = [
            ToolSpec(
                name="dsm_write",
                description="Store text as DSM semantic memory segments.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "category_path": {"type": "string"},
                        "importance": {"type": "number", "default": 0.5},
                        "metadata": {"type": "object"},
                    },
                    "required": ["text"],
                },
                handler=self.tool_write,
            ),
            ToolSpec(
                name="dsm_query",
                description="Retrieve active PCS context containing DSM segments and Skill Kernels.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "k": {"type": "integer", "default": 5},
                        "skill_k": {"type": "integer", "default": 2},
                        "token_budget": {"type": "integer"},
                    },
                    "required": ["query"],
                },
                handler=self.tool_query,
            ),
            ToolSpec(
                name="dsm_crystallize_skill",
                description="Convert a successful agent trajectory into a persistent Skill Kernel.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "goal": {"type": "string"},
                        "trajectory": {"type": "array", "items": {"type": "string"}},
                        "outcome": {"type": "string"},
                        "name": {"type": "string"},
                        "metadata": {"type": "object"},
                    },
                    "required": ["goal", "trajectory", "outcome"],
                },
                handler=self.tool_crystallize_skill,
            ),
            ToolSpec(
                name="dsm_route_skills",
                description="Retrieve only procedural Skill Kernels for a task.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "k": {"type": "integer", "default": 3},
                    },
                    "required": ["query"],
                },
                handler=self.tool_route_skills,
            ),
            ToolSpec(
                name="dsm_update_from_interaction",
                description="Persist a query/answer interaction as durable DSM memory.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "answer": {"type": "string"},
                        "importance": {"type": "number", "default": 0.6},
                        "metadata": {"type": "object"},
                    },
                    "required": ["query", "answer"],
                },
                handler=self.tool_update_from_interaction,
            ),
            ToolSpec(
                name="dsm_stats",
                description="Return DSM/PCS memory statistics.",
                input_schema={"type": "object", "properties": {}},
                handler=self.tool_stats,
            ),
            ToolSpec(
                name="dsm_save",
                description="Flush memory to the configured JSON store.",
                input_schema={"type": "object", "properties": {}},
                handler=self.tool_save,
            ),
            ToolSpec(
                name="dsm_history",
                description="Get version history for a memory segment.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "segment_id": {"type": "string"},
                    },
                    "required": ["segment_id"],
                },
                handler=self.tool_history,
            ),
            ToolSpec(
                name="dsm_rollback",
                description="Rollback a segment to a previous version.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "segment_id": {"type": "string"},
                        "version": {"type": "integer"},
                    },
                    "required": ["segment_id", "version"],
                },
                handler=self.tool_rollback,
            ),
            ToolSpec(
                name="dsm_delete",
                description="Delete a memory segment permanently.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "segment_id": {"type": "string"},
                    },
                    "required": ["segment_id"],
                },
                handler=self.tool_delete,
            ),
            ToolSpec(
                name="dsm_find_duplicates",
                description="Find potential duplicate segments based on similarity.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "threshold": {"type": "number", "default": 0.90},
                    },
                },
                handler=self.tool_find_duplicates,
            ),
            ToolSpec(
                name="dsm_visualize",
                description="Generate visualization of memory graph structure.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "format": {
                            "type": "string",
                            "enum": ["mermaid", "tree", "stats", "html"],
                            "default": "stats",
                        },
                        "max_nodes": {"type": "integer", "default": 50},
                    },
                },
                handler=self.tool_visualize,
            ),
            ToolSpec(
                name="dsm_register_ui_component",
                description="Register a UI component mapping (UX-to-AST). Links user-visible UI to source code.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "file_path": {"type": "string"},
                        "component_name": {"type": "string"},
                        "user_description_ru": {"type": "string"},
                        "user_description_en": {"type": "string"},
                        "component_type": {"type": "string", "default": "component"},
                        "metadata": {"type": "object"},
                    },
                    "required": ["file_path", "component_name", "user_description_ru", "user_description_en"],
                },
                handler=self.tool_register_ui_component,
            ),
            ToolSpec(
                name="dsm_find_ui_component",
                description="Find UI components by user description. Search how user sees the component.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                    },
                    "required": ["query"],
                },
                handler=self.tool_find_ui_component,
            ),
            ToolSpec(
                name="dsm_update_ui_component",
                description="Update UI component descriptions.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "segment_id": {"type": "string"},
                        "user_description_ru": {"type": "string"},
                        "user_description_en": {"type": "string"},
                    },
                    "required": ["segment_id"],
                },
                handler=self.tool_update_ui_component,
            ),
        ]
        return {tool.name: tool for tool in tools}

    def tool_write(self, args: JSON) -> JSON:
        segments = self.memory.write(
            require_str(args, "text"),
            category_path=optional_str(args, "category_path"),
            importance=float(args.get("importance", 0.5)),
            metadata=ensure_object(args.get("metadata", {}), "metadata"),
        )
        self.memory.save()
        return {
            "stored": len(segments),
            "segment_ids": [segment.id for segment in segments],
            "stats": self.memory.stats(),
        }

    def tool_query(self, args: JSON) -> JSON:
        context = self.memory.active_context(
            require_str(args, "query"),
            k=int(args.get("k", self.memory.active_segment_limit)),
            skill_k=int(args.get("skill_k", 2)),
            token_budget=optional_int(args, "token_budget"),
        )
        return {
            "query": context.query,
            "context_text": context.context_text,
            "segment_ids": context.segment_ids,
            "skill_ids": context.skill_ids,
            "estimated_tokens": context.estimated_tokens,
            "global_summary": context.global_summary,
        }

    def tool_crystallize_skill(self, args: JSON) -> JSON:
        trajectory = ensure_str_list(args.get("trajectory"), "trajectory")
        kernel = self.memory.crystallize_skill(
            require_str(args, "goal"),
            trajectory,
            require_str(args, "outcome"),
            name=optional_str(args, "name"),
            metadata=ensure_object(args.get("metadata", {}), "metadata"),
        )
        self.memory.save()
        return {"skill_kernel": kernel.to_dict(), "stats": self.memory.stats()}

    def tool_route_skills(self, args: JSON) -> JSON:
        results = self.memory.route_skills(
            require_str(args, "query"),
            k=int(args.get("k", 3)),
        )
        return {
            "skills": [
                {
                    "id": item.kernel.id,
                    "name": item.kernel.name,
                    "description": item.kernel.description,
                    "triggers": list(item.kernel.triggers),
                    "procedure": list(item.kernel.procedure),
                    "score": item.total_score,
                }
                for item in results
            ]
        }

    def tool_update_from_interaction(self, args: JSON) -> JSON:
        segments = self.memory.update_from_interaction(
            require_str(args, "query"),
            require_str(args, "answer"),
            importance=float(args.get("importance", 0.6)),
            metadata=ensure_object(args.get("metadata", {}), "metadata"),
        )
        self.memory.save()
        return {
            "segment_ids": [segment.id for segment in segments],
            "stats": self.memory.stats(),
        }

    def tool_stats(self, args: JSON) -> JSON:
        return self.memory.stats()

    def tool_save(self, args: JSON) -> JSON:
        self.memory.save()
        return {"saved": True, "store": str(self.store)}

    def tool_history(self, args: JSON) -> JSON:
        history = self.memory.get_segment_history(require_str(args, "segment_id"))
        return {"history": history}

    def tool_rollback(self, args: JSON) -> JSON:
        segment = self.memory.rollback_segment(
            require_str(args, "segment_id"),
            int(args.get("version", 1)),
        )
        self.memory.save()
        return {
            "segment_id": segment.id,
            "version": segment.version,
            "text": segment.text,
            "description": segment.description,
        }

    def tool_delete(self, args: JSON) -> JSON:
        segment = self.memory.delete_segment(require_str(args, "segment_id"))
        self.memory.save()
        return {
            "deleted": True,
            "segment_id": segment.id,
            "stats": self.memory.stats(),
        }

    def tool_find_duplicates(self, args: JSON) -> JSON:
        threshold = float(args.get("threshold", 0.90))
        duplicates = self.memory.find_duplicates(threshold)
        return {
            "duplicates": [
                {"segment1": id1, "segment2": id2, "similarity": sim}
                for id1, id2, sim in duplicates
            ],
            "count": len(duplicates),
        }

    def tool_visualize(self, args: JSON) -> JSON:
        format_type = args.get("format", "stats")
        max_nodes = int(args.get("max_nodes", 50))

        if format_type == "mermaid":
            content = generate_mermaid_graph(self.memory, max_nodes)
        elif format_type == "tree":
            content = generate_category_tree_text(self.memory)
        elif format_type == "html":
            content = generate_html_visualization(self.memory)
        else:  # stats
            content = generate_graph_stats_text(self.memory)

        return {
            "format": format_type,
            "content": content,
        }

    def tool_register_ui_component(self, args: JSON) -> JSON:
        segment_id = self.ux_mapper.register_component(
            file_path=require_str(args, "file_path"),
            component_name=require_str(args, "component_name"),
            user_description_ru=require_str(args, "user_description_ru"),
            user_description_en=require_str(args, "user_description_en"),
            component_type=args.get("component_type", "component"),
            metadata=ensure_object(args.get("metadata", {}), "metadata"),
        )
        self.memory.save()
        return {
            "registered": True,
            "segment_id": segment_id,
            "category": " → ".join(self.ux_mapper.category_path),
        }

    def tool_find_ui_component(self, args: JSON) -> JSON:
        results = self.ux_mapper.find_component(require_str(args, "query"))
        return {
            "components": results,
            "count": len(results),
        }

    def tool_update_ui_component(self, args: JSON) -> JSON:
        self.ux_mapper.update_component(
            segment_id=require_str(args, "segment_id"),
            user_description_ru=optional_str(args, "user_description_ru"),
            user_description_en=optional_str(args, "user_description_en"),
        )
        self.memory.save()
        return {
            "updated": True,
            "segment_id": require_str(args, "segment_id"),
        }

    def response(self, request_id: Any, result: JSON) -> JSON:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def error(self, request_id: Any, code: int, message: str, data: JSON | None = None) -> JSON:
        error: JSON = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return {"jsonrpc": "2.0", "id": request_id, "error": error}

    def _format_result(self, result: JSON) -> str:
        """Format result dict as readable text."""
        lines = []

        if "context_text" in result:
            # Query result - return context directly
            return result["context_text"]

        if "stored" in result:
            # Write result
            lines.append(f"✓ Stored {result['stored']} segments")
            lines.append(f"Segment IDs: {', '.join(result['segment_ids'][:3])}")
            if len(result['segment_ids']) > 3:
                lines.append(f"... and {len(result['segment_ids']) - 3} more")
            return "\n".join(lines)

        if "skill_kernel" in result:
            # Skill crystallization result
            kernel = result["skill_kernel"]
            lines.append(f"✓ Skill Kernel created: {kernel['name']}")
            lines.append(f"Description: {kernel['description']}")
            lines.append(f"Triggers: {', '.join(kernel['triggers'][:5])}")
            lines.append(f"Procedure steps: {len(kernel['procedure'])}")
            return "\n".join(lines)

        if "skills" in result:
            # Skills route result
            for skill in result["skills"]:
                lines.append(f"• {skill['name']} (score: {skill['score']:.3f})")
                lines.append(f"  {skill['description']}")
            return "\n".join(lines) if lines else "No skills found"

        if "content" in result and "format" in result:
            # Visualization result
            return result["content"]

        if "history" in result:
            # History result
            lines.append(f"Version History ({len(result['history'])} versions):")
            for v in result["history"]:
                lines.append(f"  v{v['version']} - {v['timestamp']}: {v['description'][:50]}")
            return "\n".join(lines)

        if "duplicates" in result:
            # Duplicates result
            lines.append(f"Found {result['count']} potential duplicates:")
            for dup in result["duplicates"][:10]:
                lines.append(f"  {dup['segment1'][:8]} ↔ {dup['segment2'][:8]} (similarity: {dup['similarity']:.3f})")
            if result['count'] > 10:
                lines.append(f"  ... and {result['count'] - 10} more")
            return "\n".join(lines) if lines else "No duplicates found"

        if "registered" in result and result.get("registered"):
            # UI component registration result
            lines.append(f"✓ UI Component registered")
            lines.append(f"Segment ID: {result['segment_id']}")
            lines.append(f"Category: {result['category']}")
            return "\n".join(lines)

        if "components" in result:
            # UI component search result
            lines.append(f"Found {result['count']} UI components:")
            for comp in result["components"][:10]:
                lines.append(f"\n• {comp['component_name']} ({comp['component_type']})")
                lines.append(f"  File: {comp['file_path']}")
                if comp.get('line_start'):
                    lines.append(f"  Lines: {comp['line_start']}-{comp.get('line_end', '?')}")
                lines.append(f"  Score: {comp['score']:.3f}")
                lines.append(f"  {comp['description']}")
            if result['count'] > 10:
                lines.append(f"\n... and {result['count'] - 10} more")
            return "\n".join(lines) if lines else "No components found"

        if "updated" in result and result.get("updated"):
            # UI component update result
            return f"✓ UI Component updated: {result['segment_id']}"

        # Default: JSON dump with ASCII encoding to avoid surrogate issues
        return json.dumps(result, ensure_ascii=True, indent=2)


def serve_stdio(server: DsmMcpServer) -> None:
    import sys
    import io

    # Ensure UTF-8 encoding for stdin/stdout with surrogate handling
    if sys.platform == "win32":
        sys.stdin.reconfigure(encoding='utf-8', errors='surrogatepass')
        sys.stdout.reconfigure(encoding='utf-8', errors='surrogatepass')

    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            response = server.error(None, -32700, f"parse error: {exc}")
        else:
            response = server.handle(ensure_object(message, "message"))
        if response is not None:
            # Use ensure_ascii=True to avoid surrogate encoding issues
            output = json.dumps(response, ensure_ascii=True)
            sys.stdout.write(output + "\n")
            sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DSM Persistent Cognition MCP server")
    parser.add_argument("--store", default=".dsm/mcp-memory.json", type=Path)
    args = parser.parse_args(argv)
    serve_stdio(DsmMcpServer(args.store))
    return 0


def require_str(data: JSON, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return value


def optional_str(data: JSON, key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def optional_int(data: JSON, key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    return int(value)


def ensure_object(value: Any, name: str) -> JSON:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def ensure_str_list(value: Any, name: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name} must be a non-empty list")
    if not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"{name} must contain non-empty strings")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
