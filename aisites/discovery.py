"""Finding a site from an ordinary address: a pointer file, a link in a web page, or a QR code.

A site describes itself at `<site>/.well-known/aisite.json`. On a shared host that is under `/s/<name>/`,
not at the root of the domain, and a school's ordinary website is not an AI-site at all. Two small
conventions bridge the gap, and a QR code is just the plain address:

- A **pointer document** at a domain's `/.well-known/aisite.json` names the site instead of being one:
  `{"shape": "pointer", "aisite": "https://host.example/s/lincoln/"}`, or `"sites": [{"name", "url"}]` for
  several. A host serves one at its root listing the sites under `/s/<name>/`.
- A **link** in a web page's head: `<link rel="aisite" href="https://host.example/s/lincoln/">`.

`find_site` is the reference reader of both, for any client to copy.
"""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any, Callable, Optional
from urllib.parse import urljoin, urlsplit

from .errors import SiteError

WELL_KNOWN = "/.well-known/aisite.json"
POINTER_PAGE = 100


def pointer(sites: list, base: str = "", cursor: Any = None, name: Optional[str] = None) -> dict:
    """A host's pointer document: the sites it serves, as `(name, title, url)`, a page at a time."""
    from .questions import FORMAT
    from .site import VERSION
    try:
        offset = max(0, int(cursor or 0))
    except (TypeError, ValueError):
        raise SiteError("bad_page", "cursor must be a whole number.")
    page = sites[offset:offset + POINTER_PAGE]
    out: dict = {"aisites": VERSION, "format": FORMAT, "shape": "pointer"}
    if name:
        out["name"] = name
    if len(sites) == 1:
        out["aisite"] = sites[0][2]
    out["sites"] = [{"site": site, "name": title or site, "url": url} for site, title, url in page]
    out["total"] = len(sites)
    out["how"] = ("This address is not a site itself. Each url is one; its first response is at "
                  "<url>.well-known/aisite.json.")
    if offset + POINTER_PAGE < len(sites):
        out["next"] = f"{base}{WELL_KNOWN}?cursor={offset + POINTER_PAGE}"
    return out


def is_manifest(doc: Any) -> bool:
    return isinstance(doc, dict) and isinstance(doc.get("format"), int) and isinstance(doc.get("ask"), list)


def is_pointer(doc: Any) -> bool:
    return isinstance(doc, dict) and not is_manifest(doc) and (
        isinstance(doc.get("aisite"), str) or isinstance(doc.get("sites"), list))


class _LinkFinder(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.href: Optional[str] = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag != "link" or self.href is not None:
            return
        found = dict(attrs)
        if "aisite" in (found.get("rel") or "").lower().split() and found.get("href"):
            self.href = found["href"]


def link_in(html: str) -> Optional[str]:
    """The href of the first `<link rel="aisite">` in a page, or None."""
    finder = _LinkFinder()
    try:
        finder.feed(html)
    except Exception:  # a page that is not HTML has no link; parsing is best effort
        return None
    return finder.href


def _manifest_url(url: str) -> str:
    url = url.split("#")[0]
    return url if url.split("?")[0].endswith(WELL_KNOWN) else url.split("?")[0].rstrip("/") + WELL_KNOWN


def _base_of(manifest_url: str) -> str:
    return manifest_url[:-len(WELL_KNOWN)] + "/"


def find_site(url: str, fetch: Callable[[str], tuple]) -> dict:
    """Where an address leads: `{"site": <site address>, "manifest": {...}}`, or `{"choose": [sites]}`.

    `fetch(url)` returns `(status, content_type, text)`. The steps, in order:
      1. `<url>/.well-known/aisite.json`: a first response is the site; a pointer is followed once.
      2. The same at the root of the domain, when the address had a path.
      3. The page at the address itself: a `<link rel="aisite" href>` in it is followed once.
    A pointer or link may lead to another domain; show the person where it leads before adding it.
    """
    import json

    def get_json(address: str) -> Any:
        status, kind, text = fetch(address)
        if status != 200 or "json" not in (kind or ""):
            return None
        try:
            return json.loads(text)
        except ValueError:
            return None

    def at(address: str, follow: bool) -> Optional[dict]:
        where = _manifest_url(address)
        doc = get_json(where)
        if is_manifest(doc):
            return {"site": _base_of(where), "manifest": doc}
        if follow and is_pointer(doc):
            if isinstance(doc.get("aisite"), str):
                return at(urljoin(where, doc["aisite"]), False)
            sites = [s for s in doc["sites"] if isinstance(s, dict) and isinstance(s.get("url"), str)]
            if len(sites) == 1:
                return at(urljoin(where, sites[0]["url"]), False)
            if sites:
                return {"choose": [{**s, "url": urljoin(where, s["url"])} for s in sites]}
        return None

    found = at(url, True)
    parts = urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if found is None and parts.path.strip("/"):
        found = at(root, True)
    if found is None:
        status, kind, text = fetch(url)
        if status == 200 and "html" in (kind or ""):
            href = link_in(text)
            if href:
                found = at(urljoin(url, href), True)
    if found is None:
        raise SiteError("not_an_aisite", "No AI-site was found at that address.",
                        "Ask the site for its AI-site address, or look for a QR code.", status=404)
    return found
