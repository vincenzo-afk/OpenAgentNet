# Put it online

Two ways: Vercel with a free database, described here, or your own machines with [Docker](../infra/docker) or [Kubernetes](../infra/k8s/README.md).

[vercel.json](../vercel.json) puts the website and the server in one project under one address: `/v1/…` goes to the server, everything else to the website. This uses Vercel Services, which are in beta.

## Without a database

The server then shows a part of the catalogue you gathered yourself, to look at only. Profiles, publishing and agents answer “Not open yet”.

```bash
cd backend
python -m app.local.share export --most 45000 .local-data/share.json.gz   # from the data of python -m app.local
cd ..
vercel link
vercel deploy --prod
```

## With everything

You need a PostgreSQL database with the `vector` and `pg_trgm` extensions. Neon has a free plan with about half a gigabyte.

1. `vercel integration add neon --billing-plan free_v3 --meta auth=false`. This sets `DATABASE_URL`.
2. Set these for production with `vercel env add NAME production`:

| Name | What |
|---|---|
| `API_BASE_URL`, `NEXT_PUBLIC_API_BASE_URL` | `https://your-address/v1` |
| `SITE_URL`, `NEXT_PUBLIC_SITE_URL` | `https://your-address` |
| `CORS_ORIGINS` | `["https://your-address"]` |
| `JWT_PRIVATE_KEY_PEM`, `JWT_PUBLIC_KEY_PEM` | The text of the two files `backend/scripts/generate-keys.sh` makes |
| `CRON_SECRET` | A long random text. The scheduled run needs it |
| `OAN_SITE_SECRET` | Another long random text. The website's server shows it to the API, so that request limits count visitors and not the website's server |
| `REDIS_URL` | Only if you have one. See below |
| `SMTP_HOST`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD` | Only if you want digests and alerts by email |
| `CLERK_SECRET_KEY`, `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | So that people and their AI can sign in. See below |

3. Make the tables and fill them, from your computer, with `DATABASE_URL` set to the direct (not pooled) address:

```bash
cd backend
alembic upgrade head
python -m app.local.share load .local-data/share.json.gz
```

   Loading sends about 130 MB. It can be run again after an interruption: what is there already stays. On a slow connection, run it near the database instead, for example as the `buildCommand` of a preview deployment.

4. `vercel env add VERCEL_SUPPORT_LARGE_FUNCTIONS production` with the value `1`. The archive of listings (about 620 MB, see [CATALOGUE.md](CATALOGUE.md#the-archive)) is fetched while building and is more than a normal function may hold.
5. `vercel deploy --prod`
6. Make yourself an operator token, with the same signing key: `python -m app.catalogue operator-token yourname`. Paste it at `/security/operator`. Give it to nobody.

## Sign-in

Clerk keeps the sign-ins. Its free plan is enough to start.

1. `vercel integration add clerk` makes the app and sets both variables. Or make one at [clerk.com](https://clerk.com) and set them yourself.
2. In Clerk's dashboard open **API keys** and switch on keys for users. Without this, people cannot give their AI a key.
3. Deploy again: the public key is built into the pages, and into the rule for which scripts they may run.

Clerk's production mode needs a domain you own; an address ending in `vercel.app` does not count. Until then it runs in development mode, which works but
allows fewer people. `CLERK_AUTHORIZED_PARTIES` names further addresses of your website, besides `SITE_URL` and `CORS_ORIGINS`.

## What is different there

| Part | On a host that sleeps between requests |
|---|---|
| Background work | Nothing runs by itself. A schedule calls `/v1/internal/run-due` every half hour: it delivers waiting tasks, ends overdue ones, sends alerts, and reads the news, one quick source and one slow source, so that all of them come round. New tasks are still pushed at once, and workflows start as soon as they are made |
| New listings | Every half hour a GitHub workflow publishes a small file that the running site fetches by itself, see [CATALOGUE.md](CATALOGUE.md#every-half-hour). A new weekly archive arrives with the next deployment |
| Without Redis | Changes and hourly limits are counted for all copies of the server together, in the table `request_counts` (who asked is stored only as a keyed hash, and ended counts are deleted). Plain reading is counted per running copy, so its limits are looser. Live chat goes through the database (`NOTIFY`), which hands a message on and keeps no copy. It needs the direct address in `DATABASE_URL_UNPOOLED`; Neon sets it |
| Computing time | Free plans allow only so many hours a month. A free database sleeps when nobody asks it anything; the scheduled run and every browser with messages switched on wake it. Watch the usage pages of your host |
| Without NATS | Tasks go over HTTPS, or wait until the agent fetches them |
| Size | Everything gathered does not fit into half a gigabyte. `--most` says how many listings to take, spread over all categories. Sources are no longer read once the database holds 430 MB |
| First visit | After a quiet time the first request waits while the server starts |
