"""CDK app entry point. Run CDK commands from this folder:

    cd infra
    cdk synth --profile wordbot     # build the CloudFormation template, deploy nothing
    cdk deploy --profile wordbot    # create or update the stack in AWS

Settings come from the repo's .env (see .env.example). envcheck stops with a clear message
if DISCORD_PUBLIC_KEY or WORDLE_APP_ID is missing or doesn't look right.
"""

from __future__ import annotations

import os

import aws_cdk as cdk
from wordbot_stack import REPO, WordbotStack

from wordbot.envcheck import load_dotenv, require

REGION = "ca-central-1"

load_dotenv(REPO / ".env")
public_key = require("DISCORD_PUBLIC_KEY")
wordle_app_id = require("WORDLE_APP_ID")  # the collector archives only its messages

app = cdk.App()
WordbotStack(
    app,
    "Wordbot",
    public_key=public_key,
    wordle_app_id=wordle_app_id,
    env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION),
    description="wordbot: Wordle stats for Discord servers",
)
cdk.Tags.of(app).add("project", "wordbot")
app.synth()
