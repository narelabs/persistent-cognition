"""Index an entire codebase into DSM memory."""
from __future__ import annotations

import argparse
from pathlib import Path

from dsm import DynamicSegmentedMemory


DEFAULT_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".cpp", ".c", ".h", ".hpp",
    ".rs", ".go", ".rb", ".php", ".cs", ".swift", ".kt", ".scala",
    ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".xml", ".html", ".css",
}

DEFAULT_IGNORE = {
    "__pycache__", "node_modules", ".git", ".venv", "venv", "env",
    "dist", "build", ".next", ".nuxt", "target", "bin", "obj",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "coverage",
}


def should_index(path: Path, extensions: set[str], ignore: set[str]) -> bool:
    """Check if file should be indexed."""
    if any(part in ignore for part in path.parts):
        return False
    if path.suffix not in extensions:
        return False
    if path.stat().st_size > 500_000:  # Skip files > 500KB
        return False
    return True


def categorize_file(path: Path, root: Path) -> str:
    """Generate category path from file location."""
    relative = path.relative_to(root)
    parts = list(relative.parts[:-1])  # Exclude filename
    
    # Add language/type category
    ext = path.suffix.lstrip(".")
    lang_map = {
        "py": "Python",
        "js": "JavaScript",
        "ts": "TypeScript",
        "tsx": "TypeScript",
        "jsx": "JavaScript",
        "rs": "Rust",
        "go": "Go",
        "java": "Java",
        "cpp": "C++",
        "c": "C",
        "md": "Documentation",
        "json": "Config",
        "yaml": "Config",
        "yml": "Config",
        "toml": "Config",
    }
    
    lang = lang_map.get(ext, "Code")
    category = f"Project → {lang}"
    
    if parts:
        category += " → " + " → ".join(parts[:2])  # Max 2 levels deep
    
    return category


def index_project(
    project_path: Path,
    store_path: Path,
    extensions: set[str] | None = None,
    ignore: set[str] | None = None,
    chunk_size: int = 15_000,
    dry_run: bool = False,
) -> dict[str, int]:
    """Index entire project into DSM memory."""
    extensions = extensions or DEFAULT_EXTENSIONS
    ignore = ignore or DEFAULT_IGNORE
    
    memory = DynamicSegmentedMemory(
        store_path,
        segment_token_limit=chunk_size,
        active_segment_limit=10,
    )
    
    stats = {"files": 0, "segments": 0, "skipped": 0, "errors": 0}
    
    for file_path in project_path.rglob("*"):
        if not file_path.is_file():
            continue
            
        if not should_index(file_path, extensions, ignore):
            stats["skipped"] += 1
            continue
        
        try:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
            if not content.strip():
                stats["skipped"] += 1
                continue
            
            relative = file_path.relative_to(project_path)
            category = categorize_file(file_path, project_path)
            
            # Add file header with metadata
            header = f"File: {relative}\nPath: {file_path}\n\n"
            full_content = header + content
            
            if dry_run:
                print(f"[DRY RUN] Would index: {relative} → {category}")
                stats["files"] += 1
                continue
            
            segments = memory.write(
                full_content,
                description=f"Source code from {relative}",
                category_path=category,
                importance=0.7,
                metadata={
                    "file_path": str(file_path),
                    "relative_path": str(relative),
                    "extension": file_path.suffix,
                    "size": file_path.stat().st_size,
                },
            )
            
            stats["files"] += 1
            stats["segments"] += len(segments)
            print(f"✓ Indexed: {relative} → {len(segments)} segments")
            
        except Exception as exc:
            print(f"✗ Error indexing {file_path}: {exc}")
            stats["errors"] += 1
    
    if not dry_run:
        memory.save()
        print(f"\n📊 Memory stats: {memory.stats()}")
    
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Index entire codebase into DSM persistent memory"
    )
    parser.add_argument(
        "project",
        type=Path,
        help="Path to project directory to index",
    )
    parser.add_argument(
        "--store",
        type=Path,
        default=Path(".dsm/project-memory.json"),
        help="DSM storage path (default: .dsm/project-memory.json)",
    )
    parser.add_argument(
        "--extensions",
        help="Comma-separated file extensions to index (e.g., .py,.js,.md)",
    )
    parser.add_argument(
        "--ignore",
        help="Comma-separated directories to ignore (e.g., node_modules,dist)",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=15000,
        help="Max tokens per segment (default: 15000)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be indexed without actually indexing",
    )
    
    args = parser.parse_args()
    
    if not args.project.exists():
        print(f"Error: Project path does not exist: {args.project}")
        return 1
    
    extensions = None
    if args.extensions:
        extensions = {ext.strip() if ext.startswith(".") else f".{ext.strip()}"
                     for ext in args.extensions.split(",")}
    
    ignore = None
    if args.ignore:
        ignore = {name.strip() for name in args.ignore.split(",")}
    
    print(f"🔍 Indexing project: {args.project}")
    print(f"💾 Storage: {args.store}")
    if args.dry_run:
        print("🏃 DRY RUN MODE - no changes will be made")
    print()
    
    stats = index_project(
        args.project,
        args.store,
        extensions=extensions,
        ignore=ignore,
        chunk_size=args.chunk_size,
        dry_run=args.dry_run,
    )
    
    print(f"\n✅ Indexing complete!")
    print(f"   Files indexed: {stats['files']}")
    print(f"   Segments created: {stats['segments']}")
    print(f"   Files skipped: {stats['skipped']}")
    print(f"   Errors: {stats['errors']}")
    
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
