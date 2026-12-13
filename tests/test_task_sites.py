"""Task sites: the Task and Status kinds, and the todo, kanban and projects templates used the way a person's AI
and their teammates' AIs would use them."""

import pytest

from aisites import SiteError, ops
from aisites.identity_client import Contact, new_key
from aisites.templates import apply
from tests.test_identity import sender
from tests.util import auth, client


def run(site, op, **args):
    return ops.run(site, ops.LOCAL, op, args)


def keys(result):
    return [i["key"] for i in result["items"]]


def code(fn, *args, **kw):
    with pytest.raises(SiteError) as e:
        fn(*args, **kw)
    return e.value.code


# ---------------------------------------------------------------- the kinds

def test_task_and_status_kinds_check_their_values(made):
    site, _ = made
    run(site, "define", target="statuses", kind="Status")
    run(site, "define", target="tasks", kind="Task", refs={"status": "statuses", "parent": "tasks"})
    assert run(site, "add", target="statuses", data={"id": "todo", "name": "To do"})["data"]["category"] == "open"
    assert code(run, site, "add", target="statuses", data={"id": "x", "name": "X", "category": "finished"}) == "invalid"

    run(site, "add", target="tasks", data={"id": "a", "title": "A", "status": "todo", "priority": "high"})
    assert code(run, site, "add", target="tasks", data={"id": "b", "title": "B", "priority": "P1"}) == "invalid"
    assert code(run, site, "add", target="tasks", data={"id": "b", "title": "B", "start": "2026-11-20",
                                                        "due": "2026-11-19"}) == "invalid"
    assert code(run, site, "change", target="tasks", key="a", set={"parent": "a"}) == "invalid"
    assert code(run, site, "change", target="tasks", key="a", set={"blocked_by": ["a"]}) == "invalid"
    assert code(run, site, "change", target="tasks", key="a", set={"status": "nowhere"}) == "bad_choice"


# ---------------------------------------------------------------- one person

def test_todo_answers_what_is_open_and_what_is_late(made, clock):
    site, _ = made
    apply(site, "todo")
    open_now = run(site, "list", target="tasks", where={"status.category.ne": "done"}, sort="due")
    assert keys(open_now) == ["try-asking", "book-table", "weekend"], "soonest due first, done left out"
    assert run(site, "list", target="tasks", where={"status.category.ne": "done", "due.lt": "today"})["total"] == 0

    clock.advance(days=4)
    late = run(site, "list", target="tasks", where={"status.category.ne": "done", "due.lt": "today"}, sort="id")
    assert keys(late) == ["book-table", "try-asking"]
    run(site, "change", target="tasks", key="try-asking", set={"status": "done"})
    assert keys(run(site, "list", target="tasks", where={"status.category.ne": "done", "due.lt": "today"})) == \
        ["book-table"]
    assert keys(run(site, "list", target="tasks", where={"parent": "weekend"})) == ["book-table"], "subtasks"


@pytest.mark.parametrize("name", ["todo", "kanban", "projects"])
def test_nothing_is_public(made, name):
    site, _ = made
    apply(site, name)
    http = client(site)
    assert http.get("/map").json()["structures"] == []
    assert http.get("/tasks").status_code == 404
    assert all(q["id"] not in site._defs() for q in http.get("/").json().get("ask", []))


def test_kanban_reads_as_a_board(made):
    site, _ = made
    apply(site, "kanban")
    columns = run(site, "list", target="statuses", sort="order")
    assert keys(columns) == ["backlog", "todo", "doing", "review", "done"]
    assert columns["items"][2]["data"]["wip_limit"] == 3
    cards = run(site, "list", target="tasks", sort="rank", **{"with": ["status"]})
    assert {i["key"]: i["with"]["status"]["data"]["category"] for i in cards["items"]} == {
        "card-1": "done", "card-2": "active", "card-3": "open", "card-4": "open"}
    run(site, "change", target="tasks", key="card-3", set={"status": "doing"})   # moving a card
    assert keys(run(site, "list", target="tasks", where={"status": "doing"}, sort="id")) == ["card-2", "card-3"]
    assert keys(run(site, "list", target="tasks", where={"assignees": "you"}, sort="id")) == ["card-1", "card-2"]


# ---------------------------------------------------------------- a team

@pytest.fixture
def team(made, clock):
    """A projects site with one teammate who joined by invitation. Returns (site, owner key, http, call)."""
    site, owner = made
    apply(site, "projects")
    http = client(site)
    ana = Contact("http://testserver", new_key(), sender(http), clock)
    joined = ana.ask("Ana", invitation=run(site, "invite", role="member", label="Ana")["invitation"])
    assert joined["status"] == "approved"
    run(site, "add", target="members", data={"id": joined["contact"], "name": "Ana"})
    token = auth(ana.token(joined["contact"])["token"])
    call = lambda op, target, body, head=token: http.post(f"/admin/{target}/{op}", json=body, headers=head)  # noqa: E731
    return site, owner, http, call, joined["contact"]


def test_a_teammate_finds_and_moves_their_own_work(team):
    site, _, http, call, me = team
    run(site, "change", target="tasks", key="PRJ-3", set={"assignees": [me]})
    # A role's read does not follow references into other private structures, so a teammate's AI reads the
    # columns first and filters by their keys.
    assert call("list", "tasks", {"where": {"status.category.ne": "done"}}).status_code == 400
    columns = call("list", "statuses", {"sort": "order"}).json()["items"]
    finished = {c["key"] for c in columns if c["data"]["category"] == "done"}
    mine = call("list", "tasks", {"where": {"assignees": me}}).json()
    assert [i["key"] for i in mine["items"] if i["data"]["status"] not in finished] == ["PRJ-3"]
    assert call("change", "tasks", {"key": "PRJ-3", "set": {"status": "in_progress"}}).status_code == 200
    added = call("add", "tasks", {"data": {"id": "PRJ-5", "title": "Fix the typo", "status": "todo",
                                           "assignees": [me], "space": "launch"}})
    assert added.status_code == 200
    said = call("add", "comments", {"data": {"task": "PRJ-5", "author": me, "body": "On it"}})
    assert said.status_code == 200
    assert call("list", "comments", {"where": {"task": "PRJ-5"}}).json()["total"] == 1


def test_a_teammate_cannot_delete_or_reshape(team):
    site, _, http, call, _ = team
    assert call("remove", "tasks", {"key": "PRJ-4"}).status_code == 403
    assert call("add", "statuses", {"data": {"id": "x", "name": "X", "category": "open"}}).status_code == 403
    assert call("add", "members", {"data": {"id": "eve", "name": "Eve"}}).status_code == 403
    assert call("change", "sprints", {"key": "sprint-1", "set": {"name": "Mine"}}).status_code == 403
    assert site.get("tasks", "PRJ-4")


def test_roles_and_invitations_only(made):
    site, _ = made
    apply(site, "projects")
    assert site.contact_settings["requests"] == "invite", "nobody joins without an invitation"
    roles = {r["role"]: r for r in run(site, "list_keys")["roles"]}
    assert set(roles) == {"member", "viewer", "lead"}
    assert all(g["ops"] == ["get", "list", "describe"] for g in roles["viewer"]["grants"])
    lead = {g["target"]: g["ops"] for g in roles["lead"]["grants"]}
    assert "remove" in lead["tasks"] and "move" in lead["spaces"]


def test_projects_tracks_sprints_dependencies_and_subtasks(made):
    site, _ = made
    apply(site, "projects")
    sprint = run(site, "list", target="tasks", where={"sprint": "sprint-1"}, sort="id")
    assert keys(sprint) == ["PRJ-1", "PRJ-2", "PRJ-3"]
    assert sum(i["data"]["estimate"] for i in sprint["items"]) == 21
    blocked = run(site, "get", target="tasks", key="PRJ-4", **{"with": ["blocked_by"]})
    assert blocked["with"]["blocked_by"][0]["data"]["status"] == "in_progress", "still blocked"
    assert keys(run(site, "list", target="tasks", where={"parent": "PRJ-2"})) == ["PRJ-3"]
    assert code(run, site, "remove", target="tasks", key="PRJ-2") != "", "a task with comments stays"
