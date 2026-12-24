"""scripts/register_commands.py --clear-guilds, with Discord faked in memory."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "register_commands.py"


@pytest.fixture
def script():
    pytest.importorskip("requests")
    spec = importlib.util.spec_from_file_location("register_commands", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Reply:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status
        self.ok = status < 400
        self.text = str(body)

    def json(self):
        return self.body


class FakeDiscord:
    def __init__(self, guild_count):
        self.guilds = [{"id": str(1000 + i), "name": f"server {i}"} for i in range(guild_count)]
        self.cleared = []

    def get(self, url, params, headers, timeout):
        assert url.endswith("/users/@me/guilds") and headers["Authorization"] == "Bot token"
        later = [g for g in self.guilds if int(g["id"]) > int(params["after"])]
        return Reply(later[: params["limit"]])

    def put(self, url, json, headers, timeout):
        assert json == []  # an empty list removes the server's commands
        self.cleared.append(url.split("/guilds/")[1].split("/")[0])
        return Reply([])


@pytest.mark.parametrize("count", [0, 3, 201, 450])
def test_clears_every_server_across_pages(script, monkeypatch, count):
    fake = FakeDiscord(count)
    monkeypatch.setattr(script.requests, "get", fake.get)
    monkeypatch.setattr(script.requests, "put", fake.put)
    assert script.clear_guild_commands("token", "app") == count
    assert fake.cleared == [g["id"] for g in fake.guilds]


def test_a_refusal_stops_with_the_reason(script, monkeypatch):
    fake = FakeDiscord(1)
    monkeypatch.setattr(script.requests, "get", fake.get)
    monkeypatch.setattr(script.requests, "put", lambda *a, **k: Reply("Missing Access", 403))
    with pytest.raises(SystemExit, match="403"):
        script.clear_guild_commands("token", "app")
