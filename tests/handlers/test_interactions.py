"""The Lambda behind POST /interactions, called with API Gateway HTTP API events."""

import base64
import json
import subprocess
import sys

import pytest
from nacl.signing import SigningKey

from wordbot import commands
from wordbot.commands import setup
from wordbot.commands.render import Reply
from wordbot.handlers.interactions import handler

KEY = SigningKey.generate()
TIMESTAMP = "1765650000"
PING_ID = str(((1_765_650_000_000 - 1_420_070_400_000) << 22) + 1)


@pytest.fixture(autouse=True)
def public_key(monkeypatch):
    monkeypatch.setenv("DISCORD_PUBLIC_KEY", KEY.verify_key.encode().hex())


def event(payload: dict, *, key=KEY, base64_body=False, sign_body=None) -> dict:
    """An HTTP API (payload 2.0) event as API Gateway would send it: lowercase headers."""
    body = json.dumps(payload)
    signature = key.sign((TIMESTAMP + (sign_body or body)).encode()).signature.hex()
    return {
        "version": "2.0",
        "headers": {"x-signature-ed25519": signature, "x-signature-timestamp": TIMESTAMP},
        "body": base64.b64encode(body.encode()).decode() if base64_body else body,
        "isBase64Encoded": base64_body,
    }


def call(evt: dict) -> tuple[int, dict]:
    response = handler(evt, None)
    assert response["headers"]["content-type"] == "application/json"
    return response["statusCode"], json.loads(response["body"])


def test_ping_gets_a_pong():
    # Discord sends this when you save the Interactions Endpoint URL
    assert call(event({"type": 1})) == (200, {"type": 1})


def test_wordbot_ping_gets_a_reply():
    interaction = {
        "id": PING_ID,
        "type": 2,
        "guild_id": "999",
        "data": {"name": "wordbot", "type": 1, "options": [{"name": "ping", "type": 1}]},
    }
    status, body = call(event(interaction))

    assert status == 200
    assert body["type"] == 4
    assert body["data"]["content"].startswith("Pong.")


def test_a_bad_signature_is_refused_with_401():
    status, body = call(event({"type": 1}, key=SigningKey.generate()))
    assert status == 401


def test_a_body_changed_after_signing_is_refused():
    status, _ = call(event({"type": 1}, sign_body='{"type": 2}'))
    assert status == 401


def test_missing_signature_headers_are_refused():
    evt = event({"type": 1})
    evt["headers"] = {}
    assert call(evt)[0] == 401


def test_headers_in_any_case_still_work():
    evt = event({"type": 1})
    evt["headers"] = {k.title(): v for k, v in evt["headers"].items()}
    assert call(evt) == (200, {"type": 1})


def test_a_base64_body_is_decoded_before_checking():
    assert call(event({"type": 1}, base64_body=True)) == (200, {"type": 1})


def test_an_interaction_type_we_dont_handle_gets_400():
    assert call(event({"type": 3, "id": PING_ID}))[0] == 400


def test_a_missing_public_key_is_a_server_error_not_a_crash(monkeypatch):
    monkeypatch.delenv("DISCORD_PUBLIC_KEY")
    assert call(event({"type": 1}))[0] == 500


def test_wordbot_setup_starts_the_worker_and_replies_at_once(monkeypatch):
    started = []
    monkeypatch.setattr(setup, "start_worker", started.append)
    interaction = {
        "id": PING_ID,
        "type": 2,
        "application_id": "1211781489931452447",
        "token": "interaction-token",
        "guild_id": "123456789012345678",
        "member": {"permissions": "32"},
        "data": {
            "name": "wordbot",
            "type": 1,
            "options": [
                {
                    "name": "setup",
                    "type": 1,
                    "options": [{"name": "channel", "type": 7, "value": "223456789012345678"}],
                }
            ],
        },
    }
    status, body = call(event(interaction))

    assert status == 200
    assert body["data"]["content"].startswith("Importing <#223456789012345678> history")
    assert body["data"]["flags"] == 64  # private
    assert [s["channel_id"] for s in started] == ["223456789012345678"]


def stats_interaction() -> dict:
    return {
        "id": PING_ID,
        "type": 2,
        "guild_id": "999",
        "member": {"user": {"id": "1"}, "permissions": "0"},
        "data": {"name": "wordbot", "type": 1, "options": [{"name": "stats", "type": 1}]},
    }


def test_the_log_line_has_the_time_taken_and_rows_read(monkeypatch, capsys):
    reply = Reply("a card", items=42)
    monkeypatch.setitem(commands.SUBCOMMANDS, "stats", lambda interaction, now: reply)
    assert call(event(stats_interaction()))[0] == 200

    line = json.loads(capsys.readouterr().out)
    assert line["command"] == "wordbot stats"
    assert line["guild_id"] == "999"
    assert line["items"] == 42
    assert isinstance(line["ms"], int)


def test_a_command_that_reads_nothing_logs_no_item_count(capsys):
    interaction = stats_interaction()
    interaction["data"]["options"][0]["name"] = "ping"
    call(event(interaction))
    line = json.loads(capsys.readouterr().out)
    assert "ms" in line
    assert "items" not in line


def test_starting_the_lambda_doesnt_import_boto3():
    # boto3 takes a good part of a second to import, so only commands that need it load it
    code = "import sys, wordbot.handlers.interactions; sys.exit('boto3' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
