# Account security once a site is live

## What "2FA" means here

Two-factor sign-in usually means a password plus a code. This service has no passwords.

- **A passkey is already two factors**: something you have (the device) and something you are or know (the
  fingerprint, face or device PIN that unlocks it). It also cannot be phished, because it only works on the host's
  real address.
- **The emailed code is one factor**, and it is the weak way in. Today it already cannot hand out control on an
  account that has a passkey: approving an assistant, issuing keys and confirming an AI's sign-up need the passkey
  as well (`docs/hosting.md`, "Passkeys").

So the job is not to add a second factor to passkeys. It is to make sure a person cannot lose their only way in,
and that the weak paths cannot take over the account.

## What to require or recommend when a site goes live

| Measure | Why | Required? |
|---|---|---|
| A second passkey, on another device or a security key | Covers a lost or broken phone, and passkeys that do not sync | Strongly recommended; reminders until done |
| Recovery codes (10 single-use codes, shown once) | A way in with no device at all | Strongly recommended |
| A confirmed email address | Security notices, and the last-resort reset | Required by hosts that send security notices |
| An authenticator app (TOTP) | A second factor for the emailed-code path, for people who want one | Optional |

If sign-up is by passkey (a planned host feature), every account starts with one passkey, so "set up 2FA"
becomes "add a backup".

### Rules to tighten

- **Sign-in by emailed code alone** gets read-only access to the account until a passkey, recovery code or TOTP
  code is also given. It already cannot hand out control; extend that to billing changes, email address changes and
  deleting a site.
- **The lost-passkey reset** (24-hour wait, notice by email) stays as the last resort. For accounts with a live,
  paid site, consider a 72-hour wait, or a recovery code instead.
- **Keys are outside all of this.** An owner key, account key or assistant connection is a bearer secret: whoever
  holds it has control, with no second factor. Reduce the damage instead:
  - Show every key and connection with when it was last used, and email when a new one is made (already listed in
    the host's notices).
  - Offer keys that expire, and keys limited to a role (the role system already exists for sites).
  - Allow connecting an assistant with a limited role. Today a connected assistant always gets the full power of
    the owner key (`docs/hosting.md`, "Limits").

## Reminders

Remind through every channel the owner actually sees, and stop as soon as it is done.

| When | Where | What |
|---|---|---|
| The moment the site goes live | The AI's answer when the site is published | "Add a backup passkey" and "Save your recovery codes", each as an approval link |
| Day 1, 7 and 30 after going live | Email, if the host sends mail | One short reminder each, then stop |
| Through the owner's AI | The `describe` operation returns a `security_todo` list for the owner | The AI can mention it ("Your account has only one passkey. Want to add a backup?") |

There are no pages ([frontend.md](frontend.md)), so the AI is the main channel. It cannot do the setup itself (a
passkey needs the person's device), so it hands over an approval link: a single-purpose page that adds the passkey
or shows the recovery codes once, then sends the person back to their assistant.

Do not nag beyond three emails. Do not block the site from working because security setup is missing.

## Build list

1. Recovery codes (stored as hashes, single use, regenerate invalidates the old set).
2. Read-only access after an emailed-code sign-in, until a second proof.
3. Setup prompt when a site goes live; approval links for a backup passkey and recovery codes; reminder emails.
4. `security_todo` in `describe`.
5. Expiring keys, and connecting an assistant with a limited role.
6. TOTP as an option.
