"""The bot token, read from SSM Parameter Store (a SecureString) once per cold start.

scripts/put_token.py puts it there from .env, so it never appears in code, Git or the
CloudFormation template. TOKEN_PARAMETER names the parameter; the stack sets it.
"""

from __future__ import annotations

import os
from functools import cache

import boto3

DEFAULT_PARAMETER = "/wordbot/discord-bot-token"


@cache
def bot_token() -> str:
    """The bot token. Call bot_token.cache_clear() after a 401 to read it again."""
    name = os.environ.get("TOKEN_PARAMETER", DEFAULT_PARAMETER)
    reply = boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)
    return reply["Parameter"]["Value"]
