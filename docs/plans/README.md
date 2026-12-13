# Plans

Planning documents for the open engine. Nothing here is built yet. Each document says what exists today, what to
build, the choices still open, and the order to build in.

Platform facts and prices were checked in December 2026. They change, so confirm them before relying on a number.

| Document | Covers |
|---|---|
| [infrastructure.md](infrastructure.md) | Running a host in production (Railway as the example), the database decision, backups, replication and growth |
| [frontend.md](frontend.md) | No pages for people: the AI is the interface; the few single-purpose browser steps that remain |
| [account-security.md](account-security.md) | Second factors and recovery once a site is live, and reminders through the owner's AI |
| [notifications.md](notifications.md) | Email, attention items and webhooks; why the engine sends no push notifications |
| [ranking.md](ranking.md) | Bayesian rankings that visitors vote on through their AI |
| [location.md](location.md) | Searching by distance ("hot dog carts within 1 km"), things that move, and a host-wide place index |
| [work-tracking.md](work-tracking.md) | What the to-do, kanban and team project templates still need: reading through references, a private activity log, "me", notifications |

## Suggested order

1. **Production basics** ([infrastructure.md](infrastructure.md)): the proxy-address fix, a Dockerfile, a Resend
   mailer over HTTPS, Litestream backups.
2. **Usage and limits for hosts**: per-site counters (storage, requests and bytes by door), limits per site, an
   operator API, events to a webhook. Any host running the engine for others needs these.
3. **No pages** ([frontend.md](frontend.md)): account operations for the AI, approval links.
4. **Security once live** ([account-security.md](account-security.md)).
5. **Webhooks** ([notifications.md](notifications.md)).
6. **Ranking** ([ranking.md](ranking.md)).
7. **Location search** ([location.md](location.md)). The single-site part is small and could come earlier.
