from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from persistent_cognition.memory import DynamicSegmentedMemory


def generate_mermaid_graph(memory: DynamicSegmentedMemory, max_nodes: int = 50) -> str:
    """Generate Mermaid diagram of memory graph structure."""
    lines = ["graph TD"]

    # Add segments as nodes
    segments = list(memory.segments.values())[:max_nodes]
    for segment in segments:
        node_id = segment.id[:8]
        category = " → ".join(segment.category_path[-2:]) if len(segment.category_path) > 1 else segment.category_path[0]
        label = f"{category}<br/>{segment.description[:40]}..."
        lines.append(f'    {node_id}["{label}"]')

    # Add edges from graph
    added_edges = set()
    for segment in segments:
        node_id = segment.id[:8]
        for link_id in segment.links:
            if link_id in memory.segments:
                link_node_id = link_id[:8]
                edge_key = tuple(sorted([node_id, link_node_id]))
                if edge_key not in added_edges:
                    lines.append(f"    {node_id} --- {link_node_id}")
                    added_edges.add(edge_key)

    return "\n".join(lines)


def generate_category_tree_text(memory: DynamicSegmentedMemory) -> str:
    """Generate text representation of category tree."""
    lines = []

    def walk_node(node, indent: int = 0):
        prefix = "  " * indent
        count = len(node.segment_ids)
        lines.append(f"{prefix}├─ {node.name} ({count} segments)")
        for child in sorted(node.children.values(), key=lambda n: n.name):
            walk_node(child, indent + 1)

    walk_node(memory.categories.root)
    return "\n".join(lines)


def generate_graph_stats_text(memory: DynamicSegmentedMemory) -> str:
    """Generate detailed statistics about the memory graph."""
    stats = memory.stats()

    # Calculate additional metrics
    segments = list(memory.segments.values())
    if segments:
        avg_links = sum(len(s.links) for s in segments) / len(segments)
        avg_importance = sum(s.priorities.importance for s in segments) / len(segments)
        avg_recency = sum(s.priorities.recency for s in segments) / len(segments)

        # Find most connected segments
        most_connected = sorted(segments, key=lambda s: len(s.links), reverse=True)[:5]

        # Find most important segments
        most_important = sorted(segments, key=lambda s: s.priorities.importance, reverse=True)[:5]
    else:
        avg_links = 0
        avg_importance = 0
        avg_recency = 0
        most_connected = []
        most_important = []

    lines = [
        "=== DSM Memory Statistics ===",
        "",
        f"Total Segments: {stats['segments']}",
        f"Skill Kernels: {stats['skill_kernels']}",
        f"Categories: {stats['categories']}",
        f"Graph Edges: {stats['graph_edges']}",
        f"Estimated Tokens: {stats['estimated_tokens']:,}",
        f"Index Size: {stats['index_size']}",
        "",
        "=== Graph Metrics ===",
        f"Average Links per Segment: {avg_links:.2f}",
        f"Average Importance: {avg_importance:.3f}",
        f"Average Recency: {avg_recency:.3f}",
        "",
        "=== Most Connected Segments ===",
    ]

    for i, segment in enumerate(most_connected, 1):
        category = " → ".join(segment.category_path)
        lines.append(f"{i}. [{len(segment.links)} links] {category}: {segment.description[:60]}")

    lines.append("")
    lines.append("=== Most Important Segments ===")

    for i, segment in enumerate(most_important, 1):
        category = " → ".join(segment.category_path)
        lines.append(f"{i}. [importance={segment.priorities.importance:.3f}] {category}: {segment.description[:60]}")

    return "\n".join(lines)


def generate_html_visualization(memory: DynamicSegmentedMemory) -> str:
    """Generate interactive HTML visualization using vis.js."""
    segments = list(memory.segments.values())

    # Build nodes
    nodes = []
    for segment in segments:
        category = segment.category_path[-1] if segment.category_path else "General"
        nodes.append({
            "id": segment.id,
            "label": segment.description[:30] + "...",
            "title": f"{' → '.join(segment.category_path)}\n{segment.description}",
            "group": category,
            "value": segment.priorities.importance * 10,
        })

    # Build edges
    edges = []
    added_edges = set()
    for segment in segments:
        for link_id in segment.links:
            if link_id in memory.segments:
                edge_key = tuple(sorted([segment.id, link_id]))
                if edge_key not in added_edges:
                    edges.append({"from": segment.id, "to": link_id})
                    added_edges.add(edge_key)

    html = f"""<!DOCTYPE html>
<html>
<head>
    <title>DSM Memory Graph</title>
    <script type="text/javascript" src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
    <style>
        #graph {{
            width: 100%;
            height: 800px;
            border: 1px solid #ccc;
        }}
        body {{
            font-family: Arial, sans-serif;
            margin: 20px;
        }}
        h1 {{
            color: #333;
        }}
    </style>
</head>
<body>
    <h1>DSM Memory Graph Visualization</h1>
    <p>Segments: {len(segments)} | Edges: {len(edges)}</p>
    <div id="graph"></div>
    <script>
        var nodes = new vis.DataSet({nodes});
        var edges = new vis.DataSet({edges});
        var container = document.getElementById('graph');
        var data = {{
            nodes: nodes,
            edges: edges
        }};
        var options = {{
            nodes: {{
                shape: 'dot',
                scaling: {{
                    min: 10,
                    max: 30
                }},
                font: {{
                    size: 12
                }}
            }},
            edges: {{
                width: 0.5,
                color: {{inherit: 'from'}},
                smooth: {{
                    type: 'continuous'
                }}
            }},
            physics: {{
                stabilization: false,
                barnesHut: {{
                    gravitationalConstant: -8000,
                    springConstant: 0.001,
                    springLength: 200
                }}
            }},
            interaction: {{
                tooltipDelay: 200,
                hideEdgesOnDrag: true
            }}
        }};
        var network = new vis.Network(container, data, options);
    </script>
</body>
</html>"""

    return html
