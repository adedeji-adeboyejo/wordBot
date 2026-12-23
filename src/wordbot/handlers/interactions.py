"""Lambda entry point for POST /interactions: every slash command arrives here.

API Gateway (HTTP API, payload format 2.0) passes Discord's request in as `event`.
The steps: check Discord's signature, answer a PING with a PONG, send a command to
its subcommand, and return Discord's response as JSON. One JSON line per request
goes to CloudWatch Logs, with no usernames or message text in it. A command's line has
`ms`, how long this handler took, and `items`, how many table rows it read.
"""

from __future__ import annotations

import base64
import json
import os
import time

from wordbot.adapters.discord_verify import verify_request
from wordbot.commands import dispatch, subcommand_name

PING = 1  # interaction type Discord sends to check the endpoint
APPLICATION_COMMAND = 2  # a slash command
PONG = 1  # response type that answers a PING


def respond(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }


def log(**fields) -> None:
    print(json.dumps({"source": "interactions", **fields}))  # print -> CloudWatch Logs


def handler(event: dict, context) -> dict:
    started = time.perf_counter()
    public_key = os.environ.get("DISCORD_PUBLIC_KEY")
    if not public_key:
        log(level="error", message="DISCORD_PUBLIC_KEY is not set")
        return respond(500, {"error": "server not configured"})

    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode()

    signature = headers.get("x-signature-ed25519")
    timestamp = headers.get("x-signature-timestamp")
    if not verify_request(public_key, signature, timestamp, body):
        log(level="warning", message="invalid request signature")
        return respond(401, {"error": "invalid request signature"})

    interaction = json.loads(body)
    kind = interaction.get("type")
    if kind == PING:
        log(level="info", interaction="ping")
        return respond(200, {"type": PONG})
    if kind == APPLICATION_COMMAND:
        fields: dict = {}
        response = respond(200, dispatch(interaction, log_fields=fields))
        log(
            level="info",
            interaction="command",
            command=f"wordbot {subcommand_name(interaction)}",
            guild_id=interaction.get("guild_id"),
            ms=round((time.perf_counter() - started) * 1000),
            **fields,
        )
        return response

    log(level="warning", message="unhandled interaction type", type=kind)
    return respond(400, {"error": "unhandled interaction type"})
