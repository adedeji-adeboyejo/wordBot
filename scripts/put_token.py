"""Copy the bot token from .env into AWS SSM Parameter Store as an encrypted SecureString.

    python scripts/put_token.py

The collector and the worker Lambdas read it from there, so the token never appears in
code, Git, the CloudFormation template or your shell history. Run this again whenever
you reset the token in the Discord Developer Portal.

Needs AWS credentials: run `aws sso login --profile wordBot` and set AWS_PROFILE=wordBot
in this terminal first.
"""

from __future__ import annotations

import os
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from wordbot.envcheck import load_dotenv, require

DEFAULT_PARAMETER = "/wordbot/discord-bot-token"  # must match the stack's TOKEN_PARAMETER


def main() -> None:
    load_dotenv()
    token = require("DISCORD_BOT_TOKEN")
    name = os.environ.get("TOKEN_PARAMETER", DEFAULT_PARAMETER)
    try:
        reply = boto3.client("ssm").put_parameter(
            Name=name,
            Description="wordbot's Discord bot token",
            Value=token,
            Type="SecureString",
            Overwrite=True,
        )
    except (BotoCoreError, ClientError) as error:
        sys.exit(
            f"Couldn't save the token: {error}\n"
            "Check you're signed in (aws sso login --profile wordBot) and that AWS_PROFILE "
            "is set in this terminal."
        )
    print(f"Saved the bot token as {name} (SecureString, version {reply['Version']}).")


if __name__ == "__main__":
    main()
