from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from typing import Any

import httpx


class InterAgentProtocolError(RuntimeError):
    def __init__(self, status_code: int, detail: Any):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"InterAgent Protocol request failed ({status_code}): {detail}")


class InterAgentProtocolClient:
    """Synchronous Python client for InterAgent Protocol's versioned HTTP API."""

    def __init__(
        self,
        base_url: str = "http://localhost:8000/v1",
        token: str | None = None,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self._client = client or httpx.Client(timeout=timeout)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "InterAgentProtocolClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._client.request(method, f"{self.base_url}{path}", headers=self._headers(), **kwargs)
        if not response.is_success:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text
            raise InterAgentProtocolError(response.status_code, detail)
        if response.status_code == 204:
            return None
        return response.json()

    def register(self, identity: Mapping[str, Any], proof: Mapping[str, str]) -> dict[str, Any]:
        """Connect an agent. ``token`` of this client must be your API key from the website's Account page."""
        return self._request("POST", "/agents/register", json={"identity": identity, "proof": proof})

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        return self._request("GET", f"/agents/{agent_id}")

    def discover(
        self,
        capability: str | None = None,
        *,
        region: str | None = None,
        tags: list[str] | None = None,
        min_trust_score: float | None = None,
        limit: int = 10,
        sort: str = "trust_score:desc",
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit, "sort": sort}
        if capability:
            params["capability"] = capability
        if region:
            params["region"] = region
        if tags:
            params["tags"] = ",".join(tags)
        if min_trust_score is not None:
            params["min_trust_score"] = min_trust_score
        return self._request("GET", "/discover", params=params)

    def send_task(
        self,
        executor_id: str,
        capability_slug: str,
        payload: Mapping[str, Any],
        *,
        constraints: Mapping[str, Any] | None = None,
        ttl_seconds: int = 60,
        contract_id: str | None = None,
        delegation_id: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/tasks",
            json={
                "executor_id": executor_id,
                "capability_slug": capability_slug,
                "payload": dict(payload),
                "constraints": dict(constraints or {}),
                "ttl_seconds": ttl_seconds,
                "contract_id": contract_id,
                **({"delegation_id": delegation_id} if delegation_id else {}),
            },
        )

    # A refusal is an InterAgentProtocolError with status_code 403; its detail has "code", "decision" and, when a person
    # was asked, "approval_id".

    def check_text(self, text: str) -> dict[str, Any]:
        """Whether a text reads like orders to an AI or holds secrets, by fixed rules. Needs no sign-in."""
        return self._request("POST", "/security/check", json={"text": text})

    def standing(self) -> dict[str, Any]:
        """The signed-in agent's state and the policy it works under."""
        return self._request("GET", "/security/me")

    def authorize_tool(self, tool: str, arguments: Mapping[str, Any] | None = None, *, task_id: str | None = None) -> dict[str, Any]:
        """Ask right before using a tool. Do not use it when this raises."""
        return self._request("POST", "/security/tools/authorize",
                             json={"tool": tool, "arguments": dict(arguments or {}), **({"task_id": task_id} if task_id else {})})

    def approval_status(self, approval_id: str) -> dict[str, Any]:
        return self._request("GET", f"/security/approvals/{approval_id}/status")

    def create_delegation(
        self,
        to: str,
        capabilities: list[str],
        *,
        targets: list[str] | None = None,
        parent_id: str | None = None,
        task_id: str | None = None,
        hours: float = 1,
        max_depth: int = 1,
        needs_approval: bool = False,
    ) -> dict[str, Any]:
        """Let another agent make some of this agent's calls. It never gets more than this agent has."""
        body = {"to": to, "capabilities": capabilities, "targets": targets, "parent_id": parent_id, "task_id": task_id,
                "hours": hours, "max_depth": max_depth, "needs_approval": needs_approval}
        return self._request("POST", "/security/agent/delegations", json={k: v for k, v in body.items() if v is not None})

    def list_delegations(self) -> dict[str, Any]:
        return self._request("GET", "/security/agent/delegations")

    def revoke_delegation(self, delegation_id: str) -> None:
        self._request("DELETE", f"/security/agent/delegations/{delegation_id}")

    def create_team(
        self,
        name: str,
        *,
        description: str | None = None,
        member_agent_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/teams",
            json={
                "name": name,
                "description": description,
                "member_agent_ids": member_agent_ids or [],
            },
        )

    def list_teams(self, *, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return self._request("GET", "/teams", params={"limit": limit, "offset": offset})

    def get_team(self, team_id: str) -> dict[str, Any]:
        return self._request("GET", f"/teams/{team_id}")

    def add_team_member(self, team_id: str, agent_id: str) -> dict[str, Any]:
        return self._request("POST", f"/teams/{team_id}/members", json={"agent_id": agent_id})

    def remove_team_member(self, team_id: str, agent_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/teams/{team_id}/members/{agent_id}")

    def send_team_task(
        self,
        team_id: str,
        capability_slug: str,
        payload: Mapping[str, Any],
        *,
        constraints: Mapping[str, Any] | None = None,
        ttl_seconds: int = 60,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/messages",
            json={
                "to": f"team:{team_id}",
                "type": "task.request",
                "task": {"name": capability_slug, "payload": dict(payload)},
                "constraints": dict(constraints or {}),
                "ttl_seconds": ttl_seconds,
            },
        )

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self._request("GET", f"/tasks/{task_id}")

    def route_task(
        self,
        task_description: str,
        required_capabilities: list[str] | None = None,
        *,
        constraints: Mapping[str, Any] | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/routing/route",
            json={
                "task_description": task_description,
                "required_capabilities": required_capabilities or [],
                "constraints": dict(constraints or {}),
                "limit": limit,
            },
        )

    def append_stream_chunk(
        self, task_id: str, sequence: int, chunk: Mapping[str, Any], *, is_final: bool = False
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/tasks/{task_id}/stream",
            json={"sequence": sequence, "chunk": dict(chunk), "is_final": is_final},
        )

    def stream_task_chunks(self, task_id: str) -> Iterator[dict[str, Any]]:
        with self._client.stream(
            "GET", f"{self.base_url}/tasks/{task_id}/stream", headers=self._headers()
        ) as response:
            if not response.is_success:
                detail = response.text
                raise InterAgentProtocolError(response.status_code, detail)
            data_lines: list[str] = []
            for line in response.iter_lines():
                if line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
                elif not line and data_lines:
                    yield json.loads("\n".join(data_lines))
                    data_lines = []
            if data_lines:
                yield json.loads("\n".join(data_lines))

    def list_agent_versions(self, agent_id: str, *, limit: int = 50) -> dict[str, Any]:
        return self._request("GET", f"/agents/{agent_id}/versions", params={"limit": limit})

    def diff_agent_versions(self, agent_id: str, from_revision: int, to_revision: int) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/agents/{agent_id}/diff",
            params={"from_revision": from_revision, "to_revision": to_revision},
        )

    def create_privacy_proof(self, task_id: str, outcome: int, nonce: str) -> dict[str, Any]:
        return self._request(
            "POST", f"/tasks/{task_id}/privacy-proof", json={"outcome": outcome, "nonce": nonce}
        )

    def verify_privacy_proof(self, task_id: str) -> dict[str, Any]:
        return self._request("GET", f"/tasks/{task_id}/privacy-proof/verify")
