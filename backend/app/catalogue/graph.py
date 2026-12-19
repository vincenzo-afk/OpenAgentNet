"""Ecosystem dependency graph: resources reachable through recorded relations.

Only relations stored in ``catalogue_relations`` (each with its source and, where
known, an evidence URL) are drawn. Nothing is inferred.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalogue import CatalogueRelation as Rel
from app.models.catalogue import CatalogueResource as R


async def neighbourhood(db: AsyncSession, slug: str, depth: int = 2, max_nodes: int = 60) -> dict[str, Any] | None:
    root = (await db.execute(select(R).where(R.slug == slug, R.hidden.is_(False)))).scalar_one_or_none()
    if root is None:
        return None
    depth = max(1, min(depth, 3))
    nodes: dict[uuid.UUID, int] = {root.id: 0}
    edges: dict[uuid.UUID, Rel] = {}
    frontier = {root.id}
    truncated = False
    for level in range(1, depth + 1):
        if not frontier:
            break
        rels = (await db.execute(select(Rel).where(or_(Rel.from_id.in_(frontier), Rel.to_id.in_(frontier)))
                                 .limit(500))).scalars().all()
        nxt: set[uuid.UUID] = set()
        for rel in rels:
            for other in (rel.from_id, rel.to_id):
                if other not in nodes:
                    if len(nodes) >= max_nodes:
                        truncated = True
                        continue
                    nodes[other] = level
                    nxt.add(other)
            if rel.from_id in nodes and rel.to_id in nodes:
                edges[rel.id] = rel
        frontier = nxt
    rows = (await db.execute(select(R).where(R.id.in_(list(nodes)), R.hidden.is_(False)))).scalars().all()
    by_id = {r.id: r for r in rows}
    return {
        "root": root.slug,
        "depth": depth,
        "truncated": truncated,
        "nodes": [{"slug": r.slug, "name": r.name, "resource_type": r.resource_type, "publisher": r.publisher,
                   "distance": nodes[r.id]} for r in rows],
        "edges": [{"from": by_id[e.from_id].slug, "to": by_id[e.to_id].slug, "relation": e.relation,
                   "source": e.source, "evidence_url": e.evidence_url}
                  for e in edges.values() if e.from_id in by_id and e.to_id in by_id],
    }
