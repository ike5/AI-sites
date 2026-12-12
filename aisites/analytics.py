"""What visitors' assistants did with a site, counted per day, for its owner.

Every request to a site is counted by the door it came through, with the bytes it carried. Questions
asked, words searched for and searches that found nothing are counted too, because they say what people
wanted. The owner's own calls are not counted.

What is kept, and for how long:
- Counts per day and door: 400 days.
- How many different callers came each day. A caller is an address and user agent, hashed with a key
  that changes every day and is then forgotten, so callers cannot be followed from one day to the next.
  Assistants often share addresses, so this is an estimate. The hashes are kept 90 days.
- Questions, search words and searches without results, as counts: 90 days. Search words are cut to
  60 characters. Where a distance search was made from is never kept, only that one was made.

Counts are held in memory and written about every 10 seconds, so a restart can lose that much.
"""

from __future__ import annotations

import contextvars
import hashlib
import re
import secrets
import threading
import time
import unicodedata
from datetime import date, timedelta
from typing import Any, Optional

import anyio

FLUSH_SECONDS = 10
KEEP_DAYS = 400
KEEP_DETAIL_DAYS = 90
MAX_DAYS = 90
TOP = 10
WORDS_MAX = 60

DOORS = ("start", "ask", "read", "find", "mcp", "actions", "crawl", "admin", "other")
_PREFIXES = (
    ("/ask", "ask"), ("/collections", "read"), ("/map", "read"), ("/trees", "read"), ("/hours", "read"),
    ("/changes", "read"), ("/history", "read"), ("/find", "find"), ("/mcp", "mcp"), ("/actions", "actions"),
    ("/forms", "actions"), ("/bookable", "actions"), ("/identity", "actions"), ("/admin", "admin"),
    ("/sitemap", "crawl"), ("/robots.txt", "crawl"), ("/feed", "crawl"), ("/crawl", "crawl"),
    ("/llms.txt", "start"), ("/.well-known", "start"), ("/openapi.json", "start"),
)

# The notes of the request being served: what was asked and searched. Set by the counter around each
# request, so a question asked from inside the site (the owner's `ask` operation) is not counted.
_NOTES: contextvars.ContextVar = contextvars.ContextVar("aisites_notes", default=None)


def door_of(path: str) -> str:
    if path in ("", "/"):
        return "start"
    for prefix, door in _PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return door
    return "other"


def words(q: Any) -> str:
    text = unicodedata.normalize("NFKC", str(q)).casefold()
    return re.sub(r"\s+", " ", text).strip()[:WORDS_MAX]


def note_question(qid: str, args: dict, total: Optional[int]) -> None:
    """Called by a question as it answers. Does nothing outside a counted request."""
    notes = _NOTES.get()
    if notes is None:
        return
    notes.append(("question", str(qid)[:60]))
    if args.get("q"):
        said = words(args["q"])
        if said:
            notes.append(("search", said))
            if total == 0:
                notes.append(("unanswered", said))
    if args.get("near"):
        notes.append(("near", ""))


def note_search(q: Any, total: int) -> None:
    notes = _NOTES.get()
    if notes is None or not q:
        return
    said = words(q)
    if said:
        notes.append(("search", said))
        if total == 0:
            notes.append(("unanswered", said))


class Tally:
    """Counts for one site, held in memory and written to its database every few seconds."""

    def __init__(self, site: Any):
        self.site = site
        self.lock = threading.Lock()
        self.traffic: dict = {}    # (day, door) -> [requests, bytes_out, bytes_in]
        self.visitors: set = set()  # (day, hash)
        self.asked: dict = {}      # (day, kind, what) -> count
        self.flushed = time.monotonic()
        self._salt: Optional[tuple] = None

    def day(self) -> str:
        return self.site.now().astimezone(self.site.tz).date().isoformat()

    def _visitor(self, day: str, who: str) -> str:
        if self._salt is None or self._salt[0] != day:
            stored = (self.site.store.meta("traffic_salt", "") or "").split(" ")
            if len(stored) == 2 and stored[0] == day:
                self._salt = (day, stored[1])
            else:
                self._salt = (day, secrets.token_hex(16))
                self.site.store.set_meta("traffic_salt", f"{day} {self._salt[1]}")
        return hashlib.sha256(f"{self._salt[1]}\n{who}".encode()).hexdigest()[:16]

    def add(self, door: str, bytes_out: int, bytes_in: int, who: str, notes: list) -> None:
        day = self.day()
        with self.lock:
            row = self.traffic.setdefault((day, door), [0, 0, 0])
            row[0] += 1
            row[1] += bytes_out
            row[2] += bytes_in
            self.visitors.add((day, self._visitor(day, who)))
            for kind, what in notes:
                self.asked[(day, kind, what)] = self.asked.get((day, kind, what), 0) + 1

    def due(self) -> bool:
        return time.monotonic() - self.flushed >= FLUSH_SECONDS

    def flush(self) -> None:
        with self.lock:
            traffic, visitors, asked = self.traffic, self.visitors, self.asked
            self.traffic, self.visitors, self.asked = {}, set(), {}
            self.flushed = time.monotonic()
        if not (traffic or visitors or asked):
            return
        store = self.site.store
        with store.tx():
            for (day, door), (n, out, inn) in traffic.items():
                store.x("INSERT INTO traffic (day, door, requests, bytes_out, bytes_in) VALUES (?,?,?,?,?) "
                        "ON CONFLICT(day, door) DO UPDATE SET requests=requests+excluded.requests, "
                        "bytes_out=bytes_out+excluded.bytes_out, bytes_in=bytes_in+excluded.bytes_in",
                        (day, door, n, out, inn))
            for day, h in visitors:
                store.x("INSERT OR IGNORE INTO traffic_visitors (day, h) VALUES (?,?)", (day, h))
            for (day, kind, what), n in asked.items():
                store.x("INSERT INTO traffic_asked (day, kind, what, count) VALUES (?,?,?,?) "
                        "ON CONFLICT(day, kind, what) DO UPDATE SET count=count+excluded.count",
                        (day, kind, what, n))
            today = date.fromisoformat(self.day())
            store.x("DELETE FROM traffic WHERE day < ?", ((today - timedelta(days=KEEP_DAYS)).isoformat(),))
            old = (today - timedelta(days=KEEP_DETAIL_DAYS)).isoformat()
            store.x("DELETE FROM traffic_visitors WHERE day < ?", (old,))
            store.x("DELETE FROM traffic_asked WHERE day < ?", (old,))


def tally_of(site: Any) -> Tally:
    tally = getattr(site, "_tally", None)
    if tally is None:
        tally = site._tally = Tally(site)
    return tally


class Counter:
    """ASGI middleware around one site's app: counts each request once its response is sent."""

    def __init__(self, app: Any, site: Any):
        self.app, self.site = app, site

    def _owner(self, headers: dict) -> bool:
        auth = headers.get(b"authorization", b"").decode("latin-1")
        if auth[:7].lower() != "bearer ":
            return False
        try:
            found = self.site.resolve(auth[7:].strip())
        except Exception:
            return False
        return found is not None and found.kind == "owner"

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # Read now: the router rewrites the scope's path and root_path in place for mounted apps.
        path = scope["path"][len(scope.get("root_path", "")):] or "/"
        headers = dict(scope.get("headers") or [])
        owner = self._owner(headers)
        sizes = {"in": 0, "out": 0}
        notes: list = []
        token = _NOTES.set(notes)

        async def counting_receive() -> Any:
            message = await receive()
            if message.get("type") == "http.request":
                sizes["in"] += len(message.get("body") or b"")
            return message

        async def counting_send(message: dict) -> None:
            if message.get("type") == "http.response.body":
                sizes["out"] += len(message.get("body") or b"")
            await send(message)

        try:
            await self.app(scope, counting_receive, counting_send)
        finally:
            _NOTES.reset(token)
            if not owner:
                who = (scope.get("client") or ("", 0))[0] + "\n" + headers.get(b"user-agent", b"").decode("latin-1")
                tally = tally_of(self.site)
                tally.add(door_of(path), sizes["out"], sizes["in"], who, notes)
                if tally.due():
                    await anyio.to_thread.run_sync(tally.flush)


# ---------------------------------------------------------------- reading the counts

def _days(site: Any, days: Any) -> int:
    from .errors import SiteError
    try:
        n = int(days)
    except (TypeError, ValueError):
        raise SiteError("invalid", "`days` must be a whole number.", f"From 1 to {MAX_DAYS}.")
    if not 1 <= n <= MAX_DAYS:
        raise SiteError("invalid", f"`days` must be from 1 to {MAX_DAYS}.")
    return n


def storage_bytes(site: Any) -> int:
    return sum(p.stat().st_size for p in site.dir.glob("site.db*") if p.is_file())


def daily(site: Any, since: str, until: str) -> list:
    """One row per day that had traffic, from since to until inclusive."""
    tally_of(site).flush()
    rows: dict = {}
    for r in site.store.q("SELECT * FROM traffic WHERE day >= ? AND day <= ? ORDER BY day", (since, until)):
        d = rows.setdefault(r["day"], {"day": r["day"], "requests": {}, "bytes_out": 0, "bytes_in": 0,
                                       "visitors": 0})
        d["requests"][r["door"]] = r["requests"]
        d["bytes_out"] += r["bytes_out"]
        d["bytes_in"] += r["bytes_in"]
    for r in site.store.q("SELECT day, COUNT(*) AS n FROM traffic_visitors WHERE day >= ? AND day <= ? "
                          "GROUP BY day", (since, until)):
        if r["day"] in rows:
            rows[r["day"]]["visitors"] = r["n"]
    return [rows[d] for d in sorted(rows)]


def _top(site: Any, kind: str, since: str, until: str, key: str) -> list:
    return [{key: r["what"], "count": r["n"]} for r in site.store.q(
        "SELECT what, SUM(count) AS n FROM traffic_asked WHERE kind=? AND day >= ? AND day <= ? "
        "GROUP BY what ORDER BY n DESC, what LIMIT ?", (kind, since, until, TOP))]


def report(site: Any, days: Any = 30, by_day: bool = False) -> dict:
    """The owner's view of the last `days` days, today included, against the days before them."""
    n = _days(site, days)
    tally = tally_of(site)
    tally.flush()
    today = date.fromisoformat(tally.day())
    since, until = (today - timedelta(days=n - 1)).isoformat(), today.isoformat()
    rows = daily(site, since, until)
    before = daily(site, (today - timedelta(days=2 * n - 1)).isoformat(), (today - timedelta(days=n)).isoformat())
    requests = sum(sum(r["requests"].values()) for r in rows)
    earlier = sum(sum(r["requests"].values()) for r in before)
    doors: dict = {}
    for r in rows:
        for door, count in r["requests"].items():
            doors[door] = doors.get(door, 0) + count
    near = site.store.one("SELECT SUM(count) AS n FROM traffic_asked WHERE kind='near' AND day >= ? AND day <= ?",
                          (since, until))["n"] or 0
    out = {
        "from": since, "to": until, "days": n,
        "requests": requests,
        "requests_before": earlier,
        "change": None if not earlier else f"{(requests - earlier) * 100 / earlier:+.0f}%",
        "visitors_per_day": round(sum(r["visitors"] for r in rows) / n, 1),
        "busiest_day": max(rows, key=lambda r: sum(r["requests"].values()))["day"] if rows else None,
        "by_door": dict(sorted(doors.items(), key=lambda kv: -kv[1])),
        "bytes_out": sum(r["bytes_out"] for r in rows),
        "bytes_in": sum(r["bytes_in"] for r in rows),
        "top_questions": [{"id": t["id"], "count": t["count"]} for t in _top(site, "question", since, until, "id")],
        "top_searches": _top(site, "search", since, until, "words"),
        "searches_without_results": _top(site, "unanswered", since, until, "words"),
        "near_searches": near,
        "storage_bytes": storage_bytes(site),
        "counted": "Visitors' calls only; your own are left out. Visitors are distinct callers per day, an "
                   "estimate. Words and questions are kept 90 days.",
    }
    if by_day:
        filled = {r["day"]: r for r in rows}
        out["by_day"] = [filled.get(d, {"day": d, "requests": {}, "bytes_out": 0, "bytes_in": 0, "visitors": 0})
                         for d in ((today - timedelta(days=i)).isoformat() for i in range(n - 1, -1, -1))]
    return out


def _dashboard_link(site: Any) -> dict:
    from .errors import SiteError
    make = getattr(site, "dashboard_link", None)
    if make is None:
        raise SiteError("not_available", "This site has no analytics page to sign in to.",
                        "Use `analytics` to read the same figures here.")
    return make()


def _register() -> None:
    from . import ops
    ops.register(
        ops.Op("analytics", "Visitors' use of the site: requests by door, visitors, top questions and searches, "
                            "searches that found nothing, against the days before.",
               lambda site, days=30, by_day=False: report(site, days, by_day),
               {"days": {"type": "integer", "description": f"Days back, today included: 1-{MAX_DAYS}, default 30."},
                "by_day": {"type": "boolean"}},
               positional=("days?",), mutates=False),
        ops.Op("dashboard_link", "A one-time link that signs the owner in to their analytics page on the host. "
                                 "Valid for 5 minutes.",
               lambda site: _dashboard_link(site), {}, mutates=False),
    )


_register()
