from __future__ import annotations

from typing import Annotated
from uuid import UUID as _UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db_session, require_scope
from app.schemas.memory import (
    MemoryListResponse,
    MemoryObjectResponse,
    MemorySearchRequest,
    MemorySearchResponse,
    MemoryWriteRequest,
)
from app.services.memory import MemoryService

router = APIRouter(prefix="/memory", tags=["memory"])
memory_service = MemoryService()


@router.post("", response_model=MemoryObjectResponse, status_code=status.HTTP_201_CREATED)
async def write_memory(
    body: MemoryWriteRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("memory:write"))],
):
    try:
        agent_id = payload.get("agent_id", "")
        result = await memory_service.write_memory(
            db,
            owner_agent_id=agent_id,
            namespace=body.namespace,
            key=body.key,
            data=body.data,
            permissions=[p.model_dump() for p in body.permissions] if body.permissions else None,
            ephemeral=body.ephemeral,
            ttl_seconds=body.ttl_seconds,
            embedding=body.embedding,
            scope=body.scope,
            team_id=body.team_id,
            origin=body.origin,
        )
        return MemoryObjectResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/search", response_model=MemorySearchResponse)
async def search_memory(
    body: MemorySearchRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("memory:read"))],
):
    try:
        result = await memory_service.search_memory(
            db,
            agent_id=payload.get("agent_id", ""),
            embedding=body.embedding,
            namespace=body.namespace,
            limit=body.limit,
            offset=body.offset,
        )
        return MemorySearchResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/{memory_id}", response_model=MemoryObjectResponse)
async def read_memory(
    memory_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("memory:read"))],
):
    agent_id = payload.get("agent_id", "")
    try:
        memory_id = str(_UUID(memory_id))
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid memory id")
    memory = await memory_service.read_memory(db, agent_id, memory_id)
    if not memory:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    return MemoryObjectResponse(**memory)


@router.put("/{memory_id}", response_model=MemoryObjectResponse)
async def update_memory(
    memory_id: str,
    body: MemoryWriteRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("memory:write"))],
):
    """Update an existing memory object (owner only)."""
    agent_id = payload.get("agent_id", "")
    try:
        memory_id = str(_UUID(memory_id))
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid memory id")
    try:
        result = await memory_service.update_memory(
            db,
            agent_id=agent_id,
            memory_id=memory_id,
            data=body.data,
            data_type=body.data_type,
            permissions=[p.model_dump() for p in body.permissions] if body.permissions else None,
            embedding=body.embedding,
            scope=body.scope,
            team_id=body.team_id,
            origin=body.origin,
        )
        return MemoryObjectResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.get("", response_model=MemoryListResponse)
async def list_memory(
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("memory:read"))],
    namespace: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    agent_id = payload.get("agent_id", "")
    result = await memory_service.list_memory(
        db, agent_id=agent_id, namespace=namespace, limit=limit, offset=offset
    )
    return MemoryListResponse(**result)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("memory:write"))],
):
    agent_id = payload.get("agent_id", "")
    try:
        memory_id = str(_UUID(memory_id))
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid memory id")
    try:
        await memory_service.delete_memory(db, agent_id, memory_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
