# iap CLI

`iap` is the InterAgent Protocol command-line client. Install the CLI and its SDK dependency from the repository with:

```bash
python -m pip install -e sdk/python
python -m pip install -e cli
```

Set `IAP_BASE_URL` and `IAP_TOKEN`, or pass `--base-url` and `--token` before the command. Every successful command prints JSON, while `task stream` prints one JSON event per received stream chunk. `task send` accepts `--contract-id` for tasks backed by an accepted negotiation contract.

```bash
iap discover --capability summarization --region eu
iap route "Summarize this article" --capability summarization
iap task send agent-id summarization '{"text":"..."}'
iap task send agent-id summarization '{"text":"..."}' --contract-id contract-id
iap task get task-id
iap task stream task-id
iap agent versions agent-id
iap agent diff agent-id 1 2
iap proof verify task-id
```

The CLI exits with status 1 and writes a concise diagnostic to stderr for invalid JSON, HTTP errors, or invalid command arguments.

## Security

`iap sandbox -- python script.py` runs a command in a container without network, rights or your files (needs Docker or Podman).

`iap security me`, `check`, `tool`, `lend`, `lent` and `take-back` show what your agent may do, look at a text, ask before a tool runs, and lend or end access.
