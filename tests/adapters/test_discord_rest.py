"""Discord's REST API with the network faked: paging, headers, rate limits, errors."""

import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pytest

from wordbot.adapters import discord_rest
from wordbot.adapters.discord_rest import (
    DiscordError,
    edit_original_reply,
    get_messages,
    newest_message_id,
)

TOKEN = "MTIxMTc4MTQ4OTkzMTQ1MjQ0Nw.GhT2kq.abcdefghijklmnopqrstuvwxyz0123456789AB"


class FakeDiscord:
    """Stands in for urlopen: records requests and plays back queued replies."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, HTTPError):
            raise reply
        return io.BytesIO(json.dumps(reply).encode() if reply is not None else b"")


def http_error(status, body=None):
    raw = json.dumps(body or {}).encode()
    return HTTPError("https://discord.com", status, "error", {}, io.BytesIO(raw))


@pytest.fixture
def discord(monkeypatch):
    def install(*replies):
        fake = FakeDiscord(*replies)
        monkeypatch.setattr(discord_rest, "urlopen", fake)
        monkeypatch.setattr(discord_rest.time, "sleep", lambda seconds: fake.slept.append(seconds))
        fake.slept = []
        return fake

    return install


def test_messages_come_back_oldest_first(discord):
    fake = discord([{"id": "300"}, {"id": "100"}, {"id": "200"}])
    page = get_messages(TOKEN, "555", after="50")
    assert [m["id"] for m in page] == ["100", "200", "300"]

    request = fake.requests[0]
    url = urlparse(request.full_url)
    assert url.path == "/api/v10/channels/555/messages"
    assert parse_qs(url.query) == {"limit": ["100"], "after": ["50"]}
    assert request.get_header("Authorization") == f"Bot {TOKEN}"
    assert request.get_header("User-agent").startswith("DiscordBot (")


def test_before_is_sent_when_given(discord):
    fake = discord([])
    get_messages(TOKEN, "555", before="999")
    assert parse_qs(urlparse(fake.requests[0].full_url).query)["before"] == ["999"]


def test_newest_message_id(discord):
    discord([{"id": "777"}])
    assert newest_message_id(TOKEN, "555") == "777"


def test_an_empty_channel_has_no_newest_message(discord):
    discord([])
    assert newest_message_id(TOKEN, "555") is None


def test_rate_limits_wait_then_retry(discord):
    fake = discord(http_error(429, {"retry_after": 1.5}), [{"id": "1"}])
    assert get_messages(TOKEN, "555") == [{"id": "1"}]
    assert fake.slept == [pytest.approx(1.6)]
    assert len(fake.requests) == 2


def test_rate_limits_eventually_give_up(discord):
    discord(*[http_error(429, {"retry_after": 0})] * discord_rest.MAX_TRIES)
    with pytest.raises(DiscordError) as error:
        get_messages(TOKEN, "555")
    assert error.value.status == 429


@pytest.mark.parametrize(("status", "hint"), [(401, "token"), (403, "channel"), (404, "exist")])
def test_errors_carry_the_status_and_a_hint(discord, status, hint):
    discord(http_error(status))
    with pytest.raises(DiscordError) as error:
        get_messages(TOKEN, "555")
    assert error.value.status == status
    assert hint in str(error.value)


def test_editing_a_reply_uses_the_interaction_token_not_the_bot_token(discord):
    fake = discord(None)
    edit_original_reply("1211781489931452447", "interaction-token", "Imported 3 summaries.")
    request = fake.requests[0]
    assert request.get_method() == "PATCH"
    assert request.full_url.endswith(
        "/webhooks/1211781489931452447/interaction-token/messages/@original"
    )
    assert request.get_header("Authorization") is None
    assert json.loads(request.data) == {"content": "Imported 3 summaries."}
