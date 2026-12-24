"""CDK app entry point. Run CDK commands from this folder:

    cd infra
    cdk synth Wordbot               # build the CloudFormation template, deploy nothing
    cdk deploy Wordbot              # create or update the stack in AWS

From step 5b on, GitHub deploys Wordbot when main changes. WordbotGithub, the role GitHub
uses to do that, is only added when you name the repo, and you deploy it yourself once:

    cdk deploy WordbotGithub -c github_repo=your-name/wordBot
    cdk deploy WordbotGithub -c github_repo=your-name/wordBot -c oidc_provider_arn=arn:...
                                    # if the account already has GitHub's OIDC provider

Settings come from the repo's .env (see .env.example). envcheck stops with a clear message
if DISCORD_PUBLIC_KEY, WORDLE_APP_ID or ALERT_EMAIL is missing or doesn't look right.
"""

from __future__ import annotations

import os

import aws_cdk as cdk
from github_stack import GithubDeployStack
from wordbot_stack import REPO, WordbotStack

from wordbot.envcheck import load_dotenv, require

REGION = "ca-central-1"

load_dotenv(REPO / ".env")
public_key = require("DISCORD_PUBLIC_KEY")
wordle_app_id = require("WORDLE_APP_ID")  # the collector archives only its messages
alert_email = require("ALERT_EMAIL")  # where the error alarm sends its emails

app = cdk.App()
WordbotStack(
    app,
    "Wordbot",
    public_key=public_key,
    wordle_app_id=wordle_app_id,
    alert_email=alert_email,
    env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION),
    description="wordbot: Wordle stats for Discord servers",
)

github_repo = app.node.try_get_context("github_repo")
if github_repo:  # never set by the pipeline, so GitHub can't change its own access
    GithubDeployStack(
        app,
        "WordbotGithub",
        github_repo=github_repo,
        oidc_provider_arn=app.node.try_get_context("oidc_provider_arn"),
        env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION),
        description="wordbot: the role GitHub Actions deploys with",
    )

cdk.Tags.of(app).add("project", "wordbot")
app.synth()
