"""The reader standard as files a client in any language can test against.

`aisites/standard/` holds the JSON Schema of format 1, real answers from the example sites, and test vectors
for canonical JSON and signatures. Every site serves them, unchanged, at `<site>/standard/<path>`, and the
test suite checks every answer it sees against the schema.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .errors import not_found

ROOT = Path(__file__).parent / "standard"
SCHEMA = "format-1.schema.json"


@lru_cache(maxsize=None)
def files() -> tuple:
    """Every published file, as a path relative to the folder, in a stable order."""
    return tuple(sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.json")))


@lru_cache(maxsize=None)
def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def load(path: str) -> Any:
    """One published file. Only the listed files can be named, so no other path is ever read."""
    if path not in files():
        raise not_found(f"'{path}'", "GET /standard lists the published files.")
    return json.loads(_read(path))


def schema() -> dict:
    return load(SCHEMA)


@lru_cache(maxsize=None)
def validator(definition: str = "") -> Any:
    """A JSON Schema validator for the whole format, or for one of its $defs such as "answer".

    Needs the `jsonschema` package, which the site itself does not.
    """
    import jsonschema
    root = dict(schema())
    if definition:
        if definition not in root["$defs"]:
            raise KeyError(definition)
        root["$ref"] = f"#/$defs/{definition}"
    return jsonschema.Draft202012Validator(root)


def problems(document: Any, definition: str = "") -> list:
    """Where a document breaks the schema, as "<path>: <message>" lines; empty when it conforms."""
    return [f"{e.json_path}: {e.message}" for e in validator(definition).iter_errors(document)]


def index(base: str = "") -> dict:
    return {"schema": f"{base}/{SCHEMA}",
            "files": [f"{base}/{path}" for path in files()],
            "how": "The schema's $defs name each shape; an answer's `shape` says which applies. examples/ holds "
                   "real answers; vectors/ holds canonical JSON and signature test vectors."}


# ---------------------------------------------------------------- test vectors

def _keypair(seed: bytes) -> tuple:
    import base64

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from . import signing
    key = Ed25519PrivateKey.from_private_bytes(seed)
    return key, base64.b64encode(seed).decode(), signing.public_key(key)


def canonical_vectors() -> dict:
    """Inputs and their canonical form, the bytes every hash and signature in AI-sites is made over."""
    from . import canon
    cases = [
        ("keys are sorted", {"b": 1, "a": "x"}, True),
        ("nested, no spaces", {"z": [3, {"y": True, "x": None}], "a": {}}, True),
        ("non-ASCII stays as UTF-8", {"name": "Ana Ruiz", "city": "Málaga", "smile": "😀"}, True),
        ("escapes", {"s": "quote \" backslash \\ newline \n tab \t nul \u0000 del \u007f ls   end"}, True),
        ("integers", {"int": 42, "neg": -7, "zero": 0}, True),
        ("keys sort by code point, not UTF-16 unit", {"Ａ": 1, "😀": 2}, False),
        ("an integer beyond 2^53 is written exactly", {"big": 9007199254740993}, False),
        ("a float is written as Python writes it", {"one": 1.0, "tenth": 0.1, "small": 1e-07}, False),
    ]
    return {
        "about": "canonical(x) is UTF-8 JSON with object keys sorted by Unicode code point, no whitespace, "
                 "non-ASCII characters written as themselves, and only \", \\ and U+0000 to U+001F escaped "
                 "(\\b \\f \\n \\r \\t, else \\u00xx in lower case). Integers are written exactly. Floats are "
                 "written as Python's repr; avoid them in anything hashed or signed (use decimal strings). "
                 "same_as_rfc8785 says whether RFC 8785 (JCS) gives the same bytes. This file is written with \\u "
                 "escapes so that invisible characters show; `canonical`, once parsed, is the exact text whose "
                 "UTF-8 bytes are hashed and signed.",
        "vectors": [{"name": name, "input": value, "canonical": canon.canonical(value).decode("utf-8"),
                     "sha256": canon.sha256(canon.canonical(value)), "same_as_rfc8785": same}
                    for name, value, same in cases],
    }


def signing_vectors() -> dict:
    """Fixed keys, signed bodies of each kind AI-sites checks, and history commitments, for other languages."""
    from . import canon, signing
    site_key, site_private, site_public = _keypair(bytes(range(32)))
    contact_key, contact_private, contact_public = _keypair(bytes(range(32, 64)))
    head = {"seq": 12, "hash": "sha256:" + "ab" * 32, "time": "2026-11-16T18:00:00Z", "key": site_public}
    bodies = [
        ("history head (GET /history/head: checkpoint)", "site", site_key, head),
        ("aisites.contact_request", "contact", contact_key,
         {"type": "aisites.contact_request", "site": site_public, "public_key": contact_public,
          "name": "Ana Ruiz", "purpose": "Booking question", "time": "2026-11-16T10:00:00Z"}),
        ("aisites.permission", "contact", contact_key,
         {"type": "aisites.permission", "site": site_public, "contact": "ct_4e796c48104fa658",
          "expires": "2026-11-16T11:00:00Z", "nonce": "q8Jm2pVb7kXc4Ra9TzLw1n",
          "may": [{"target": "orders", "ops": ["list", "get"]}]}),
        ("aisites.new_key", "contact", contact_key,
         {"type": "aisites.new_key", "site": site_public, "contact": "ct_4e796c48104fa658",
          "public_key": contact_public, "email": "ana@example.org", "time": "2026-11-16T10:00:00Z"}),
    ]
    signed = [{"name": name, "signer": who, "body": body, "canonical": canon.canonical(body).decode("utf-8"),
               "signature": signing.sign(body, key), "valid": True} for name, who, key, body in bodies]
    signed.append({"name": "a changed body does not verify", "signer": "site", "body": {**head, "seq": 13},
                   "canonical": canon.canonical({**head, "seq": 13}).decode("utf-8"),
                   "signature": signed[0]["signature"], "valid": False})
    entry = {"seq": 2, "time": "2026-11-16T18:00:00Z", "op": "set", "path": "collections/products/BIKE-1",
             "commit": {"price": canon.commit("00112233445566778899aabbccddeeff", "price", "549.00")},
             "detail": {}, "prev": canon.GENESIS_PREV}
    return {
        "about": "Ed25519 (RFC 8032) over canonical(body); see canonical.json. Keys and signatures are base64 "
                 "(standard alphabet, padded) of the raw bytes. A private key here is its 32-byte seed. These "
                 "keys are public test values: never use them for anything else.",
        "keys": {"site": {"private": site_private, "public": site_public},
                 "contact": {"private": contact_private, "public": contact_public}},
        "signatures": signed,
        "commitments": [{"salt": "00112233445566778899aabbccddeeff", "field": "price", "value": "549.00",
                         "canonical": canon.canonical(["00112233445566778899aabbccddeeff", "price", "549.00"])
                         .decode("utf-8"),
                         "commitment": entry["commit"]["price"]}],
        "entries": [{"about": "hash = sha256 of canonical(the entry's seq, time, op, path, commit, detail, prev)",
                     "entry": entry, "hash": canon.entry_hash(entry)}],
    }


VECTORS = {"vectors/canonical.json": canonical_vectors, "vectors/signing.json": signing_vectors}
