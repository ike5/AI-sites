# Infrastructure: Railway, the database, backups and replication

## Today

- One Python process (FastAPI on uvicorn), started with `aisites serve --sites <folder>`.
- Storage is SQLite: one `site.db` per site plus the host's `platform.db`, with signing keys as files beside them.
- The host opens each site the first time it is asked for and keeps it open (`aisites/host.py`, `Host.app_for`).
- `serve` listens on `127.0.0.1:8000` by default and runs uvicorn with `proxy_headers=False`.
- Mail is SMTP only (`aisites/mail.py`).

## Must fix before going public

**Client addresses behind Railway's proxy.** `aisites/platform_web.py` takes the caller's address from the raw
connection. On Railway every request arrives from Railway's proxy, so every visitor has the same address. The
per-address limits (20 sign-in codes an hour, 20 assistant registrations an hour, 60 passkey challenges an hour,
`anonymous_per_day` visitor quotas) would then be shared by everyone, and a handful of sign-ups could lock out the
whole host.

Fix: a host-level setting, like the per-site `trust_proxy` limit, that says how many proxies sit in front of the
server. Read the client address from the right position in `X-Forwarded-For` (counting from the right, since the
leftmost entries are whatever the client sent). Use the same rule in every place that reads an address today
(`platform_web.py`, `actions.py`, `stream.py`, `identity.py`).

## The Railway setup

| Piece | Setting |
|---|---|
| Service | Built from a `Dockerfile` in the repository, installing `.[passkeys]` |
| Volume | Mounted at `/data`. The sites folder is `/data/sites` |
| Start command | `aisites host init /data/sites ... && aisites serve --sites /data/sites --host 0.0.0.0 --port $PORT` |
| Health check | A cheap route such as `GET /llms.txt`, so Railway knows when a new deploy is ready |
| Variables | Mail API key, backup credentials, and any other secrets. Never in files |
| Domain | Railway's domain to start; a custom domain before launch, because passkeys belong to the address and changing it later makes every passkey unusable |

Choose the final domain before the first real person registers a passkey. Passkey sign-up depends on it.

**Mail.** Railway allows outbound SMTP only on the Pro plan and above ([Railway outbound networking][rw-out]).
Sending through Resend's HTTPS API works on every plan, so add a `ResendMailer` beside `SmtpMailer` in
`aisites/mail.py` and keep SMTP for people who self-host. Hosts that send mail can use either.

## The database decision

Keep SQLite, one file per site. The reasons, in short:

- **Speed.** A query is a function call inside the process, with no network round trip. The code runs many small
  queries per request (about 260 SQL calls across 20 files), so a network database would be slower per request
  unless the query patterns were rewritten.
- **Fit.** One write changes a record, appends to the hash-chained history, and records the change and timers,
  all atomically. Bookings check and take capacity in one step. SQLite transactions do this well for one site.
- **Isolation.** A site is a file: easy to export, move, restore or delete on its own.
- **Redaction.** `PRAGMA secure_delete=ON` overwrites removed values. Postgres keeps old row versions until vacuum
  and keeps them in point-in-time backups for the whole retention period.

MongoDB is the weakest fit: it needs a replica set for multi-document transactions, and the app relies on links
between records and an ordered log, which it does not help with.

**Where Postgres does belong.** A host's own data (accounts, assistant connections, passkeys, and whatever a host
adds such as billing) may be shared with other services the host runs. A host that runs such services can keep
that data in Postgres. Site data stays in SQLite.

**The bigger limit is filtering, not the database.** Lists and search filter records in Python
(`aisites/site.py`, `Site.list`). Moving the filters into SQL (SQLite's JSON functions and its FTS5 full-text index)
lifts the "thousands, not millions" limit without changing database.

## Backups

Two layers:

1. **Railway volume backups.** Charged on their incremental size at the volume storage rate
   ([Railway pricing][rw-price]). Good for "undo the last day".
2. **Litestream to Cloudflare R2.** Streams every SQLite change off the machine, so a lost volume loses seconds,
   not a day. R2 storage is $0.015 per GB-month with no egress charge ([R2 pricing][r2]). Writes to R2 are billed
   per operation ($4.50 per million), and a short sync interval across many site files can run up that count, so
   set the interval deliberately and watch the first bill ([Litestream with R2][ls-r2]).

Litestream watches a list of database files. With one file per site, new sites must be added to its list, either by
generating its configuration at start-up or by running it from the app when a site is created. Test a full
restore before launch, and on a schedule after.

**Redaction and backups.** A redacted value stays in backups until they expire. Set backup retention to match the
promise made about redaction (for example 30 days), and say so in the redaction documentation.

## What replication looks like on Railway

**Services with a volume (this app today).**
- Replicas cannot be used with volumes, and a service can have one volume ([Railway volumes][rw-vol]).
- Scaling a volume-backed service to zero is not supported.
- A redeploy of a service with a volume is reported to cause a short interruption even with health checks. This
  is from a third-party article quoting Railway's docs; check it with a test deploy.
- So the site engine is one instance. Litestream gives recovery, not a second live copy.

**Services without a volume.** These can have replicas, up to 50 across regions, and Railway changes the replica
count without a full redeploy ([Railway scaling][rw-scale]). Other services a host
runs beside the engine (for example billing webhooks) can be stateless and scale this way.

**Railway Postgres.** Railway can turn a Postgres service into a high-availability cluster (Patroni, etcd and
HAProxy) with streaming replicas, and offers a read-only address for reports. It has been available to all users
since March 2026 ([Railway Postgres HA][rw-ha]). Each replica and etcd node has its own volume, billed as storage.

## How the service grows

| Stage | Shape | Good for |
|---|---|---|
| 1 | One engine service with a volume, Litestream to R2 | Launch, up to hundreds of sites |
| 2 | Postgres for the host's shared data; other services stateless with replicas | Thousands of sites |
| 3 | Several engine services, each with its own volume holding a share of the sites; a small router sends `/s/<name>/` to the right one | Tens of thousands of sites |

Stage 3 keeps SQLite's speed and isolation and adds capacity by adding cells. A site moves between cells by
copying its folder. It also limits the damage when one cell fails.

**Memory as sites grow.** The host keeps every site it has served open. With many sites this grows memory, and on
Railway memory is the largest cost. Close sites that have not been
used for a while (a least-recently-used cache) before stage 2.

## Build list

1. Proxy-address fix, with tests that a forged `X-Forwarded-For` is ignored.
2. `Dockerfile`, health check, start command.
3. `ResendMailer` over HTTPS.
4. Litestream with generated configuration; a restore drill.
5. Least-recently-used closing of idle sites.
6. Filters and search pushed into SQL (when a site's size needs it).
7. The host's data to Postgres, when another service needs to share it.

[rw-out]: https://docs.railway.com/networking/outbound-networking
[rw-price]: https://docs.railway.com/pricing/plans
[rw-vol]: https://docs.railway.com/volumes/reference
[rw-scale]: https://docs.railway.com/deployments/scaling
[rw-ha]: https://docs.railway.com/databases/postgresql-ha
[r2]: https://developers.cloudflare.com/r2/pricing/
[ls-r2]: https://litestream.io/guides/s3-compatible/
