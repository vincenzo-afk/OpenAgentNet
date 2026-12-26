# InterAgent Protocol Python SDK

The Python SDK provides a synchronous client for the InterAgent Protocol HTTP API. It supports registration, discovery, task submission, capability-aware routing, incremental task-result streaming, agent version history and diffs, and privacy-proof verification. It also supports team registration, membership management, and team task broadcasts. Negotiated tasks may pass an accepted `contract_id` to `send_task`.

```bash
python -m pip install interagentprotocol
```

```python
from interagentprotocol import InterAgentProtocolClient

with InterAgentProtocolClient("https://network.example/v1", token="iap-token") as client:
    route = client.route_task("Summarize this article", ["summarization"])
    task = client.send_task(
        route["selected_agent_id"],
        "summarization",
        {"text": "..."},
    )
    for event in client.stream_task_chunks(task["task_id"]):
        print(event["chunk"])
```

The client raises `InterAgentProtocolError` for non-successful responses. The streaming iterator consumes the server-sent event stream and yields decoded JSON events in sequence order.

## Security

`check_text`, `standing`, `authorize_tool`, `approval_status`, `create_delegation`, `list_delegations` and `revoke_delegation` cover what an agent may do and lend.
Call `authorize_tool` right before a tool runs, and do not run it when the call raises. More in [docs/SECURITY.md](../../docs/SECURITY.md).
