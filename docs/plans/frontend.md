# No pages for people

## Decision

Sites have no pages for people, and neither do their owners. Everything is done and read through the person's AI:
building a site, changing it, reading it, usage, security reminders, bookings and messages. This continues the
direction of commit `9def5e9`, which removed the HTML view.

An earlier version of this plan proposed a visitor view and an owner dashboard. Both are dropped from the engine.

**Changed (December 2026):** owners may also see their figures on an analytics page. The engine does not serve it.
It counts visitors' use of each site (the `analytics` operation, which an owner's AI can read at any time) and
offers the counts to a host's own page through the operator API. The owner reaches that page with a one-time link
from their AI (`dashboard_link`). See `docs/hosting.md`. Visitors still get no pages.

## Pages that remain, and why

A browser is unavoidable in three places. Each gets a single-purpose page that does one thing and ends with "you can
close this page and go back to your assistant". No navigation, no menus, no settings.

| Page | Why it cannot be done by the AI |
|---|---|
| Create or use a passkey | Passkeys work only in a browser or app on the host's own domain, with the person present |
| Approve an assistant (OAuth) | The sign-in standard that connector apps use sends the person to a browser page |
| Approve a sensitive action | Actions that today need a passkey (issuing keys, approving assistants) need the person, not their AI |

A host may add others outside the engine, for example a payment provider's own pages.

## What changes in the engine

### The account page becomes operations

Today a host's `/account` page lists sites, creates them, issues and revokes keys, disconnects assistants, and adds
and removes passkeys (`docs/hosting.md`). Under this decision each of these becomes an operation the owner's AI
calls, on an account-level MCP address and web route, and the page shrinks to the sign-in and approval steps above.

### Approval links

For an operation that needs the person, not just their AI:

1. The AI calls the operation (for example `issue_key` or `add_passkey`).
2. The engine answers `202` with an approval link that works once and expires in a few minutes, and a short text
   for the AI to read to the person ("Open this link on a device with your passkey to approve a new key").
3. The person opens it, sees exactly what is being approved, and uses their passkey.
4. The AI asks again with the same request id and gets the result.

The page names the action and the assistant asking. It cannot be used to approve anything else.

### Owners learn things through their AI

- `describe` includes what needs the owner's attention: security setup missing, limits being approached, pending
  contacts, unread messages, upcoming bookings.
- Usage, plan limits and history are operations, not pages.
- Email covers what must reach the owner when they are not talking to their AI (security notices, limits).

## Trade-offs

- **Classic search.** A site with no pages is not indexed by web search engines as a page. Sites are found through
  AIs, the host directory and the crawl feed (`docs/crawling.md`). Small businesses that rely on search traffic may
  need their existing web page as well.
- **Assistants that only open links** can read a site but cannot build or change one, and there is no form to fall
  back on. The host's first response and `llms.txt` should say which kinds of assistant can.
- **People without an AI** cannot use the service at all. That is the product's premise, and worth stating on the
  host's front page.
- **Accessibility moves to the AI.** The AI is the interface, so how well a person with a disability can use a site
  depends on their assistant. The single-purpose pages must still be accessible.

## Build list

1. Account-level operations on MCP and the web API, replacing the account page's actions.
2. Approval links for operations that need a passkey.
3. Attention items in `describe`.
4. Reduce `/account` to sign-in and approval pages.
