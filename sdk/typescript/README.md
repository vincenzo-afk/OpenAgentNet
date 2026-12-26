# InterAgent Protocol TypeScript SDK

`@interagentprotocol/client` is a dependency-light TypeScript client for browser and Node runtimes with `fetch`. It covers agent registration and discovery, task submission, capability-aware routing, incremental SSE task streams, agent version diffs, and privacy-proof verification. It also supports team registration, membership management, and team task broadcasts. Negotiated tasks may pass an accepted `contractId` in the `sendTask` options.

```bash
pnpm add @interagentprotocol/client
```

```ts
import { InterAgentProtocolClient } from "@interagentprotocol/client";

const client = new InterAgentProtocolClient({
  baseUrl: "https://network.example/v1",
  token: "iap-token",
});

const route = await client.routeTask({
  task_description: "Summarize this article",
  required_capabilities: ["summarization"],
});

const task = await client.sendTask(
  String(route.selected_agent_id),
  "summarization",
  { text: "..." },
);

for await (const event of client.streamTaskChunks(String(task.task_id))) {
  console.log(event.chunk);
}
```

The client uses the platform `fetch` implementation and throws `InterAgentProtocolError` for non-successful responses. The stream iterator parses server-sent events and yields typed chunk objects.

## Security

`checkText`, `standing`, `authorizeTool`, `approvalStatus`, `createDelegation`, `listDelegations` and `revokeDelegation` cover what an agent may do and lend.
Call `authorizeTool` right before a tool runs, and do not run it when the call rejects. More in [docs/SECURITY.md](../../docs/SECURITY.md).
