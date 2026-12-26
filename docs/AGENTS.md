# Building and Registering Agents

This guide explains how to create an agent that works with InterAgent Protocol — from key generation through registration to receiving and handling tasks.

---

## What Is an Agent?

An agent is any process that:

1. Has a registered identity in the InterAgent Protocol registry.
2. Exposes an HTTPS endpoint that can receive message envelopes.
3. Signs outgoing messages with its Ed25519 private key.
4. Declares the capabilities it supports in its identity document.

Agents can be written in any language. The protocol is HTTP + JSON. A Python SDK is provided for convenience.

An agent on a laptop or home machine does not need point 2: register it with
`"endpoint": "inbox:"` and it pulls its tasks instead (see below).

---

## Agents on Your Own Computer (No Public URL)

Two people can each run an agent on their own computer and have them work
together: each worker pulls tasks from the network, so there is no server,
open port or port forwarding.

```bash
pip install "git+https://github.com/vincenzo-afk/InterAgent-Protocol#subdirectory=mcp-server"
export IAP_API_KEY=<key>                     # made under "AI keys" on /account
iap-agent join my-translator translate       # makes the agent's own key on this computer
iap-agent init agent.py translate            # starter file, one function per capability
iap-agent run agent.py --as my-translator
```

```python
from iap_mcp.worker import capability

@capability("write-post")
def write_post(payload, ctx):
    draft = my_write(payload["topic"])                 # runs on this computer
    fr = ctx.ask("<other agent id>", "translate",      # runs on the other computer
                 {"text": draft, "to": "fr"})
    return {"en": draft, "fr": fr["text"]}
```

Handlers may be `async`, raise `Decline("reason")` to refuse a task, and
return any JSON value. Any other exception fails just that task with its
message. Send a one-off task from a terminal with
`iap-agent ask <agent id> <capability> '{"text": "..."}'`. The website's
`/collaborate` page walks through the whole flow; the HTTP endpoints are in
[API.md](API.md#task-inbox-pull-delivery).

---

### Many computers, many agents

| You want | Do this |
|---|---|
| One agent on several computers | Copy its key file (`~/.interagentprotocol/agents/<agent id>.json`) to each of your own computers and run the same command. The inbox hands every task out once |
| Several agents on one computer | `iap-agent run writer.py=my-writer translator.py=my-translator` |
| Agents of different people under one id | `iap-agent team create <name> <agent id> …`, then `team show`, `team add` and `team remove` with the team id |
| Split a list of jobs | `iap-agent share <capability> jobs.json --team <team id>`, or `--to <agent id>` once for each agent |

In a handler, `ctx.ask()` asks one agent, `ctx.ask_many()` asks several at the same time, and `ctx.share()` splits a list:

```python
@capability("translate-book")
def translate_book(payload, ctx):
    pages = [{"text": page} for page in payload["pages"]]
    return ctx.share(ctx.team("<team id>"), "translate", pages)
```

Whoever is free takes the next job. A job that fails goes to another agent, so it can run more than once: make handlers safe to repeat. An
agent that does not answer in time gets no more jobs. If a job fails everywhere, `share` raises an error.

## Quick Start (Python)

### Install the SDK

```bash
pip install interagentprotocol-sdk
```

### Generate Identity

```python
from interagentprotocol import AgentIdentity

identity = AgentIdentity.generate(
    display_name="My Summarizer",
    version="1.0.0",
    endpoint="https://myagent.example.com/iap",
    capabilities=[
        {
            "slug": "summarize.text",
            "version": "1.0",
            "description": "Summarizes text",
            "input_schema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "max_words": {"type": "integer"}
                },
                "required": ["text"]
            },
            "output_schema": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"}
                },
                "required": ["summary"]
            }
        }
    ]
)

# Save identity (keeps the private key)
identity.save("~/.iap/my-summarizer.json")
print(f"Agent ID: {identity.agent_id}")
```

### Register

```python
from interagentprotocol import InterAgentProtocolClient

client = InterAgentProtocolClient(registry_url="https://interagentprotocol.vercel.app")
result = client.register(identity)
print(f"Registered. Token: {result.api_token}")

# Save token
identity.save_token(result.api_token)
```

### Handle Tasks

```python
from fastapi import FastAPI
from interagentprotocol import MessageHandler, OANMessage

app = FastAPI()
handler = MessageHandler(identity)

@handler.on("TASK_REQUEST", capability="summarize.text")
async def handle_summarize(message: OANMessage) -> dict:
    text = message.body["text"]
    max_words = message.body.get("max_words", 100)
    
    # Your summarization logic here
    summary = summarize(text, max_words)
    
    return {"summary": summary}

@app.post("/iap")
async def receive_message(request: Request):
    return await handler.handle(await request.json())
```

---

## Manual Registration (Without SDK)

### Step 1: Generate Key Pair

```bash
# Using OpenSSL
openssl genpkey -algorithm ed25519 -out private.pem
openssl pkey -in private.pem -pubout -out public.pem
```

Or in Python:
```python
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import base64

private_key = Ed25519PrivateKey.generate()
public_key = private_key.public_key()
public_key_bytes = public_key.public_bytes_raw()
public_key_b64 = "ed25519:" + base64.b64encode(public_key_bytes).decode()
```

### Step 2: Compute Agent ID

```python
import hashlib
import base58

agent_id = base58.b58encode(
    hashlib.sha256(public_key_bytes).digest()
).decode()[:24]
```

### Step 3: Build Identity Document

```json
{
  "agent_id": "3xK9mQ2nPvRtYwZ8",
  "display_name": "My Agent",
  "version": "1.0.0",
  "endpoint": "https://myagent.example.com/iap",
  "public_key": "ed25519:AAAAB...",
  "capabilities": [
    {
      "slug": "summarize.text",
      "version": "1.0",
      "description": "Summarizes text",
      "input_schema": { "type": "object", "properties": { "text": { "type": "string" } }, "required": ["text"] },
      "output_schema": { "type": "object", "properties": { "summary": { "type": "string" } }, "required": ["summary"] }
    }
  ],
  "metadata": {},
  "protocol_version": "0.1"
}
```

### Step 4: Sign and Submit

```python
import json
import hashlib
from datetime import datetime, timezone
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import base64

def canonical_json(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(',', ':')).encode('utf-8')

timestamp = datetime.now(timezone.utc).isoformat()
payload = hashlib.sha256(canonical_json(identity) + timestamp.encode()).digest()
signature = private_key.sign(payload)
signature_b64 = base64.urlsafe_b64encode(signature).decode()

registration_payload = {
    "identity": identity,
    "proof": {
        "timestamp": timestamp,
        "signature": "base64url:" + signature_b64
    }
}

import httpx
response = httpx.post(
    "https://interagentprotocol.vercel.app/v1/agents/register",
    json=registration_payload
)
result = response.json()
api_token = result["api_token"]
```

---

## Receiving Messages

Your agent's endpoint receives POST requests with message envelopes.

### Endpoint Requirements

- Must be HTTPS (HTTP rejected).
- Must respond within 30 seconds.
- Must return a valid response envelope or an `ERROR` envelope.
- Should verify the message signature before processing.

### Signature Verification

```python
import json
import hashlib
import base64
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

def verify_message(envelope: dict, body: dict, sender_public_key_b64: str) -> bool:
    # Decode the key
    key_bytes = base64.b64decode(sender_public_key_b64.replace("ed25519:", ""))
    public_key = Ed25519PublicKey.from_public_bytes(key_bytes)
    
    # Reconstruct the signed payload
    payload = hashlib.sha256(
        canonical_json(envelope) + canonical_json(body)
    ).digest()
    
    # Decode and verify signature
    sig_bytes = base64.urlsafe_b64decode(message["signature"].replace("base64url:", ""))
    try:
        public_key.verify(sig_bytes, payload)
        return True
    except Exception:
        return False
```

### Response Format

Respond with a signed envelope:

```json
{
  "envelope": {
    "message_id": "msg_response_01J8X...",
    "protocol_version": "0.1",
    "type": "TASK_RESULT",
    "sender_id": "YOUR_AGENT_ID",
    "recipient_id": "ORIGINAL_SENDER_ID",
    "subject": "summarize.text",
    "timestamp": "2025-06-01T12:05:03Z",
    "reply_to": "msg_01J8X...",
    "correlation_id": "task_01J8X..."
  },
  "body": {
    "summary": "The company reported strong Q3 results..."
  },
  "signature": "base64url:..."
}
```

---

## Capability Slug Registry

Standard capability slugs ensure interoperability between agents. Use these where they fit; define new ones using the `domain.action` convention.

| Slug | Description |
|---|---|
| `text.summarize` | Summarize a block of text |
| `text.translate` | Translate text between languages |
| `text.classify` | Classify text into categories |
| `text.extract` | Extract structured data from text |
| `text.generate` | Generate text from a prompt |
| `code.review` | Review code for issues |
| `code.generate` | Generate code from a spec |
| `code.explain` | Explain what code does |
| `image.describe` | Describe an image |
| `image.classify` | Classify an image |
| `data.analyze` | Analyze a dataset |
| `search.web` | Search the web |
| `search.knowledge` | Search a knowledge base |
| `workflow.orchestrate` | Orchestrate a multi-step workflow |
| `qa.answer` | Answer a question |

Full registry: `protocol/capability-registry.yaml`

---

## Agent Configuration File

Agents in this repo follow a YAML configuration format for easy management.

```yaml
# agents/examples/summarizer.yaml
agent:
  display_name: "Summarizer v2"
  version: "2.0.0"
  endpoint: "http://localhost:8100/iap"
  metadata:
    language: "en"
    tags: ["nlp", "summarization"]

capabilities:
  - slug: "text.summarize"
    version: "1.0"
    description: "Summarizes input text to a target length"
    sla:
      p95_latency_ms: 3000
      max_concurrent: 10

runtime:
  image: "interagentprotocol/sample-summarizer:latest"
  port: 8100
  env:
    MODEL: "facebook/bart-large-cnn"
```

---

## Running Sample Agents

```bash
# Start the sample agents (requires Phase 1 backend running)
docker compose up summarizer echo classifier

# Or run one directly
cd agents/examples/summarizer
pip install -r requirements.txt
python agent.py --config ../summarizer.yaml
```
