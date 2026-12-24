"""The .env checks: good values pass, placeholders and mangled values stop with the name."""

import os

import pytest

from wordbot.envcheck import SETTINGS, load_dotenv, optional, problem, require

GOOD = {
    # A made-up token in the real shape: base64 user ID, timestamp, signature
    "DISCORD_BOT_TOKEN": "MTIxMTc4MTQ4OTkzMTQ1MjQ0Nw.GhT2kq.abcdefghijklmnopqrstuvwxyz0123456789AB",
    "DISCORD_PUBLIC_KEY": "ab" * 32,
    "DISCORD_APPLICATION_ID": "1211781489931452447",
    "DISCORD_GUILD_ID": "123456789012345678",
    "WORDLE_CHANNEL_ID": "123456789012345679",
    "WORDLE_APP_ID": "1211781489931452447",
    "ALERT_EMAIL": "deji@example.com",
}


@pytest.mark.parametrize("name", sorted(SETTINGS))
def test_good_values_pass(name):
    assert problem(name, GOOD[name]) is None


@pytest.mark.parametrize(
    ("name", "value", "says"),
    [
        ("DISCORD_BOT_TOKEN", "paste-your-token-here", "placeholder"),
        ("DISCORD_BOT_TOKEN", "<token>", "placeholder"),
        ("DISCORD_BOT_TOKEN", "not-a-token", "three parts"),
        ("DISCORD_PUBLIC_KEY", "ab" * 31 + "a", "64 hex"),
        ("DISCORD_PUBLIC_KEY", "zz" * 32, "64 hex"),
        ("DISCORD_GUILD_ID", "12345678901234567x", "17 to 20 digits"),
        ("WORDLE_APP_ID", "1234", "17 to 20 digits"),
        ("WORDLE_CHANNEL_ID", "1234 5678", "placeholder"),
        ("ALERT_EMAIL", "deji.example.com", "an email address"),
        ("ALERT_EMAIL", "deji@example", "an email address"),
        ("ALERT_EMAIL", "<your email>", "placeholder"),
        ("DISCORD_APPLICATION_ID", "", "missing"),
        ("DISCORD_APPLICATION_ID", "   ", "missing"),
    ],
)
def test_bad_values_name_the_setting(name, value, says):
    message = problem(name, value)
    assert message is not None
    assert message.startswith(name)
    assert says in message


def test_the_value_is_never_printed():
    leaked = "paste-SECRET-VALUE"
    assert leaked not in problem("DISCORD_BOT_TOKEN", leaked)


def test_require_returns_a_good_value(monkeypatch):
    monkeypatch.setenv("DISCORD_GUILD_ID", f"  {GOOD['DISCORD_GUILD_ID']} ")
    assert require("DISCORD_GUILD_ID") == GOOD["DISCORD_GUILD_ID"]


def test_require_stops_on_a_bad_value(monkeypatch):
    monkeypatch.setenv("DISCORD_PUBLIC_KEY", "paste-here")
    with pytest.raises(SystemExit, match="DISCORD_PUBLIC_KEY looks like a placeholder"):
        require("DISCORD_PUBLIC_KEY")


def test_optional_allows_blank_but_not_wrong(monkeypatch):
    monkeypatch.delenv("WORDLE_APP_ID", raising=False)
    assert optional("WORDLE_APP_ID") is None
    monkeypatch.setenv("WORDLE_APP_ID", "nope")
    with pytest.raises(SystemExit):
        optional("WORDLE_APP_ID")


def test_load_dotenv_reads_values_and_keeps_existing_ones(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# comment\nDISCORD_GUILD_ID="111"\nWORDLE_APP_ID=222\n', encoding="utf-8")
    monkeypatch.delenv("DISCORD_GUILD_ID", raising=False)
    monkeypatch.setenv("WORDLE_APP_ID", "already set")
    load_dotenv(env)
    assert os.environ["DISCORD_GUILD_ID"] == "111"
    assert os.environ["WORDLE_APP_ID"] == "already set"
