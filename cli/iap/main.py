from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from iap import sandbox
from interagentprotocol import InterAgentProtocolClient, InterAgentProtocolError


def _json(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, default=str)


def _payload(value: str) -> dict[str, Any]:
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("payload must be a JSON object")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="iap", description="InterAgent Protocol command-line client")
    parser.add_argument("--base-url", default=os.getenv("IAP_BASE_URL", "http://localhost:8000/v1"))
    parser.add_argument("--token", default=os.getenv("IAP_TOKEN"))
    commands = parser.add_subparsers(dest="command", required=True)

    discover = commands.add_parser("discover", help="find registered agents")
    discover.add_argument("--capability")
    discover.add_argument("--region")
    discover.add_argument("--tag", action="append", dest="tags")
    discover.add_argument("--min-trust-score", type=float)
    discover.add_argument("--limit", type=int, default=10)

    route = commands.add_parser("route", help="select an agent for a task")
    route.add_argument("description")
    route.add_argument("--capability", action="append", dest="capabilities", default=[])
    route.add_argument("--region")
    route.add_argument("--limit", type=int, default=5)

    team = commands.add_parser("team", help="manage teams")
    team_commands = team.add_subparsers(dest="team_command", required=True)
    team_create = team_commands.add_parser("create")
    team_create.add_argument("name")
    team_create.add_argument("--description")
    team_create.add_argument("--member", action="append", dest="member_agent_ids", default=[])
    team_commands.add_parser("list")
    team_commands.choices["list"].add_argument("--limit", type=int, default=20)
    team_commands.choices["list"].add_argument("--offset", type=int, default=0)
    team_get = team_commands.add_parser("get")
    team_get.add_argument("team_id")
    team_add = team_commands.add_parser("add-member")
    team_add.add_argument("team_id")
    team_add.add_argument("agent_id")
    team_remove = team_commands.add_parser("remove-member")
    team_remove.add_argument("team_id")
    team_remove.add_argument("agent_id")
    team_send = team_commands.add_parser("send")
    team_send.add_argument("team_id")
    team_send.add_argument("capability")
    team_send.add_argument("payload", help="JSON object")
    team_send.add_argument("--ttl-seconds", type=int, default=60)
    team_send.add_argument("--constraints", default="{}", help="JSON object")

    task = commands.add_parser("task", help="work with tasks")
    task_commands = task.add_subparsers(dest="task_command", required=True)
    send = task_commands.add_parser("send")
    send.add_argument("executor_id")
    send.add_argument("capability")
    send.add_argument("payload", help="JSON object")
    send.add_argument("--ttl-seconds", type=int, default=60)
    send.add_argument("--constraints", default="{}", help="JSON object")
    send.add_argument("--contract-id", help="accepted negotiation contract identifier")
    send.add_argument("--delegation-id", help="access another agent lent to you")
    get = task_commands.add_parser("get")
    get.add_argument("task_id")
    stream = task_commands.add_parser("stream")
    stream.add_argument("task_id")

    agent = commands.add_parser("agent", help="inspect agent history")
    agent_commands = agent.add_subparsers(dest="agent_command", required=True)
    versions = agent_commands.add_parser("versions")
    versions.add_argument("agent_id")
    versions.add_argument("--limit", type=int, default=50)
    diff = agent_commands.add_parser("diff")
    diff.add_argument("agent_id")
    diff.add_argument("from_revision", type=int)
    diff.add_argument("to_revision", type=int)

    security = commands.add_parser("security", help="what your agent may do, and access it lends")
    security_commands = security.add_subparsers(dest="security_command", required=True)
    security_commands.add_parser("me", help="state and policy of the signed-in agent")
    check = security_commands.add_parser("check", help="look at a text by fixed rules")
    check.add_argument("text")
    tool = security_commands.add_parser("tool", help="ask whether a tool may be used now")
    tool.add_argument("tool")
    tool.add_argument("arguments", nargs="?", default="{}", help="JSON object")
    tool.add_argument("--task-id")
    lend = security_commands.add_parser("lend", help="let another agent make some of your calls")
    lend.add_argument("agent_id")
    lend.add_argument("capabilities", nargs="+")
    lend.add_argument("--target", action="append", dest="targets", help="only towards this agent; repeat for more")
    lend.add_argument("--hours", type=float, default=1)
    lend.add_argument("--needs-approval", action="store_true")
    security_commands.add_parser("lent", help="access lent by and to your agent")
    take_back = security_commands.add_parser("take-back", help="end access you lent")
    take_back.add_argument("delegation_id")

    box = commands.add_parser("sandbox", help="run a command in a container without network, rights or your files")
    box.add_argument("--image", default=sandbox.IMAGE)
    box.add_argument("--folder", type=Path, help="show it this folder, to read only")
    box.add_argument("--write", action="store_true", help="let it change that folder")
    box.add_argument("--network", action="store_true", help="let it use the network")
    box.add_argument("--memory", default="512m")
    box.add_argument("--cpus", type=float, default=1.0)
    box.add_argument("--seconds", type=float, default=60)
    box.add_argument("argv", nargs="+", metavar="-- command", help="what to run, after --")

    proof = commands.add_parser("proof", help="verify a privacy-preserving task proof")
    proof_commands = proof.add_subparsers(dest="proof_command", required=True)
    verify = proof_commands.add_parser("verify")
    verify.add_argument("task_id")
    return parser


def run(args: argparse.Namespace) -> int:
    if args.command == "sandbox":
        return sandbox.run(args.argv, seconds=args.seconds, image=args.image, folder=args.folder, write=args.write, network=args.network,
                           memory=args.memory, cpus=args.cpus)
    with InterAgentProtocolClient(args.base_url, token=args.token) as client:
        if args.command == "discover":
            print(_json(client.discover(
                args.capability,
                region=args.region,
                tags=args.tags,
                min_trust_score=args.min_trust_score,
                limit=args.limit,
            )))
        elif args.command == "route":
            print(_json(client.route_task(
                args.description,
                args.capabilities,
                constraints={"region": args.region} if args.region else {},
                limit=args.limit,
            )))
        elif args.command == "team":
            if args.team_command == "create":
                print(_json(client.create_team(
                    args.name,
                    description=args.description,
                    member_agent_ids=args.member_agent_ids,
                )))
            elif args.team_command == "list":
                print(_json(client.list_teams(limit=args.limit, offset=args.offset)))
            elif args.team_command == "get":
                print(_json(client.get_team(args.team_id)))
            elif args.team_command == "add-member":
                print(_json(client.add_team_member(args.team_id, args.agent_id)))
            elif args.team_command == "remove-member":
                print(_json(client.remove_team_member(args.team_id, args.agent_id)))
            elif args.team_command == "send":
                print(_json(client.send_team_task(
                    args.team_id,
                    args.capability,
                    _payload(args.payload),
                    constraints=_payload(args.constraints),
                    ttl_seconds=args.ttl_seconds,
                )))
        elif args.command == "task":
            if args.task_command == "send":
                print(_json(client.send_task(
                    args.executor_id,
                    args.capability,
                    _payload(args.payload),
                    constraints=_payload(args.constraints),
                    ttl_seconds=args.ttl_seconds,
                    contract_id=args.contract_id,
                    delegation_id=args.delegation_id,
                )))
            elif args.task_command == "get":
                print(_json(client.get_task(args.task_id)))
            elif args.task_command == "stream":
                for event in client.stream_task_chunks(args.task_id):
                    print(_json(event), flush=True)
        elif args.command == "agent":
            if args.agent_command == "versions":
                print(_json(client.list_agent_versions(args.agent_id, limit=args.limit)))
            else:
                print(_json(client.diff_agent_versions(args.agent_id, args.from_revision, args.to_revision)))
        elif args.command == "security":
            if args.security_command == "me":
                print(_json(client.standing()))
            elif args.security_command == "check":
                print(_json(client.check_text(args.text)))
            elif args.security_command == "tool":
                print(_json(client.authorize_tool(args.tool, _payload(args.arguments), task_id=args.task_id)))
            elif args.security_command == "lend":
                print(_json(client.create_delegation(
                    args.agent_id,
                    args.capabilities,
                    targets=args.targets,
                    hours=args.hours,
                    needs_approval=args.needs_approval,
                )))
            elif args.security_command == "lent":
                print(_json(client.list_delegations()))
            else:
                client.revoke_delegation(args.delegation_id)
                print("ended")
        elif args.command == "proof" and args.proof_command == "verify":
            print(_json(client.verify_privacy_proof(args.task_id)))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (InterAgentProtocolError, ValueError, json.JSONDecodeError) as exc:
        print(f"iap: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
