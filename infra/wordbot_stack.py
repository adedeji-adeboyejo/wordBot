"""The AWS resources for wordbot. Phase 2: one Lambda behind one HTTP API route.

    Discord --POST /interactions--> API Gateway (HTTP API) --> Lambda (interactions)
                                                                  |
                                                       CloudWatch Logs (14 days)

Later phases add the collector, S3, the parser and DynamoDB to this same stack.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import aws_cdk as cdk
import jsii
from aws_cdk import aws_apigatewayv2 as apigw
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from constructs import Construct

REPO = Path(__file__).resolve().parent.parent
RUNTIME = lambda_.Runtime.PYTHON_3_14
ARCHITECTURE = lambda_.Architecture.ARM_64  # Graviton: cheaper per millisecond than x86
WHEEL_PLATFORM = "manylinux2014_aarch64"  # pip's name for Linux on ARM, to match


def runtime_dependencies() -> list[str]:
    """The packages the Lambda needs: [project].dependencies in pyproject.toml."""
    with open(REPO / "pyproject.toml", "rb") as f:
        return tomllib.load(f)["project"]["dependencies"]


@jsii.implements(cdk.ILocalBundling)
class PipBundling:
    """Builds the Lambda's code folder on this computer, so Docker isn't needed.

    pip downloads Linux ARM wheels of the dependencies (whatever OS you deploy from),
    then wordbot's own package is copied in next to them.
    """

    def try_bundle(self, output_dir: str, *args, **kwargs) -> bool:
        subprocess.run(
            [
                sys.executable, "-m", "pip", "install", "--quiet", "--no-compile",
                "--target", output_dir,
                "--platform", WHEEL_PLATFORM, "--implementation", "cp",
                "--python-version", "3.14", "--only-binary=:all:",
                *runtime_dependencies(),
            ],
            check=True,
        )  # fmt: skip
        shutil.copytree(
            REPO / "src" / "wordbot",
            Path(output_dir) / "wordbot",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        return True


def lambda_code() -> lambda_.Code:
    return lambda_.Code.from_asset(
        str(REPO / "src"),
        asset_hash_type=cdk.AssetHashType.OUTPUT,  # redeploy only when the built code changes
        bundling=cdk.BundlingOptions(
            image=RUNTIME.bundling_image,  # required by the API; unused when local works
            local=PipBundling(),
            command=["bash", "-c", "echo 'Local bundling failed: see the error above' && exit 1"],
        ),
    )


class WordbotStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, *, public_key: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        log_group = logs.LogGroup(
            self,
            "InteractionsLogs",
            retention=logs.RetentionDays.TWO_WEEKS,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )

        interactions = lambda_.Function(
            self,
            "Interactions",
            description="Answers wordbot's slash commands",
            runtime=RUNTIME,
            architecture=ARCHITECTURE,
            handler="wordbot.handlers.interactions.handler",
            code=lambda_code(),
            memory_size=256,
            timeout=cdk.Duration.seconds(5),  # Discord gives up after 3 seconds anyway
            environment={"DISCORD_PUBLIC_KEY": public_key},  # a public key: safe here
            log_group=log_group,
        )

        api = apigw.HttpApi(self, "Api", description="Discord interactions endpoint for wordbot")
        api.add_routes(
            path="/interactions",
            methods=[apigw.HttpMethod.POST],
            integration=integrations.HttpLambdaIntegration("InteractionsIntegration", interactions),
        )

        # A cap on requests per second, so a flood of junk requests can't run up a bill
        stage = api.default_stage.node.default_child
        stage.default_route_settings = apigw.CfnStage.RouteSettingsProperty(
            throttling_rate_limit=10, throttling_burst_limit=20
        )

        cdk.CfnOutput(
            self,
            "InteractionsEndpointUrl",
            value=f"{api.url}interactions",
            description="Paste into Discord Developer Portal > General Information",
        )
        cdk.CfnOutput(
            self,
            "LogGroupName",
            value=log_group.log_group_name,
            description="aws logs tail <this> --since 10m --profile wordbot",
        )
