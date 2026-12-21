"""Discord's REST API, with Python's own urllib so the Lambda package needs nothing new.

    get_messages(token, channel_id, after="1234")    # up to 100 messages, oldest first
    newest_message_id(token, channel_id)
    edit_original_reply(application_id, interaction_token, "Done!")

Every request sends the bot's token and a User-Agent, as dump_messages.py did. A 429
(rate limited) waits as long as Discord says and tries again; 401, 403 and 404 raise
DiscordError with the status, so callers can say which setting to fix.
"""

from __future__ import annotations

import json
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://discord.com/api/v10"
USER_AGENT = "DiscordBot (https://github.com/adedeji-adeboyejo/wordBot, 0.1.0)"
PAGE_SIZE = 100  # the most Discord returns per request
MAX_TRIES = 5
MAX_WAIT_SECONDS = 30.0

FIXES = {
    401: "the bot token is wrong or was reset",
    403: "the bot can't see that channel or read its history",
    404: "that channel doesn't exist, or the bot isn't in its server",
}


class DiscordError(Exception):
    def __init__(self, status: int, message: str = "") -> None:
        self.status = status
        super().__init__(f"Discord returned {status}: {message or FIXES.get(status, 'error')}")


def call(method: str, path: str, *, token: str | None = None, body: dict | None = None):
    """One request to Discord. Returns the parsed JSON reply (None for an empty one)."""
    headers = {"User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bot {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    for _ in range(MAX_TRIES):
        request = Request(f"{API}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=10) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except HTTPError as error:
            if error.code != 429:
                raise DiscordError(error.code) from None
            time.sleep(min(retry_after(error), MAX_WAIT_SECONDS) + 0.1)
    raise DiscordError(429, "still rate limited after several tries")


def retry_after(error: HTTPError) -> float:
    """How long Discord asked us to wait, in seconds."""
    try:
        return float(json.loads(error.read() or b"{}").get("retry_after", 1.0))
    except ValueError, AttributeError:
        return float(error.headers.get("Retry-After", 1.0)) if error.headers else 1.0


def get_messages(
    token: str,
    channel_id: str,
    *,
    before: str | None = None,
    after: str | None = None,
    limit: int = PAGE_SIZE,
) -> list[dict]:
    """Up to `limit` messages before or after a message ID, sorted oldest first.

    Sorting by ID here means callers never depend on the order Discord sends them in.
    """
    params = {"limit": limit}
    if before:
        params["before"] = before
    if after:
        params["after"] = after
    page = call("GET", f"/channels/{channel_id}/messages?{urlencode(params)}", token=token)
    return sorted(page or [], key=lambda message: int(message["id"]))


def newest_message_id(token: str, channel_id: str) -> str | None:
    """The ID of the channel's newest message, or None if it has none."""
    page = get_messages(token, channel_id, limit=1)
    return page[-1]["id"] if page else None


def edit_original_reply(application_id: str, interaction_token: str, content: str) -> None:
    """Replace the text of a slash command's first reply.

    The interaction's own token authorizes this, not the bot token, and it works for
    15 minutes after the command.
    """
    call(
        "PATCH",
        f"/webhooks/{application_id}/{interaction_token}/messages/@original",
        body={"content": content},
    )
