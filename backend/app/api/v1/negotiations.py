from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import acts_for, get_db_session, require_scope
from app.schemas.negotiation import (
    NegotiationDetail,
    NegotiationListResponse,
    NegotiationProposalRequest,
    NegotiationProposalResponse,
    NegotiationRespondRequest,
    NegotiationResponseSchema,
)
from app.services.negotiation import NegotiationService

router = APIRouter(prefix="/negotiations", tags=["negotiations"])
negotiation_service = NegotiationService()


@router.post("", response_model=NegotiationProposalResponse, status_code=status.HTTP_201_CREATED)
async def create_proposal(
    body: NegotiationProposalRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("negotiate:create"))],
):
    try:
        requester_id = payload.get("agent_id", "")
        result = await negotiation_service.create_proposal(
            db,
            requester_id=requester_id,
            target_id=body.target_id,
            proposal=body.model_dump(),
        )
        return NegotiationProposalResponse(**result)
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=NegotiationListResponse)
async def list_negotiations(
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("negotiate:read"))],
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    agent_id = payload.get("agent_id", "")
    try:
        result = await negotiation_service.list_negotiations(
            db,
            agent_id=agent_id,
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        )
        return NegotiationListResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{negotiation_id}/respond", response_model=NegotiationResponseSchema)
async def respond_to_negotiation(
    negotiation_id: str,
    body: NegotiationRespondRequest,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("negotiate:respond"))],
):
    try:
        actor_id = payload.get("agent_id", "")
        result = await negotiation_service.respond(
            db,
            negotiation_id=negotiation_id,
            response=body.model_dump(),
            actor_id=actor_id,
        )
        return NegotiationResponseSchema(**result)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/{negotiation_id}", response_model=NegotiationDetail)
async def get_negotiation(
    negotiation_id: str,
    db: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    payload: Annotated[dict, Depends(require_scope("negotiate:read"))],
):
    negotiation = await negotiation_service.get_negotiation(db, negotiation_id)
    # Terms are between the two sides; to anyone else the negotiation does not exist.
    if not negotiation or not (acts_for(payload, negotiation["requester_id"])
                               or acts_for(payload, negotiation["target_id"])):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Negotiation not found")
    return NegotiationDetail(**negotiation)
