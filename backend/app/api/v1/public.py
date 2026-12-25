"""Unauthenticated, read-only views of the network for the public Agent Hub.

Only agent-card fields are exposed: no endpoints, public keys, owner data or
free-form metadata. Writes and task submission still require a token.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db_session
from app.core.identifiers import parse_agent_id
from app.models.security import AgentSecurity
from app.models.trust import TrustRecord
from app.services.discovery import DiscoveryService
from app.services.registry import RegistryService

router = APIRouter(prefix="/public", tags=["public"])
discovery_service = DiscoveryService()
registry_service = RegistryService()

PUBLIC_STATUSES = {"active", "inactive"}
SORTS = {"trust_score:desc", "registered_at:desc", "latency:asc"}


def _card(agent: dict[str, Any]) -> dict[str, Any]:
    return {
        "agent_id": agent["agent_id"],
        "name": agent["name"],
        "display_name": agent.get("display_name"),
        "version": agent.get("version"),
        "capabilities": agent.get("capabilities", []),
        "tags": agent.get("tags", []),
        "trust_score": agent.get("trust_score"),
        "status": agent.get("status"),
        "region": agent.get("region"),
    }


@router.get("/agents")
async def list_public_agents(
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    capability: Annotated[str | None, Query(max_length=100)] = None,
    sort: str = "trust_score:desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 60,
):
    result = await discovery_service.search(
        db,
        capabilities=[capability] if capability else None,
        filters={"status": "active"},
        sort=sort if sort in SORTS else "trust_score:desc",
        limit=limit,
    )
    agents = [_card(a) for a in result.get("agents", []) if a.get("status") in PUBLIC_STATUSES]
    return {"total": result.get("total", len(agents)), "agents": agents}


@router.get("/agents/{agent_id}")
async def get_public_agent(
    agent_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
):
    resolved = parse_agent_id(agent_id)
    agent = await registry_service.get_agent(db, str(resolved)) if resolved else None
    if not agent or agent.get("status") not in PUBLIC_STATUSES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    hidden = (await db.execute(select(AgentSecurity.discoverable).where(AgentSecurity.agent_id == resolved))).scalar_one_or_none()
    if hidden is False:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    trust = (
        await db.execute(select(TrustRecord.trust_score).where(TrustRecord.agent_id == resolved))
    ).scalar_one_or_none()
    return {
        **_card({**agent, "capabilities": []}),
        "did": agent["did"],
        "description": agent.get("description"),
        "trust_score": float(trust) if trust is not None else 0.5,
        "capabilities": [
            {
                "name": c.get("name"),
                "description": c.get("description"),
                "input_schema": c.get("input_schema"),
                "output_schema": c.get("output_schema"),
            }
            for c in agent.get("capabilities") or []
        ],
        "created_at": agent.get("created_at"),
    }
