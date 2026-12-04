import re
from datetime import datetime, timedelta, timezone

import pytest

from aisites import Site, conformance, questions


class Clock:
    """A settable clock, so tests can move a site through time."""

    def __init__(self):
        self.t = datetime(2026, 11, 14, 18, 0, tzinfo=timezone.utc)  # Saturday 10:00 in Los Angeles

    def __call__(self):
        return self.t

    def set(self, *parts):
        self.t = datetime(*parts, tzinfo=timezone.utc)

    def advance(self, **delta):
        self.t += timedelta(**delta)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def made(tmp_path, clock):
    """(site, owner_key) for an empty site in Los Angeles time."""
    site, key = Site.create(tmp_path / "site", name="Test site", timezone="America/Los_Angeles",
                            currency="USD", clock=clock)
    yield site, key
    site.close()


@pytest.fixture
def site(made):
    return made[0]


# ---------------------------------------------------------------- every answer the suite sees must conform

SHAPED = re.compile(r"^(/s/[^/]+)?(/ask/[^/]+|/ask)$")
READS = re.compile(r"^(/s/[^/]+)?(/collections/[^/]+(/[^/]+)?|/hours(/[^/]+)?|/trees/[^/]+)$")
CHECKED = {"responses": 0, "answers": 0}


def conformance_problems(method: str, path: str, status: int, body) -> list:
    """What the published schema says is wrong with one response: [] when it conforms, None if not covered."""
    if not isinstance(body, dict):
        return None
    if isinstance(body.get("error"), dict) and isinstance(body["error"].get("code"), str):
        return conformance.problems(body, "error")      # every error, at every address
    if status != 200 or path.endswith("/schema"):
        return None
    if path.endswith("/.well-known/aisite.json") or ("format" in body and "ask" in body):
        return conformance.problems(body)               # a first response or a pointer
    if SHAPED.match(path) and not (method == "GET" and path.endswith("/ask")):
        return conformance.problems(body, "answer")
    if READS.match(path) and "shape" in body:
        return conformance.problems(body, "body")
    return None


@pytest.fixture(autouse=True, scope="session")
def answers_conform():
    """Check every JSON response a test receives, and every answer `ask` returns, against the schema."""
    from starlette.testclient import TestClient

    original_request, original_ask = TestClient.request, questions.ask

    def request(self, method, url, *args, **kwargs):
        response = original_request(self, method, url, *args, **kwargs)
        if "json" in response.headers.get("content-type", ""):
            try:
                body = response.json()
            except ValueError:
                return response
            found = conformance_problems(method.upper(), response.request.url.path, response.status_code, body)
            assert not found, f"{method} {url} breaks the format 1 schema: {found}"
            CHECKED["responses"] += found is not None
        return response

    def ask(*args, **kwargs):
        out = original_ask(*args, **kwargs)
        found = conformance.problems(out, "answer")
        assert not found, f"ask{args[1:3]} breaks the format 1 schema: {found}"
        CHECKED["answers"] += 1
        return out

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(TestClient, "request", request)
        patch.setattr(questions, "ask", ask)
        yield


def pytest_terminal_summary(terminalreporter):
    if CHECKED["responses"] or CHECKED["answers"]:
        terminalreporter.write_line(f"Checked against the format 1 schema: {CHECKED['responses']} responses, "
                                    f"{CHECKED['answers']} answers from `ask`.")
