from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from persistent_cognition.memory import DynamicSegmentedMemory


class UXMapping:
    """Maps user-visible UI components to their AST locations."""

    def __init__(self, memory: DynamicSegmentedMemory):
        self.memory = memory
        self.category_path = ("Project", "Architecture", "Mapping")

    def register_component(
        self,
        file_path: str | Path,
        component_name: str,
        user_description_ru: str,
        user_description_en: str,
        *,
        component_type: str = "component",
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Register a UI component mapping.

        Args:
            file_path: Path to the source file
            component_name: Name of the component/function/class
            user_description_ru: How user sees this component (Russian)
            user_description_en: How user sees this component (English)
            component_type: Type of component (component, button, form, page, etc.)
            metadata: Additional metadata

        Returns:
            Segment ID of the created mapping
        """
        file_path = Path(file_path).resolve()

        # Extract code location info
        location_info = self._extract_location(file_path, component_name)

        # Build mapping text
        text = self._build_mapping_text(
            file_path=file_path,
            component_name=component_name,
            user_description_ru=user_description_ru,
            user_description_en=user_description_en,
            component_type=component_type,
            location_info=location_info,
        )

        # Store in DSM
        meta = metadata or {}
        meta.update({
            "file_path": str(file_path),
            "component_name": component_name,
            "component_type": component_type,
            "line_start": location_info.get("line_start"),
            "line_end": location_info.get("line_end"),
        })

        segments = self.memory.write(
            text=text,
            description=f"UX Mapping: {user_description_en}",
            category_path=self.category_path,
            importance=0.7,
            metadata=meta,
        )

        return segments[0].id if segments else ""

    def find_component(self, user_query: str) -> list[dict[str, Any]]:
        """Find components by user description.

        Args:
            user_query: User's description of what they're looking for

        Returns:
            List of matching components with their file paths
        """
        context = self.memory.active_context(
            query=user_query,
            k=10,
            skill_k=0,
        )

        results = []
        for item in context.selected:
            segment = item.segment
            # Only return mappings from our category
            if segment.category_path == self.category_path:
                results.append({
                    "segment_id": segment.id,
                    "file_path": segment.metadata.get("file_path"),
                    "component_name": segment.metadata.get("component_name"),
                    "component_type": segment.metadata.get("component_type"),
                    "line_start": segment.metadata.get("line_start"),
                    "line_end": segment.metadata.get("line_end"),
                    "description": segment.description,
                    "text": segment.text,
                    "score": item.total_score,
                })

        return results

    def update_component(
        self,
        segment_id: str,
        user_description_ru: str | None = None,
        user_description_en: str | None = None,
    ) -> None:
        """Update component descriptions."""
        segment = self.memory.segments.get(segment_id)
        if not segment:
            raise ValueError(f"Segment {segment_id} not found")

        # Re-extract location info
        file_path = Path(segment.metadata["file_path"])
        component_name = segment.metadata["component_name"]
        location_info = self._extract_location(file_path, component_name)

        # Use existing descriptions if not provided
        if user_description_ru is None or user_description_en is None:
            # Parse existing text to extract descriptions
            existing = self._parse_mapping_text(segment.text)
            user_description_ru = user_description_ru or existing.get("user_description_ru", "")
            user_description_en = user_description_en or existing.get("user_description_en", "")

        # Rebuild text
        text = self._build_mapping_text(
            file_path=file_path,
            component_name=component_name,
            user_description_ru=user_description_ru,
            user_description_en=user_description_en,
            component_type=segment.metadata.get("component_type", "component"),
            location_info=location_info,
        )

        # Update segment
        embedding = self.memory.embedding_model.encode(text)
        segment.update_text(text, f"UX Mapping: {user_description_en}", embedding)

    def _extract_location(self, file_path: Path, component_name: str) -> dict[str, Any]:
        """Extract line numbers and context for a component."""
        if not file_path.exists():
            return {}

        try:
            source = file_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(file_path))

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                    if node.name == component_name:
                        return {
                            "line_start": node.lineno,
                            "line_end": node.end_lineno,
                            "type": type(node).__name__,
                        }
        except Exception:
            # If AST parsing fails, try simple regex
            try:
                source = file_path.read_text(encoding="utf-8")
                lines = source.split("\n")
                for i, line in enumerate(lines, 1):
                    if re.search(rf"\b(def|class)\s+{re.escape(component_name)}\b", line):
                        return {"line_start": i, "line_end": None, "type": "unknown"}
            except Exception:
                pass

        return {}

    def _build_mapping_text(
        self,
        file_path: Path,
        component_name: str,
        user_description_ru: str,
        user_description_en: str,
        component_type: str,
        location_info: dict[str, Any],
    ) -> str:
        """Build the mapping text for storage."""
        lines = [
            f"# UX-to-AST Mapping: {component_name}",
            "",
            "## User View (Как видит пользователь)",
            f"**RU:** {user_description_ru}",
            f"**EN:** {user_description_en}",
            "",
            "## Code Location (Расположение в коде)",
            f"**File:** `{file_path}`",
            f"**Component:** `{component_name}`",
            f"**Type:** {component_type}",
        ]

        if location_info:
            if location_info.get("line_start"):
                lines.append(f"**Lines:** {location_info['line_start']}", )
                if location_info.get("line_end"):
                    lines[-1] += f"-{location_info['line_end']}"
            if location_info.get("type"):
                lines.append(f"**AST Type:** {location_info['type']}")

        return "\n".join(lines)

    def _parse_mapping_text(self, text: str) -> dict[str, str]:
        """Parse mapping text to extract descriptions."""
        result = {}

        ru_match = re.search(r"\*\*RU:\*\*\s*(.+)", text)
        if ru_match:
            result["user_description_ru"] = ru_match.group(1).strip()

        en_match = re.search(r"\*\*EN:\*\*\s*(.+)", text)
        if en_match:
            result["user_description_en"] = en_match.group(1).strip()

        return result


def register_ui_component(
    memory: DynamicSegmentedMemory,
    file_path: str,
    component_name: str,
    user_description_ru: str,
    user_description_en: str,
    component_type: str = "component",
) -> str:
    """Convenience function to register a UI component mapping."""
    mapper = UXMapping(memory)
    return mapper.register_component(
        file_path=file_path,
        component_name=component_name,
        user_description_ru=user_description_ru,
        user_description_en=user_description_en,
        component_type=component_type,
    )


def find_ui_component(memory: DynamicSegmentedMemory, user_query: str) -> list[dict[str, Any]]:
    """Convenience function to find UI components by user description."""
    mapper = UXMapping(memory)
    return mapper.find_component(user_query)
