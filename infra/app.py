"""CDK app entry point. Run CDK commands from this folder:

    cd infra
    cdk synth --profile wordbot     # build the CloudFormation template, deploy nothing
    cdk deploy --profile wordbot    # create or update the stack in AWS

Settings come from the repo's .env (see .env.example); DISCORD_PUBLIC_KEY is required.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import aws_cdk as cdk
from wordbot_stack import REPO, WordbotStack

REGION = "ca-central-1"


def load_dotenv(path: Path) -> None:
    """Copy KEY=value lines from .env into environment variables (if not already set)."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv(REPO / ".env")
public_key = os.environ.get("DISCORD_PUBLIC_KEY", "").strip()
if not public_key:
    sys.exit(
        "DISCORD_PUBLIC_KEY is missing. Copy it from Discord Developer Portal > "
        "General Information > Public Key into .env, then try again."
    )

app = cdk.App()
WordbotStack(
    app,
    "Wordbot",
    public_key=public_key,
    env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION),
    description="wordbot: Wordle stats for Discord servers",
)
cdk.Tags.of(app).add("project", "wordbot")
app.synth()
