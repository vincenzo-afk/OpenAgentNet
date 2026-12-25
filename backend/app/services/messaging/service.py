from __future__ import annotations

import hashlib

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.core.config import get_settings
from app.core.crypto import base64_to_public_key, canonical_json_bytes, verify_signature
from app.core.identifiers import parse_agent_id
from app.core.anomaly import observe_anomaly
from app.core.outbound import post_json
from app.core.nats_client import publish_agent_announce, publish_to_agent, publish_to_team
from app.core.schema_validation import PayloadValidationError, validate_payload
from app.models.agent import Agent
from app.models.task import Task
from app.models.task_contract import TaskContract
from app.models.team import Team, TeamMember
from app.security import engine


def utcnow() -> datetime:
    return datetime.now(UTC)


PUSH_TIMEOUT_SECONDS = 5.0


def _parse_time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("since/until must be ISO-8601 timestamps") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _pushable(endpoint: str | None) -> bool:
    """Only push to real http(s) endpoints; ``inbox:`` and empty ones poll instead."""
    return bool(endpoint) and str(endpoint).startswith(("http://", "https://"))


class MessagingService:
    async def send_heartbeat(self, db: AsyncSession, agent_id: str) -> dict[str, Any]:
        """Record a heartbeat from an agent (PROTOCOL.md section 10)."""
        agent_uuid = parse_agent_id(agent_id)
        if not agent_uuid:
            raise ValueError("Invalid agent_id")
        result = await db.execute(
            select(Agent).where(Agent.id == agent_uuid, Agent.deleted_at.is_(None))
        )
        agent = result.scalar_one_or_none()
        if not agent:
            raise ValueError("Agent not found")
        if agent.status not in ("active", "inactive"):
            # A suspended agent must not switch itself back on by saying hello.
            raise PermissionError(f"Agent is {agent.status}")
        agent.last_seen_at = utcnow()
        agent.updated_at = utcnow()
        # A heartbeat is a liveness announcement: treat the agent as active so
        # host resolution (which filters on status='active') can dispatch tasks
        # to it (FR-REG-002).
        agent.status = "active"
        await db.flush()

        # Announce availability over NATS (PROTOCOL.md section 10)
        await publish_agent_announce(
            str(agent.id),
            {
                "type": "agent.announce",
                "agent_id": agent.did,
                "status": agent.status,
                "timestamp": utcnow().isoformat(),
            },
        )

        return {
            "agent_id": agent_id,
            "status": "ok",
            "last_seen_at": agent.last_seen_at.isoformat(),
        }

    async def mark_inactive_agents(self, db: AsyncSession) -> int:
        """Mark agents as inactive if they missed heartbeats (PROTOCOL.md section 10)."""
        from app.core.config import get_settings

        settings = get_settings()
        threshold = utcnow() - __import__("datetime").timedelta(
            seconds=settings.heartbeat_interval_seconds * settings.heartbeat_miss_threshold
        )
        result = await db.execute(
            select(Agent).where(
                Agent.status == "active",
                Agent.deleted_at.is_(None),
                Agent.last_seen_at < threshold,
            )
        )
        agents = result.scalars().all()
        for agent in agents:
            agent.status = "inactive"
            agent.updated_at = utcnow()
        if agents:
            await db.flush()
        return len(agents)

    @staticmethod
    def _capability_input_schema(agent: Agent, capability: str) -> dict[str, Any] | None:
        capabilities = agent.capabilities if isinstance(agent.capabilities, list) else []
        for item in capabilities:
            if isinstance(item, dict) and item.get("name") == capability:
                schema = item.get("input_schema")
                return schema if isinstance(schema, dict) else None
        return None

    async def send_message(
        self, db: AsyncSession, envelope: dict[str, Any], sender_id: str
    ) -> dict[str, Any]:
        # Left out when empty, so that the text an older client signed stays the same.
        envelope = {k: v for k, v in envelope.items() if k != "delegation_id" or v}
        delegation_id = envelope.get("delegation_id")
        if str(envelope.get("to", "")).startswith("team:"):
            return await self.broadcast_to_team(db, envelope, sender_id)

        # Check message deduplication (FR-MSG-005).
        # If the client supplies a message_id, reject exact repeats; otherwise
        # de-duplicate on the canonical envelope hash so identical re-sends are
        # not double-counted.
        message_id = envelope.get("message_id")
        envelope_hash = hashlib.sha256(
            canonical_json_bytes(
                {k: v for k, v in envelope.items() if k not in ("signature",)}
            )
        ).hexdigest()
        if message_id:
            try:
                msg_uuid = uuid.UUID(message_id)
            except (ValueError, AttributeError) as exc:
                raise ValueError("message_id must be a UUID") from exc
            existing = await db.execute(select(Task).where(Task.id == msg_uuid))
            if existing.scalar_one_or_none():
                raise ValueError("Duplicate message_id")
        else:
            existing = await db.execute(
                select(Task).where(Task.envelope_hash == envelope_hash, Task.from_agent_id == parse_agent_id(sender_id)).limit(1)
            )
            if existing.scalar_one_or_none():
                raise ValueError("Duplicate message")
            message_id = str(uuid.uuid4())

        # Check TTL enforcement (FR-MSG-006)
        ttl_seconds = envelope.get("ttl_seconds", 60)
        if ttl_seconds <= 0:
            raise ValueError("Message TTL has expired")

        # Resolve recipient by DID or UUID
        recipient_did = envelope.get("to", "")
        recipient_id = parse_agent_id(recipient_did)
        recipient_query = select(Agent).where(
            Agent.deleted_at.is_(None),
            Agent.status == "active",
        )
        if recipient_id:
            recipient_query = recipient_query.where(Agent.id == recipient_id)
        else:
            recipient_query = recipient_query.where(Agent.did == recipient_did)
        recipient_result = await db.execute(recipient_query)
        recipient = recipient_result.scalar_one_or_none()
        if not recipient:
            raise ValueError("Recipient not found or inactive")

        # Verify sender
        sender_id_resolved = parse_agent_id(sender_id)
        if not sender_id_resolved:
            raise ValueError("Sender not found")
        sender_result = await db.execute(
            select(Agent).where(
                Agent.id == sender_id_resolved,
                Agent.deleted_at.is_(None),
            )
        )
        sender = sender_result.scalar_one_or_none()
        if not sender:
            raise ValueError("Sender not found")

        # Verify signature if provided (FR-MSG-004)
        signature = envelope.get("signature")
        if get_settings().require_message_signatures and not signature:
            raise ValueError("Message signature is required")
        if signature:
            body = {k: v for k, v in envelope.items() if k != "signature"}
            canonical = canonical_json_bytes(body)
            public_key = base64_to_public_key(sender.public_key)
            if not verify_signature(public_key, signature, canonical):
                raise ValueError("Invalid message signature")

        task_data = envelope.get("task") or envelope.get("body") or envelope.get("payload") or {}
        if isinstance(task_data, str):
            capability = task_data
            task_data = {"name": task_data, "payload": envelope.get("payload", {})}
        elif isinstance(task_data, dict):
            capability = str(task_data.get("name") or task_data.get("slug") or "")
        else:
            capability = ""
            task_data = {}

        if get_settings().validate_task_payloads:
            input_schema = self._capability_input_schema(recipient, capability)
            if input_schema is not None:
                payload = task_data.get("payload", {}) if isinstance(task_data, dict) else {}
                try:
                    validate_payload(payload, input_schema)
                except PayloadValidationError:
                    await observe_anomaly(
                        str(sender.id),
                        "schema_violation",
                        threshold=3,
                    )
                    raise

        contract = None
        if envelope.get("contract_id"):
            try:
                contract_id = uuid.UUID(str(envelope["contract_id"]))
            except (ValueError, AttributeError) as exc:
                raise ValueError("Invalid contract_id") from exc
            contract_result = await db.execute(
                select(TaskContract).where(TaskContract.id == contract_id)
            )
            contract = contract_result.scalar_one_or_none()
            if not contract or contract.status != "active":
                raise ValueError("Task contract not found or inactive")
            if (
                contract.requester_id != sender.id
                or contract.target_id != recipient.id
                or contract.capability != capability
            ):
                raise ValueError("Task does not match the accepted contract")

        # The last thing before anything is stored or delivered. A good signature or contract does not replace it.
        cleared = await engine.send(db, sender.id, recipient.id, capability, {"task": task_data, "constraints": envelope.get("constraints") or {}},
                                    delegation_id=delegation_id, task_id=message_id)

        # Create task record
        task = Task(
            id=uuid.UUID(message_id),
            from_agent_id=sender.id,
            to_agent_id=recipient.id,
            capability_name=capability,
            payload=task_data,
            constraints=envelope.get("constraints", {}),
            status="pending",
            ttl_seconds=ttl_seconds,
            envelope_hash=envelope_hash,
            negotiation_id=contract.negotiation_id if contract else None,
            contract_id=contract.id if contract else None,
            security=cleared.mark,
        )
        db.add(task)
        await db.flush()
        # Commit now so the task row is visible to result reporters and
        # polling loops in other sessions immediately (FR-MSG-007).
        await db.commit()

        # Audit log: message sent (SECURITY.md requirement)
        await log_audit_event(
            db,
            event_type="message_sent",
            actor_id=sender.id,
            target_id=recipient.id,
            target_type="agent",
            payload={"message_id": message_id, "capability": capability},
        )

        # Deliver via NATS JetStream when available (DESIGN.md), AND as a
        # belt-and-suspenders measure always attempt direct HTTP delivery to
        # the agent's endpoint in the background: the NATS inbox-forwarding
        # push path has proven unreliable in long-running FastAPI processes,
        # so the synchronous HTTP attempt here guarantees delivery.
        # Agents running on personal computers usually have no reachable
        # endpoint: they pull work from GET /tasks/inbox instead. Keep the push
        # attempt short so the sender is never blocked by an unreachable host.
        delivery_mode = "queued"
        # A signed envelope goes out as it was signed; the marks are then in the task itself.
        sent = {**envelope, "message_id": message_id}
        if not signature:
            sent |= {"from": sender.did, "security": cleared.mark}
        if _pushable(recipient.endpoint):
            try:
                code = await post_json(recipient.endpoint, sent, timeout=PUSH_TIMEOUT_SECONDS)
                if code < 300:
                    delivery_mode = "http"
            except Exception:
                pass

        try:
            nats_ok = await publish_to_agent(str(recipient.id), sent)
            if nats_ok and delivery_mode == "queued":
                delivery_mode = "nats"
        except Exception:
            pass

        return {
            "message_id": message_id,
            "status": "queued",
            "delivery_mode": delivery_mode,
        }

    async def broadcast_to_team(
        self, db: AsyncSession, envelope: dict[str, Any], sender_id: str
    ) -> dict[str, Any]:
        team_ref = str(envelope.get("to", ""))
        if not team_ref.startswith("team:"):
            raise ValueError("Team destination must use team:<team_id>")
        try:
            team_id = uuid.UUID(team_ref[5:])
        except ValueError as exc:
            raise ValueError("Invalid team destination") from exc
        ttl_seconds = envelope.get("ttl_seconds", 60)
        if ttl_seconds <= 0:
            raise ValueError("Message TTL has expired")

        sender_uuid = parse_agent_id(sender_id)
        if not sender_uuid:
            raise ValueError("Sender not found")
        sender_result = await db.execute(
            select(Agent).where(Agent.id == sender_uuid, Agent.deleted_at.is_(None))
        )
        sender = sender_result.scalar_one_or_none()
        if not sender:
            raise ValueError("Sender not found")

        team_result = await db.execute(
            select(Team).where(Team.id == team_id, Team.status == "active")
        )
        team = team_result.scalar_one_or_none()
        if not team:
            raise ValueError("Team not found or inactive")
        members_result = await db.execute(
            select(Agent)
            .join(TeamMember, TeamMember.agent_id == Agent.id)
            .where(
                TeamMember.team_id == team_id,
                Agent.status == "active",
                Agent.deleted_at.is_(None),
            )
        )
        members = members_result.scalars().all()
        if not members:
            raise ValueError("Team has no active members")
        # One message becomes one task and one request per member, so outsiders may not send it.
        if sender.id != team.owner_agent_id and sender.id not in {m.id for m in members}:
            raise ValueError("Only the team's owner and members may message the team")

        signature = envelope.get("signature")
        if get_settings().require_message_signatures and not signature:
            raise ValueError("Message signature is required")
        if signature:
            body = {k: v for k, v in envelope.items() if k != "signature"}
            if not verify_signature(
                base64_to_public_key(sender.public_key),
                signature,
                canonical_json_bytes(body),
            ):
                raise ValueError("Invalid message signature")

        task_data = envelope.get("task") or envelope.get("body") or envelope.get("payload") or {}
        if isinstance(task_data, str):
            capability = task_data
            task_data = {"name": task_data, "payload": envelope.get("payload", {})}
        elif isinstance(task_data, dict):
            capability = str(task_data.get("name") or task_data.get("slug") or "")
        else:
            capability = ""
            task_data = {}

        original_message_id = envelope.get("message_id")
        envelope_hash = hashlib.sha256(canonical_json_bytes({k: v for k, v in envelope.items() if k != "signature"})).hexdigest()
        try:
            broadcast_id = uuid.UUID(original_message_id) if original_message_id else uuid.uuid4()
        except (ValueError, AttributeError):
            broadcast_id = uuid.uuid4()
        if original_message_id:
            again = await db.execute(select(Task.id).where(Task.envelope_hash == envelope_hash, Task.from_agent_id == sender.id).limit(1))
            if again.scalar_one_or_none():
                raise ValueError("Duplicate message_id")
        task_ids, reached, refused = [], [], None
        for member in members:
            # Being put on a team does not make an agent callable: its owner's rules still count.
            try:
                cleared = await engine.send(db, sender.id, member.id, capability, {"task": task_data, "constraints": envelope.get("constraints") or {}},
                                            operation="team.send")
            except engine.Refused as exc:
                refused = exc
                continue
            reached.append(member)
            task = Task(
                id=uuid.uuid4(),
                from_agent_id=sender.id,
                to_agent_id=member.id,
                conversation_id=uuid.UUID(envelope["conversation_id"])
                if envelope.get("conversation_id")
                else None,
                capability_name=capability,
                payload=task_data,
                constraints=envelope.get("constraints", {}),
                status="pending",
                ttl_seconds=ttl_seconds,
                envelope_hash=envelope_hash,
                security=cleared.mark,
            )
            db.add(task)
            task_ids.append(str(task.id))
        if not reached and refused is not None:
            raise refused
        await db.flush()
        await db.commit()
        await log_audit_event(
            db,
            event_type="team_message_broadcast",
            actor_id=sender.id,
            target_id=team_id,
            target_type="team",
            payload={"broadcast_id": str(broadcast_id), "task_ids": task_ids},
        )

        # The team subject reaches everyone who listens to it, so it is only used when nobody was left out.
        nats_ok = await publish_to_team(str(team_id), envelope) if len(reached) == len(members) else False
        http_delivered = 0
        for member in reached:
            if not _pushable(member.endpoint):
                continue
            try:
                if await post_json(member.endpoint, envelope, timeout=PUSH_TIMEOUT_SECONDS) < 300:
                    http_delivered += 1
            except Exception:  # nosec B112 - the task waits in the member's inbox
                continue
        return {
            "message_id": str(broadcast_id),
            "status": "queued",
            "delivery_mode": "team-nats" if nats_ok else "team-http",
            "member_count": len(reached),
            "http_delivered": http_delivered,
            "task_ids": task_ids,
        }

    async def get_message(
        self, db: AsyncSession, message_id: str, agent_id: str
    ) -> dict[str, Any] | None:
        resolved = parse_agent_id(agent_id)
        if not resolved:
            return None
        try:
            msg_uuid = uuid.UUID(message_id)
        except (ValueError, AttributeError):
            return None
        result = await db.execute(select(Task).where(Task.id == msg_uuid))
        task = result.scalar_one_or_none()
        if not task:
            return None

        # Check access
        if task.from_agent_id != resolved and task.to_agent_id != resolved:
            return None

        return self._task_to_dict(task)

    async def list_messages(
        self,
        db: AsyncSession,
        agent_id: str,
        direction: str | None = None,
        message_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
        capability: str | None = None,
    ) -> dict[str, Any]:
        agent_uuid = parse_agent_id(agent_id)
        if not agent_uuid:
            raise ValueError("Invalid agent_id")

        # Every filter runs in SQL so ``total`` and paging agree with ``items``.
        conditions = []
        if direction == "sent":
            conditions.append(Task.from_agent_id == agent_uuid)
        elif direction == "received":
            conditions.append(Task.to_agent_id == agent_uuid)
        else:
            conditions.append((Task.from_agent_id == agent_uuid) | (Task.to_agent_id == agent_uuid))
        if since:
            conditions.append(Task.created_at >= _parse_time(since))
        if until:
            conditions.append(Task.created_at <= _parse_time(until))
        if status:
            conditions.append(Task.status == status)
        if capability:
            conditions.append(Task.capability_name == capability)
        if message_type:
            conditions.append(Task.type == message_type)

        total_result = await db.execute(select(func.count(Task.id)).where(*conditions))
        total = total_result.scalar() or 0

        query = (
            select(Task)
            .where(*conditions)
            .order_by(Task.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await db.execute(query)
        items = [self._task_to_dict(t) for t in result.scalars().all()]

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": items,
        }

    async def claim_inbox(
        self, db: AsyncSession, agent_id: str, limit: int = 5
    ) -> list[dict[str, Any]]:
        """Hand pending tasks to the executor that polls for them.

        Each task is claimed exactly once (pending -> running), so two workers
        sharing one identity never run the same task twice. Tasks whose TTL ran
        out before anyone picked them up are closed as ``timeout``.
        """
        agent_uuid = parse_agent_id(agent_id)
        if not agent_uuid:
            raise ValueError("Invalid agent_id")
        now = utcnow()
        result = await db.execute(
            select(Task)
            .where(Task.to_agent_id == agent_uuid, Task.status.in_(("pending", "acked")))
            .order_by(Task.created_at.asc())
            .limit(max(1, min(limit, 20)) * 4)
            .with_for_update(skip_locked=True)
        )
        claimed: list[Task] = []
        changed = False
        for task in result.scalars().all():
            created = task.created_at or now
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            if (now - created).total_seconds() > (task.ttl_seconds or 60):
                task.status = "timeout"
                task.error_code = "TTL_EXPIRED"
                task.error_message = "No executor picked the task up before its TTL ran out"
                task.completed_at = now
                changed = True
                continue
            if len(claimed) < limit:
                # Sent under the rules of then, picked up under the rules of now.
                if reason := await engine.no_longer(db, task.from_agent_id, task.to_agent_id):
                    task.status, task.completed_at = "cancelled", now
                    task.error_code, task.error_message = "NOT_ALLOWED", reason[:500]
                    changed = True
                    continue
                task.status = "running"
                claimed.append(task)
                changed = True
        if changed:
            await db.flush()
            await db.commit()
        return [self._task_to_dict(t) for t in claimed]

    def _task_to_dict(self, task: Task) -> dict[str, Any]:
        capability = task.capability_name or ""
        if not capability and isinstance(task.payload, dict):
            capability = task.payload.get("name", task.payload.get("slug", ""))
        return {
            "message_id": str(task.id),
            "from_agent_id": str(task.from_agent_id),
            "to_agent_id": str(task.to_agent_id),
            "contract_id": str(task.contract_id) if task.contract_id else None,
            "capability": capability,
            "type": task.type or "task.request",
            "payload": task.payload,
            "status": task.status,
            "result": task.result,
            "error_code": task.error_code,
            "error_message": task.error_message,
            "execution_ms": task.execution_ms,
            "ttl_seconds": task.ttl_seconds,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "delivered_at": task.completed_at.isoformat() if task.completed_at else None,
            "security": getattr(task, "security", None),
        }
