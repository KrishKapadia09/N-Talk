"""
Join graph over the live schema.

Feed FK pairs in, get shortest join paths out. Put the path text in the
prompt. LLM stops guessing joins because it doesn't have to guess anymore.
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class FKEdge:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


class JoinGraph:
    def __init__(self, edges: List[FKEdge]):
        self.edges = edges
        self._adj: Dict[str, List[Tuple[str, FKEdge]]] = defaultdict(list)
        for e in edges:
            self._adj[e.from_table.lower()].append((e.to_table.lower(), e))
            # reverse direction too — join works both ways
            rev = FKEdge(e.to_table, e.to_column, e.from_table, e.from_column)
            self._adj[e.to_table.lower()].append((e.from_table.lower(), rev))

    @classmethod
    def from_introspected_fks(cls, fk_rows: List[dict]) -> "JoinGraph":
        """
        fk_rows: list of {"table": str, "column": str, "ref_table": str, "ref_column": str}
        This is exactly what SQLAlchemy Inspector.get_foreign_keys() gives you
        per table, flattened.
        """
        edges = []
        for row in fk_rows:
            edges.append(FKEdge(row["table"], row["column"], row["ref_table"], row["ref_column"]))
        return cls(edges)

    def shortest_path(self, start: str, end: str) -> Optional[List[FKEdge]]:
        """BFS shortest join path between two tables. None if unreachable."""
        start, end = start.lower(), end.lower()
        if start == end:
            return []
        visited = {start}
        queue = deque([(start, [])])
        while queue:
            node, path = queue.popleft()
            for neighbor, edge in self._adj.get(node, []):
                if neighbor in visited:
                    continue
                new_path = path + [edge]
                if neighbor == end:
                    return new_path
                visited.add(neighbor)
                queue.append((neighbor, new_path))
        return None

    def path_for_tables(self, tables: List[str]) -> List[FKEdge]:
        """
        Steiner-ish approximation: connect tables one at a time to the
        growing connected set via shortest path. Good enough for 3-15
        table joins — exact Steiner tree is NP-hard and overkill here.
        """
        tables = [t.lower() for t in tables if t]
        if len(tables) < 2:
            return []
        connected = {tables[0]}
        all_edges: List[FKEdge] = []
        seen_edge_keys = set()
        remaining = tables[1:]
        for t in remaining:
            best_path = None
            for c in connected:
                p = self.shortest_path(c, t)
                if p is not None and (best_path is None or len(p) < len(best_path)):
                    best_path = p
            if best_path:
                for e in best_path:
                    key = (e.from_table.lower(), e.from_column.lower(), e.to_table.lower(), e.to_column.lower())
                    if key not in seen_edge_keys:
                        seen_edge_keys.add(key)
                        all_edges.append(e)
                    connected.add(e.from_table.lower())
                    connected.add(e.to_table.lower())
            connected.add(t)
        return all_edges

    def render_join_hint(self, tables: List[str]) -> str:
        """Human/LLM-readable join path block for the prompt."""
        edges = self.path_for_tables(tables)
        if not edges:
            return ""
        lines = ["Join Path (use these exact ON conditions, do not invent others):"]
        for e in edges:
            lines.append(f"  {e.from_table}.{e.from_column} = {e.to_table}.{e.to_column}")
        return "\n".join(lines)

    def neighbors_of(self, table: str) -> List[str]:
        table = table.lower()
        return sorted({n for n, _ in self._adj.get(table, [])})