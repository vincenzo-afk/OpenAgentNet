# Kubernetes deployment

The `interagentprotocol.yaml` bundle provides a baseline deployment for one InterAgent Protocol region. It includes a PostgreSQL StatefulSet, Redis deployment, a three-replica NATS JetStream cluster, three backend replicas, and a migration Job. The NATS cluster uses a headless service so StatefulSet members can form stable routes.

Before applying the bundle, replace the example values in `interagentprotocol-secrets` with values from a sealed-secret or external-secret workflow. Do not commit production credentials. Replace the backend image with the image built by the project’s release pipeline.

The signing keys are not part of the image. Create them and store them as a secret before the first start:

```bash
bash backend/scripts/generate-keys.sh
kubectl create namespace interagentprotocol --dry-run=client -o yaml | kubectl apply -f -
kubectl -n interagentprotocol create secret generic interagentprotocol-jwt-keys \
  --from-file=jwt_private.pem=backend/keys/jwt_private.pem \
  --from-file=jwt_public.pem=backend/keys/jwt_public.pem
```

Agents that run inside the cluster have private addresses: set `ALLOW_PRIVATE_ENDPOINTS: "true"` in `interagentprotocol-config` if the server should push tasks to them, and `METRICS_TOKEN` if `/metrics` is reachable from outside.

The bundle does not include the website. Wherever you run it, set `API_BASE_URL` to the API as its server reaches it and `NEXT_PUBLIC_API_BASE_URL` to the public address. Signed-in requests pass through that server, so also set `FORWARDED_ALLOW_IPS` on the API to the addresses of the website server and ingress; see [docs/SECURITY.md](../../docs/SECURITY.md#signing-in-on-the-website).

Apply the baseline with:

```bash
kubectl apply -k infra/k8s
kubectl -n interagentprotocol rollout status statefulset/iap-nats
kubectl -n interagentprotocol wait --for=condition=complete job/interagentprotocol-migrations
kubectl -n interagentprotocol rollout status deployment/interagentprotocol
```

NATS lets in only the API, with `NATS_API_PASSWORD` from `interagentprotocol-secrets`; both NATS passwords must start with a letter. The network policy `iap-nats` closes its ports to everything else, if your cluster enforces such policies. To connect regions through leaf nodes, also open port 7422 there for the other region.

For a second region, create an overlay that changes `REGION`, `REGISTRY_ID`, `NATS_URL`, and the registry peer endpoint. Connect independent regional NATS clusters through the `leafnodes` block or use a routed super-cluster when operational policy allows it. PostgreSQL and Redis in this baseline are single-region stateful services; use managed multi-region equivalents for production failover.
