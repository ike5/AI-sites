"""Record real answers from the example sites, for `aisites/standard/examples/format-1/`, and write the
canonical JSON and signature test vectors in `aisites/standard/vectors/`.

    python tools/standard_examples.py            # rewrite the examples and the vectors
    python tools/standard_examples.py --check    # fail if any recorded answer no longer matches the schema

The school, pharmacy, restaurant and game catalogue examples are built in a temporary folder with a fixed
clock and served at https://site.example (one site) and https://host.example (a host of three). Each answer
is stored exactly as served. `index.json` lists each request, its status and the answer's shape. Keys and
tags differ from one run to the next, because every new site gets a new signing key.
"""

import json
import pathlib
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from aisites import conformance  # noqa: E402
from aisites.api import create_app  # noqa: E402
from aisites.host import Host  # noqa: E402
from aisites.platform import Platform  # noqa: E402
from examples import game_catalogue, pharmacy, restaurant, school  # noqa: E402

OUT = conformance.ROOT / "examples" / "format-1"
SITE, HOST = "https://site.example", "https://host.example"


def clock():
    return datetime(2026, 11, 16, 18, 0, tzinfo=timezone.utc)   # a Monday: 10:00 in Portland, 19:00 in Madrid


def school_with_more(directory):
    """The school example, plus the notices, an invite-only list and a calendar that the shapes need."""
    site, key = school.build(directory, clock)
    site["notices"].add(id="concert", title="Winter concert",
                        text="The **winter concert** is on [Friday](https://example.org/concert). Doors 18:00.")
    site["notices"].add(id="lunch", title="Lunch menu change", text="Pizza moves to Thursday.",
                        valid_until="2026-11-28T00:00:00")
    site.define("events", kind="Event", description="School calendar.")
    site["events"].add(id="assembly", title="Morning assembly", start="2026-11-18T08:15:00",
                       end="2026-11-18T08:45:00", where="Hall")
    site.define("attendance", access="invite", fields=["name", "note:text"])
    return site, key


def record():
    tmp = pathlib.Path(tempfile.mkdtemp())
    schoolsite = school_with_more(tmp / "school")[0]
    sites = {"school": schoolsite, "pharmacy": pharmacy.build(tmp / "pharmacy", clock)[0],
             "restaurant": restaurant.build(tmp / "restaurant", clock)[0],
             "games": game_catalogue.build(tmp / "games", clock)[0]}
    plan = [
        ("manifest", "school", "/.well-known/aisite.json"),
        ("hours.today", "school", "/ask/hours"),
        ("hours.closure", "school", "/ask/hours?date=2026-11-19&links=0"),
        ("items.notices", "school", "/ask/notices?links=0"),
        ("items.events", "school", "/ask/events?links=0"),
        ("items.tables", "restaurant", "/ask/tables?start.lt=2026-11-17&links=0"),
        ("items.tables.links", "restaurant", "/ask/tables?start.lt=2026-11-16T19:00"),
        ("items.stock", "pharmacy", "/ask/stock?q=ibuprofen&links=0"),
        ("table.stock", "pharmacy", "/ask/stock?q=ibuprofen&format=table&links=0"),
        ("record.page", "school", "/ask/pages?links=0"),
        ("record.place", "pharmacy", "/ask/places?key=norte&links=0"),
        ("options.products", "pharmacy", "/ask/products?links=0"),
        ("options.stock.links", "pharmacy", "/ask/stock"),
        ("options.tree", "games", "/ask/genres?links=0"),
        ("tree.node", "games", "/ask/genres?node=action&links=0"),
        ("answers", "school", "/ask/hours,notices?date=tomorrow&links=0"),
        ("answers.error", "school", "/ask/hours,nope?links=0"),
        ("error.not_found", "school", "/ask/nope"),
        ("error.needs_key", "school", "/ask/attendance"),
        ("error.bad_date", "school", "/ask/hours?date=someday"),
    ]
    clients = {name: TestClient(create_app(site), base_url=SITE) for name, site in sites.items()}
    index = []

    def keep(name, http, path):
        r = http.get(path)
        body = r.json()
        (OUT / f"{name}.json").write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        index.append({"name": name, "request": "GET " + path, "status": r.status_code,
                      "shape": body.get("shape"), "body": f"{name}.json"})
        return body

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for name, site, path in plan:
        keep(name, clients[site], path)
    tag = clients["school"].get("/ask/notices?links=0").json()["tag"]
    keep("unchanged", clients["school"], f"/ask/notices?links=0&unless={tag}")
    both = clients["school"].get("/ask/hours,notices?date=tomorrow&links=0").json()["tag"]
    keep("answers.unchanged", clients["school"], f"/ask/hours,notices?date=tomorrow&links=0&unless={both}")

    # A host of three sites: its pointer, and one question put to all of them.
    for site in sites.values():
        site.close()
    folder = tmp / "host"
    Platform.init(folder, clock, name="Example Host", public_url=HOST).close()
    for name, module in (("pharmacy", pharmacy), ("school", school), ("games", game_catalogue)):
        module.build(folder / name, clock)[0].close()
    host = TestClient(Host(folder, clock), base_url=HOST)
    keep("pointer.host", host, "/.well-known/aisite.json")
    keep("sites", host, "/ask/Offer?q=ibuprofen&links=0")
    keep("options.sites", host, "/ask/Offer?links=0")
    (OUT / "index.json").write_text(json.dumps({
        "recorded_from": "AI-sites examples (school with notices, events and an invite-only list; pharmacy; "
                         "restaurant; game catalogue) at a fixed clock, 2026-11-16T18:00:00Z, by "
                         "tools/standard_examples.py",
        "entries": index}, indent=1) + "\n", encoding="utf-8")
    return index


def check() -> int:
    import jsonschema
    validator = jsonschema.Draft202012Validator(conformance.schema())
    bad = 0
    for path in sorted(OUT.glob("*.json")):
        if path.name == "index.json":
            continue
        for error in validator.iter_errors(json.loads(path.read_text(encoding="utf-8"))):
            bad += 1
            print(f"{path.name}: {error.json_path}: {error.message}")
    return 1 if bad else 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    for entry in record():
        print(f"{entry['status']} {entry['shape'] or '-':10} {entry['request']}")
    for path, make in conformance.VECTORS.items():
        (conformance.ROOT / path).parent.mkdir(parents=True, exist_ok=True)
        # Written with \u escapes so that invisible characters show; parsed, each string is exact.
        (conformance.ROOT / path).write_text(json.dumps(make(), indent=1) + "\n", encoding="utf-8")
        print("wrote", path)
