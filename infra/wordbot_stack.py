"""The AWS resources for wordbot, all in one stack.

    Discord --POST /interactions--> API Gateway (HTTP API) --> Lambda (interactions)

    EventBridge (every hour) --> Lambda (collector) --Discord REST--> S3 archive
    S3 archive (raw/...json) --new file--> Lambda (parser) --> DynamoDB table "wordbot"

Every Lambda logs to its own CloudWatch log group, kept 14 days. The bot token lives in
SSM Parameter Store (scripts/put_token.py puts it there), never in this template.

    /wordbot setup --> Lambda (interactions) --starts--> Lambda (worker) --> S3 archive
    /wordbot stats --> Lambda (interactions) --one Query--> DynamoDB table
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
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_notifications as s3n
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subscriptions
from aws_cdk import aws_ssm as ssm
from constructs import Construct

REPO = Path(__file__).resolve().parent.parent
TABLE_NAME = "wordbot"
REGISTERED_INDEX = "Registered"  # must match wordbot.adapters.store_dynamo
ALARM_NAME = "wordbot-errors"
ALARM_PERIOD = cdk.Duration.minutes(5)
METRIC_NAMESPACE = "wordbot"
ERROR_LINES_METRIC = "ErrorLines"  # log lines with "level": "error", from every function
TOKEN_PARAMETER = "/wordbot/discord-bot-token"  # must match scripts/put_token.py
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
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        public_key: str,
        wordle_app_id: str,
        alert_email: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)
        self.code = lambda_code()  # built once, shared by every function

        # --- Slash commands (Phase 2) ---
        interactions, interactions_logs = self.python_function(
            "Interactions",
            description="Answers wordbot's slash commands",
            handler="wordbot.handlers.interactions.handler",
            timeout=cdk.Duration.seconds(5),  # Discord gives up after 3 seconds anyway
            environment={"DISCORD_PUBLIC_KEY": public_key},  # a public key: safe here
            memory_size=512,  # more memory means more CPU, so cold starts are quicker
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

        # --- Storage (Phase 3a) ---
        # Both are kept if the stack is deleted: the archive is the backup, and the table
        # can be rebuilt from it.
        archive = s3.Bucket(
            self,
            "Archive",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            encryption=s3.BucketEncryption.S3_MANAGED,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        table = dynamodb.Table(
            self,
            "Table",
            table_name=TABLE_NAME,
            partition_key=dynamodb.Attribute(name="PK", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="SK", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )
        # Only config rows carry `registered`, so this index lists one entry per server
        table.add_global_secondary_index(
            index_name=REGISTERED_INDEX,
            partition_key=dynamodb.Attribute(name="registered", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # --- Parser (Phase 3a): each new archive file becomes rows ---
        parser, parser_logs = self.python_function(
            "Parser",
            description="Parses archived Wordle messages into DynamoDB rows",
            handler="wordbot.handlers.parser_fn.handler",
            timeout=cdk.Duration.seconds(30),
            environment={"TABLE_NAME": table.table_name},
        )
        archive.grant_read(parser)
        table.grant_read_write_data(parser)
        archive.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(parser),
            s3.NotificationKeyFilter(prefix="raw/", suffix=".json"),
        )

        # --- Collector (Phase 3b): every hour, new Wordle messages go to the archive ---
        token = ssm.StringParameter.from_secure_string_parameter_attributes(
            self, "BotToken", parameter_name=TOKEN_PARAMETER
        )
        collector, collector_logs = self.python_function(
            "Collector",
            description="Archives new Wordle messages from every registered server",
            handler="wordbot.handlers.collector.handler",
            timeout=cdk.Duration.seconds(60),
            environment={
                "TABLE_NAME": table.table_name,
                "BUCKET_NAME": archive.bucket_name,
                "WORDLE_APP_ID": wordle_app_id,
                "TOKEN_PARAMETER": TOKEN_PARAMETER,  # the parameter's name, not the token
            },
            retry_attempts=0,  # a failed run is simply retried by the next hour's
        )
        token.grant_read(collector)
        archive.grant_put(collector, "raw/*")
        table.grant_read_write_data(collector)
        events.Rule(
            self,
            "CollectorSchedule",
            description="Runs wordbot's collector every hour",
            schedule=events.Schedule.rate(cdk.Duration.hours(1)),
            targets=[targets.LambdaFunction(collector, retry_attempts=0)],
        )

        # --- Worker (Phase 3c): /wordbot setup imports a channel's whole history ---
        worker, worker_logs = self.python_function(
            "Worker",
            description="Imports a server's Wordle history when /wordbot setup runs",
            handler="wordbot.handlers.worker.handler",
            timeout=cdk.Duration.minutes(10),
            environment={
                "TABLE_NAME": table.table_name,
                "BUCKET_NAME": archive.bucket_name,
                "WORDLE_APP_ID": wordle_app_id,
                "TOKEN_PARAMETER": TOKEN_PARAMETER,
            },
            retry_attempts=0,  # running setup again is the retry
        )
        token.grant_read(worker)
        archive.grant_put(worker, "raw/*")
        table.grant_read_write_data(worker)
        # The interactions Lambda may start the worker, and gains nothing else
        worker.grant_invoke(interactions)
        interactions.add_environment("WORKER_FUNCTION_NAME", worker.function_name)

        # --- Stats commands (Phase 4): read a server's rows ---
        # forget-me and remember-me (Phase 5d) also write or delete one player's opt-out
        # row and read the config row. Deleting a player's results is the worker's job.
        table.grant(
            interactions,
            "dynamodb:Query",
            "dynamodb:GetItem",
            "dynamodb:UpdateItem",
            "dynamodb:DeleteItem",
        )
        interactions.add_environment("TABLE_NAME", table.table_name)

        # --- Error alarm (Phase 5c): one email when anything goes wrong ---
        # Two kinds of error count: a Lambda run that fails (its Errors metric), and a log
        # line with "level": "error", which is how wordbot reports problems it handles
        # itself, such as a summary it couldn't parse.
        alerts = sns.Topic(self, "Alerts", display_name="wordbot alerts")
        alerts.add_subscription(subscriptions.EmailSubscription(alert_email))

        functions = {
            "Interactions": (interactions, interactions_logs),
            "Parser": (parser, parser_logs),
            "Collector": (collector, collector_logs),
            "Worker": (worker, worker_logs),
        }
        counted: dict[str, cloudwatch.IMetric] = {}
        for name, (function, log_group) in functions.items():
            counted[f"{name.lower()}Failures"] = function.metric_errors(
                period=ALARM_PERIOD, statistic="Sum"
            )
            logs.MetricFilter(
                self,
                f"{name}ErrorLines",
                log_group=log_group,
                metric_namespace=METRIC_NAMESPACE,
                metric_name=ERROR_LINES_METRIC,
                filter_pattern=logs.FilterPattern.string_value("$.level", "=", "error"),
                metric_value="1",
            )
        counted["errorLines"] = cloudwatch.Metric(
            namespace=METRIC_NAMESPACE,
            metric_name=ERROR_LINES_METRIC,
            period=ALARM_PERIOD,
            statistic="Sum",
        )

        alarm = cloudwatch.Alarm(
            self,
            "ErrorAlarm",
            alarm_name=ALARM_NAME,
            alarm_description=(
                "A wordbot Lambda failed or logged an error in the last 5 minutes. "
                'Check each function\'s log group for lines with "level": "error".'
            ),
            metric=cloudwatch.MathExpression(
                # FILL(..., 0): a metric with no data in a period counts as no errors
                expression=" + ".join(f"FILL({key}, 0)" for key in counted),
                using_metrics=counted,
                period=ALARM_PERIOD,
                label="wordbot errors",
            ),
            threshold=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            evaluation_periods=1,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        alarm.add_alarm_action(cw_actions.SnsAction(alerts))
        alarm.add_ok_action(cw_actions.SnsAction(alerts))  # and one when it's fixed

        # --- Printed after every deploy ---
        outputs = {
            "InteractionsEndpointUrl": (
                f"{api.url}interactions",
                "Paste into Discord Developer Portal > General Information",
            ),
            "InteractionsFunctionName": (
                interactions.function_name,
                "The Lambda that answers slash commands",
            ),
            "LogGroupName": (
                interactions_logs.log_group_name,
                "aws logs tail <this> --since 10m --profile wordBot",
            ),
            "BucketName": (archive.bucket_name, "The S3 archive of raw Wordle messages"),
            "TableName": (table.table_name, "The DynamoDB table"),
            "ParserLogGroupName": (parser_logs.log_group_name, "The parser's logs"),
            "CollectorFunctionName": (
                collector.function_name,
                "aws lambda invoke --function-name <this> out.json",
            ),
            "CollectorLogGroupName": (collector_logs.log_group_name, "The collector's logs"),
            "WorkerLogGroupName": (worker_logs.log_group_name, "The backfill worker's logs"),
            "ErrorAlarmName": (alarm.alarm_name, "Emails ALERT_EMAIL when anything fails"),
        }
        for name, (value, description) in outputs.items():
            cdk.CfnOutput(self, name, value=value, description=description)

    def python_function(
        self,
        name: str,
        *,
        description: str,
        handler: str,
        timeout: cdk.Duration,
        environment: dict[str, str],
        retry_attempts: int = 2,
        memory_size: int = 256,
    ) -> tuple[lambda_.Function, logs.LogGroup]:
        """A Lambda running wordbot's code, with its own log group kept 14 days."""
        log_group = logs.LogGroup(
            self,
            f"{name}Logs",
            retention=logs.RetentionDays.TWO_WEEKS,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        function = lambda_.Function(
            self,
            name,
            description=description,
            runtime=RUNTIME,
            architecture=ARCHITECTURE,
            handler=handler,
            code=self.code,
            memory_size=memory_size,
            timeout=timeout,
            environment=environment,
            log_group=log_group,
            retry_attempts=retry_attempts,  # retries after a failed asynchronous run
        )
        return function, log_group
