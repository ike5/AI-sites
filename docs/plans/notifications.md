# Notifications

## Recommendation

1. **Email** for what must reach an owner when they are not talking to their AI: security notices and limits.
2. **Attention items through the owner's AI**: `describe` lists pending contacts, unread messages, upcoming
   bookings and missing security setup, so the AI raises them in the next conversation
   ([frontend.md](frontend.md)).
3. **Webhooks**: a site calls an address the owner chooses when something happens. The owner's own tools and AI
   agents can then text them, post to their team chat or summarise the day, in the way they already prefer. Webhooks
   are listed as not built (README, milestone 3). This is the main way to get urgent events to an owner quickly.
4. **No push notifications from the engine.**

## Why not push

- **Push needs an app or an installed web app.** Sites and owners have no pages ([frontend.md](frontend.md)), so
  there is nothing to install. Web push on iPhone and iPad also works only once a web app has been added to the
  Home Screen ([WebKit, Declarative Web Push][webkit]; [Apple, web push][apple-push]).
- **The owner's AI and tools are the better notifier.** With webhooks, delivery is whatever the owner already uses.
- **Most events are not urgent.** Email and a daily digest cover them.

## What would justify push later

Bookings and messages are time-sensitive for restaurants, salons and shops, and security alerts should arrive in
minutes. If owners' tools cannot cover these through webhooks, a minimal native app for push and for approving
sensitive actions with the phone's passkey is the narrowest way to add it.

## Events

| Event | Webhook | Email | Why |
|---|---|---|---|
| New booking, booking cancelled | Yes | Optional, or in a digest | Time-sensitive for the businesses the templates target |
| New message through a form | Yes | Optional, or in a digest | Customers expect quick replies |
| A contact asks to be known | Yes | Optional | Someone is waiting for approval |
| An assistant connects, or a key is issued | Yes | Yes | If the owner did not do it, they need to know now |
| New sign-in from a new device | No | Yes | Account-level, not site-level |
| Nearing or reaching a limit | Yes | Yes | Not urgent, but the owner must act |
| Feature news, tips | No | Opt-in only | Never through webhooks |

Never put private content in a notification that may show on a lock screen: "New booking for Friday", not the
guest's name and number.

## Webhooks design

- Owner sets the address and the events through their AI (`set_webhook`).
- Each delivery is signed with a secret the owner holds, so the receiver can check it came from the site.
- Retries with backoff for a day; a delivery log the AI can read (`webhook_deliveries`).
- Addresses must be public `https://`, with the same guards as the client-metadata fetch (no private network
  addresses, no redirects, time and size limits).

## Build list

1. Attention items in `describe`.
2. Webhooks: events, signed deliveries, retries, delivery log.
3. Notification preferences shared with email.

[webkit]: https://webkit.org/?p=16535
[apple-push]: https://developer.apple.com/documentation/usernotifications/sending-web-push-notifications-in-web-apps-and-browsers
