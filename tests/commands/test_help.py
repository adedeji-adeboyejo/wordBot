"""/wordbot help: lists every command, privately, without touching AWS."""

import subprocess
import sys

from wordbot.commands import EPHEMERAL, SUBCOMMANDS, dispatch
from wordbot.commands.help import ADMIN_ONLY, LINES, help_text, subcommands


def help_interaction(guild_id: str | None = "123456789012345678") -> dict:
    found = {
        "id": "1577213517625561099",
        "type": 2,
        "data": {"name": "wordbot", "type": 1, "options": [{"name": "help", "type": 1}]},
    }
    if guild_id:
        found["guild_id"] = guild_id
    return found


def test_every_command_is_in_the_help_text():
    text = help_text()
    for name in subcommands():
        assert f"/wordbot {name}" in text, name


def test_every_user_command_has_a_written_line():
    # a new command still shows up without one, but it should get a proper line
    assert set(subcommands()) - ADMIN_ONLY == set(LINES)
    assert set(subcommands()) == set(SUBCOMMANDS)


def test_the_reply_is_private_and_pings_nobody():
    data = dispatch(help_interaction())["data"]
    assert data["content"] == help_text()
    assert data["flags"] == EPHEMERAL
    assert data["allowed_mentions"] == {"parse": []}


def test_it_works_in_a_direct_message_too():
    assert dispatch(help_interaction(None))["data"]["content"] == help_text()


def test_it_fits_in_one_message():
    assert len(help_text()) <= 2000  # Discord's limit for message content


def test_admins_are_told_how_to_start():
    assert help_text().endswith(
        "Admins: start with `/wordbot setup channel:#wordle`. wordbot reads the Wordle app's "
        "daily summaries in that channel; a fail counts as 7 guesses in averages."
    )


def test_help_needs_no_aws():
    # it must answer in a server that was never set up, so it never loads boto3
    code = (
        "import sys; from wordbot.commands import dispatch; "
        "dispatch({'id': '1', 'type': 2, 'data': {'name': 'wordbot', "
        "'options': [{'name': 'help', 'type': 1}]}}); sys.exit('boto3' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
