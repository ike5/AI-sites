"""An owner asks their AI how the site is doing; a host's console and analytics page read the same counts."""

import base64
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from aisites import ops
from aisites.api import create_app
from aisites.host import Host
from aisites.mail import MemoryMailer
from aisites.platform import Platform
from examples import hotdog_cart
from tests.test_platform import register
from tests.util import auth, mcp_call, mcp_tools


@pytest.fixture
def cart(tmp_path, clock):
    site, key = hotdog_cart.build(tmp_path / "cart", clock)
    return site, key, TestClient(create_app(site))


def test_owner_asks_how_the_site_is_doing(cart, clock):
    site, key, http = cart
    # Yesterday: two visits.
    clock.advance(days=-1)
    http.get("/")
    http.get("/ask/business", params={"q": "hot dog"})
    clock.advance(days=1)
    # Today: a busier day, and the owner's own checks, which are not counted.
    phone = {"user-agent": "phone assistant"}
    http.get("/", headers=phone)
    http.get("/ask/business", params={"q": "hot dog", "near": "32.531,-117.044", "within": "1km"}, headers=phone)
    http.get("/ask/business", params={"q": "tacos"})
    http.get("/ask/notices")
    http.get("/find", params={"q": "Burritos "})
    http.get("/collections/places")
    http.post("/admin/describe", headers=auth(key))
    http.get("/ask/business", params={"q": "owner checking"}, headers=auth(key))

    is_error, seen = mcp_call(site, "analytics", {"days": 1})
    assert not is_error
    assert seen["requests"] == 6 and seen["requests_before"] == 2 and seen["change"] == "+200%"
    assert seen["by_door"] == {"ask": 3, "start": 1, "find": 1, "read": 1}
    assert seen["visitors_per_day"] == 2, "two different callers today"
    assert seen["top_questions"][0] == {"id": "business", "count": 2}
    assert {s["words"] for s in seen["top_searches"]} == {"hot dog", "tacos", "burritos"}
    assert {s["words"] for s in seen["searches_without_results"]} == {"tacos", "burritos"}, \
        "what people wanted and did not find"
    assert seen["near_searches"] == 1 and seen["bytes_out"] > 0 and seen["storage_bytes"] > 0
    assert "by_day" not in seen, "kept short for an assistant unless asked"

    week = ops.run(site, ops.LOCAL, "analytics", {"days": 7, "by_day": True})
    assert week["by_day"][-1]["day"] == week["to"] and week["by_day"][0]["day"] == week["from"]
    assert len(week["by_day"]) == 7 and week["by_day"][0]["requests"] == {}
    assert sum(sum(d["requests"].values()) for d in week["by_day"]) == 8

    # Where someone searched from is never kept, only that they did.
    stored = json.dumps([dict(r) for r in site.store.q("SELECT * FROM traffic_asked")])
    assert "32.531" not in stored and "117.044" not in stored
    assert ops.run(site, ops.LOCAL, "analytics", {})["days"] == 30
    with pytest.raises(Exception) as bad:
        ops.run(site, ops.LOCAL, "analytics", {"days": 400})
    assert bad.value.code == "invalid"


def test_callers_cannot_be_followed_across_days_and_old_detail_is_dropped(cart, clock):
    site, _, http = cart
    http.get("/ask/business", params={"q": "hot dog"})
    clock.advance(days=1)
    http.get("/ask/business", params={"q": "hot dog"})
    ops.run(site, ops.LOCAL, "analytics", {})
    hashes = site.store.q("SELECT day, h FROM traffic_visitors ORDER BY day")
    assert len(hashes) == 2 and hashes[0]["h"] != hashes[1]["h"], "the same caller, unlinkable between days"
    clock.advance(days=95)
    http.get("/")
    ops.run(site, ops.LOCAL, "analytics", {})
    assert site.store.one("SELECT COUNT(*) AS n FROM traffic_asked")["n"] == 0
    assert site.store.one("SELECT COUNT(*) AS n FROM traffic_visitors")["n"] == 1
    assert site.store.one("SELECT COUNT(*) AS n FROM traffic")["n"] == 3, "plain counts are kept longer"


def test_counts_are_written_when_the_site_closes(tmp_path, clock):
    from aisites import Site
    site, _ = hotdog_cart.build(tmp_path / "cart", clock)
    TestClient(create_app(site)).get("/")
    site.close()
    again = Site(tmp_path / "cart", clock)
    assert again.store.one("SELECT SUM(requests) AS n FROM traffic")["n"] == 1


# ---------------------------------------------------------------- on a host

SECRET, TOKEN = "dashboard-test-secret", "operator-test-token"


@pytest.fixture
def host(tmp_path, clock, monkeypatch):
    monkeypatch.setenv("AISITES_DASHBOARD_SECRET", SECRET)
    monkeypatch.setenv("AISITES_OPERATOR_TOKEN", TOKEN)
    mailer = MemoryMailer()
    folder = tmp_path / "sites"
    Platform.init(folder, clock, name="Test Host", public_url="https://host.example",
                  dashboard_url="https://dash.example/").close()
    h = Host(folder, clock, mailer)
    http = TestClient(h, base_url="https://host.example")
    key = register(http, mailer)
    made = http.post("/sites", headers=auth(key), json={"name": "carrito", "template": "shop"}).json()
    return h, http, made


def unpack(url):
    token = url.split("token=")[1]
    body, mac = (base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)) for p in token.split("."))
    return json.loads(body), hmac.compare_digest(mac, hmac.new(SECRET.encode(), body, hashlib.sha256).digest())


def test_owner_ai_hands_the_person_a_sign_in_link(host, clock):
    h, http, made = host
    site = h.app_for("carrito").state.site
    assert "dashboard_link" in {t.name for t in mcp_tools(site)}
    r = http.post("/s/carrito/admin/dashboard_link", headers=auth(made["owner_key"]))
    assert r.status_code == 200, r.text
    link = r.json()
    assert link["url"].startswith("https://dash.example/signin?token=") and "5 minutes" in link["tell_the_person"]
    payload, genuine = unpack(link["url"])
    assert genuine and payload["site"] == "carrito" and payload["account"] == h.platform.account_of_site("carrito")
    assert payload["exp"] == int(clock().timestamp()) + 300 and len(payload["nonce"]) > 16
    assert unpack(http.post("/s/carrito/admin/dashboard_link", headers=auth(made["owner_key"])).json()["url"])[0][
        "nonce"] != payload["nonce"]
    assert http.post("/s/carrito/admin/dashboard_link").status_code in (401, 403), "the owner's only"


def test_no_dashboard_link_where_the_host_has_no_analytics_page(cart):
    site, _, _ = cart
    assert "dashboard_link" not in {t.name for t in mcp_tools(site)}
    is_error, listed = mcp_call(site, "other", {})
    assert "dashboard_link" not in {o["name"] for o in listed["operations"]}
    is_error, refused = mcp_call(site, "dashboard_link", {})
    assert is_error and refused["error"]["code"] == "not_available" and "analytics" in refused["error"]["hint"]


def test_operator_api_feeds_a_console_and_analytics_page(host, monkeypatch):
    h, http, made = host
    http.get("/s/carrito/")
    http.get("/s/carrito/ask/products", params={"q": "nothing like this"})
    op = auth(TOKEN)
    assert http.get("/operator/sites").status_code == 401
    assert http.get("/operator/sites", headers=auth("wrong")).status_code == 401

    sites = http.get("/operator/sites", headers=op).json()["sites"]
    assert [s["name"] for s in sites] == ["carrito"] and sites[0]["account"] and sites[0]["storage_bytes"] > 0
    account = sites[0]["account"]
    assert [s["name"] for s in http.get(f"/operator/accounts/{account}/sites", headers=op).json()["sites"]] == ["carrito"]

    today = h.app_for("carrito").state.site.now_z()[:10]
    usage = http.get("/operator/usage", params={"since": today, "until": today}, headers=op).json()
    assert usage["days"][0]["site"] == "carrito" and usage["days"][0]["requests"] == {"start": 1, "ask": 1}
    assert http.get("/operator/usage", params={"since": "x", "until": today}, headers=op).status_code == 400

    page = http.get("/operator/sites/carrito/analytics", params={"days": 14}, headers=op).json()
    assert page["site"] == "carrito" and len(page["by_day"]) == 14
    assert page["searches_without_results"] == [{"words": "nothing like this", "count": 1}]
    assert http.get("/operator/sites/nope/analytics", headers=op).status_code == 404

    assert http.post("/operator/sites/carrito/suspend", headers=op).json()["suspended"] is True
    assert http.get("/s/carrito/").status_code == 403
    http.post("/operator/sites/carrito/unsuspend", headers=op)
    assert http.get("/s/carrito/").status_code == 200

    monkeypatch.delenv("AISITES_OPERATOR_TOKEN")
    assert http.get("/operator/sites", headers=op).status_code == 404, "off unless a token is set"
