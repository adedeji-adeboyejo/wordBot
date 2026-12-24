"""The CDK stack builds the template we expect. Needs the infra extra: pip install -e ".[infra]".

Bundling (pip downloading the Lambda's packages) is switched off here, so these tests
check the template quickly and offline; `cdk synth` in infra/ does the real build.
"""

import json
import sys
from pathlib import Path

import pytest

cdk = pytest.importorskip("aws_cdk")
from aws_cdk.assertions import Match, Template  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "infra"))
from wordbot_stack import WordbotStack  # noqa: E402


@pytest.fixture(scope="module")
def template() -> Template:
    app = cdk.App(context={"aws:cdk:bundling-stacks": []})  # skip bundling in tests
    stack = WordbotStack(
        app,
        "Test",
        public_key="ab" * 32,
        wordle_app_id="1211781489931452447",
        alert_email="deji@example.com",
    )
    return Template.from_stack(stack)


def wordbot_functions(template) -> dict[str, dict]:
    """Our Lambdas by handler (the CDK adds a small one of its own for the S3 trigger)."""
    functions = template.find_resources("AWS::Lambda::Function")
    props = [f["Properties"] for f in functions.values()]
    return {p["Handler"]: p for p in props if p.get("Handler", "").startswith("wordbot.")}


def test_our_lambdas_are_interactions_parser_collector_and_worker(template):
    assert set(wordbot_functions(template)) == {
        "wordbot.handlers.interactions.handler",
        "wordbot.handlers.parser_fn.handler",
        "wordbot.handlers.collector.handler",
        "wordbot.handlers.worker.handler",
    }


def test_every_lambda_runs_python_314_on_arm(template):
    for props in wordbot_functions(template).values():
        assert props["Runtime"] == "python3.14"
        assert props["Architectures"] == ["arm64"]


def test_only_interactions_gets_the_bigger_memory(template):
    memory = {h.split(".")[2]: p["MemorySize"] for h, p in wordbot_functions(template).items()}
    assert memory == {"interactions": 512, "parser_fn": 256, "collector": 256, "worker": 256}


def test_interactions_lambda(template):
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Handler": "wordbot.handlers.interactions.handler",
            "Timeout": 5,
            "Environment": {"Variables": {"DISCORD_PUBLIC_KEY": "ab" * 32}},
        },
    )


def test_parser_lambda_knows_the_table(template):
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Handler": "wordbot.handlers.parser_fn.handler",
            "Timeout": 30,
            "Environment": {"Variables": {"TABLE_NAME": Match.any_value()}},
        },
    )


def test_archive_bucket_is_private_and_kept(template):
    template.has_resource(
        "AWS::S3::Bucket",
        {
            "DeletionPolicy": "Retain",
            "Properties": {
                "PublicAccessBlockConfiguration": {
                    "BlockPublicAcls": True,
                    "BlockPublicPolicy": True,
                    "IgnorePublicAcls": True,
                    "RestrictPublicBuckets": True,
                }
            },
        },
    )
    template.resource_count_is("AWS::S3::BucketPolicy", 1)  # denies plain-HTTP requests


def test_table_matches_the_data_model_and_is_kept(template):
    template.has_resource(
        "AWS::DynamoDB::Table",
        {
            "DeletionPolicy": "Retain",
            "Properties": {
                "TableName": "wordbot",
                "BillingMode": "PAY_PER_REQUEST",
                "KeySchema": [
                    {"AttributeName": "PK", "KeyType": "HASH"},
                    {"AttributeName": "SK", "KeyType": "RANGE"},
                ],
                "GlobalSecondaryIndexes": [
                    Match.object_like(
                        {
                            "IndexName": "Registered",
                            "KeySchema": [{"AttributeName": "registered", "KeyType": "HASH"}],
                            "Projection": {"ProjectionType": "ALL"},
                        }
                    )
                ],
            },
        },
    )


def test_new_json_files_under_raw_start_the_parser(template):
    [notifications] = template.find_resources("Custom::S3BucketNotifications").values()
    [config] = notifications["Properties"]["NotificationConfiguration"][
        "LambdaFunctionConfigurations"
    ]
    assert config["Events"] == ["s3:ObjectCreated:*"]
    rules = {r["Name"]: r["Value"] for r in config["Filter"]["Key"]["FilterRules"]}
    assert rules == {"prefix": "raw/", "suffix": ".json"}
    assert config["LambdaFunctionArn"]["Fn::GetAtt"][0].startswith("Parser")


def test_only_post_interactions_is_routed(template):
    template.resource_count_is("AWS::ApiGatewayV2::Route", 1)
    template.has_resource_properties("AWS::ApiGatewayV2::Route", {"RouteKey": "POST /interactions"})


def test_requests_are_throttled(template):
    template.has_resource_properties(
        "AWS::ApiGatewayV2::Stage",
        {"DefaultRouteSettings": {"ThrottlingRateLimit": 10, "ThrottlingBurstLimit": 20}},
    )


def test_every_log_group_is_kept_two_weeks(template):
    groups = template.find_resources("AWS::Logs::LogGroup")
    assert len(groups) == 4
    assert all(g["Properties"]["RetentionInDays"] == 14 for g in groups.values())


@pytest.mark.parametrize(
    "name",
    [
        "InteractionsEndpointUrl",
        "InteractionsFunctionName",
        "LogGroupName",
        "BucketName",
        "TableName",
        "ParserLogGroupName",
        "CollectorFunctionName",
        "CollectorLogGroupName",
        "WorkerLogGroupName",
    ],
)
def test_names_needed_later_are_printed_after_deploy(template, name):
    template.has_output(name, {"Value": Match.any_value()})


def logical_id_of(template, handler: str) -> str:
    functions = template.find_resources(
        "AWS::Lambda::Function", {"Properties": {"Handler": f"wordbot.handlers.{handler}.handler"}}
    )
    [logical_id] = functions
    return logical_id


def collector_logical_id(template) -> str:
    return logical_id_of(template, "collector")


def test_collector_lambda_knows_where_things_are(template):
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Handler": "wordbot.handlers.collector.handler",
            "Timeout": 60,
            "Environment": {
                "Variables": {
                    "TABLE_NAME": Match.any_value(),
                    "BUCKET_NAME": Match.any_value(),
                    "WORDLE_APP_ID": "1211781489931452447",
                    "TOKEN_PARAMETER": "/wordbot/discord-bot-token",
                }
            },
        },
    )


def test_no_lambda_holds_the_bot_token(template):
    for props in wordbot_functions(template).values():
        variables = props.get("Environment", {}).get("Variables", {})
        assert "DISCORD_BOT_TOKEN" not in variables


def test_collector_runs_every_hour(template):
    template.has_resource_properties(
        "AWS::Events::Rule",
        {
            "ScheduleExpression": "rate(1 hour)",
            "State": "ENABLED",
            "Targets": [
                Match.object_like({"Arn": {"Fn::GetAtt": [collector_logical_id(template), "Arn"]}})
            ],
        },
    )


def test_a_failed_collector_run_is_not_retried(template):
    template.has_resource_properties(
        "AWS::Lambda::EventInvokeConfig",
        {"FunctionName": {"Ref": collector_logical_id(template)}, "MaximumRetryAttempts": 0},
    )


def test_collector_can_read_the_token_parameter(template):
    policies = template.find_resources("AWS::IAM::Policy")
    statements = [
        statement
        for policy in policies.values()
        for statement in policy["Properties"]["PolicyDocument"]["Statement"]
    ]
    reads = [s for s in statements if "ssm:GetParameter" in s["Action"]]
    assert reads
    assert "parameter/wordbot/discord-bot-token" in json.dumps(reads)


def statements_for(template, handler: str) -> list[dict]:
    """The IAM policy statements attached to one Lambda's role."""
    role = template.find_resources("AWS::Lambda::Function")[logical_id_of(template, handler)][
        "Properties"
    ]["Role"]["Fn::GetAtt"][0]
    policies = template.find_resources("AWS::IAM::Policy").values()
    return [
        statement
        for policy in policies
        if {"Ref": role} in policy["Properties"]["Roles"]
        for statement in policy["Properties"]["PolicyDocument"]["Statement"]
    ]


def test_worker_lambda_has_ten_minutes_and_no_retries(template):
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Handler": "wordbot.handlers.worker.handler",
            "Timeout": 600,
            "Environment": {
                "Variables": {
                    "WORDLE_APP_ID": "1211781489931452447",
                    "TOKEN_PARAMETER": "/wordbot/discord-bot-token",
                    "TABLE_NAME": Match.any_value(),
                    "BUCKET_NAME": Match.any_value(),
                }
            },
        },
    )
    template.has_resource_properties(
        "AWS::Lambda::EventInvokeConfig",
        {"FunctionName": {"Ref": logical_id_of(template, "worker")}, "MaximumRetryAttempts": 0},
    )


def test_interactions_lambda_knows_the_worker(template):
    variables = wordbot_functions(template)["wordbot.handlers.interactions.handler"]["Environment"][
        "Variables"
    ]
    assert variables["WORKER_FUNCTION_NAME"] == {"Ref": logical_id_of(template, "worker")}


def test_interactions_lambda_may_start_the_worker_and_touch_single_rows_only(template):
    statements = statements_for(template, "interactions")
    resources = {}
    for statement in statements:
        action = statement["Action"]
        for one in [action] if isinstance(action, str) else action:
            resources[one] = json.dumps(statement["Resource"])
    table_actions = {
        "dynamodb:Query",
        "dynamodb:GetItem",
        "dynamodb:UpdateItem",
        "dynamodb:DeleteItem",
    }
    assert set(resources) == {"lambda:InvokeFunction"} | table_actions
    assert logical_id_of(template, "worker") in resources["lambda:InvokeFunction"]
    [table_id] = template.find_resources("AWS::DynamoDB::Table")
    for action in table_actions:  # no Scan, no PutItem, no BatchWriteItem
        assert table_id in resources[action]


def test_interactions_lambda_knows_the_table(template):
    variables = wordbot_functions(template)["wordbot.handlers.interactions.handler"]["Environment"][
        "Variables"
    ]
    [table_id] = template.find_resources("AWS::DynamoDB::Table")
    assert variables["TABLE_NAME"] == {"Ref": table_id}


def test_errors_go_to_an_email_topic(template):
    [subscription] = template.find_resources("AWS::SNS::Subscription").values()
    assert subscription["Properties"]["Protocol"] == "email"
    assert subscription["Properties"]["Endpoint"] == "deji@example.com"


def test_every_log_group_counts_its_error_lines(template):
    filters = [f["Properties"] for f in template.find_resources("AWS::Logs::MetricFilter").values()]
    assert len(filters) == len(wordbot_functions(template))
    for f in filters:
        assert f["FilterPattern"] == '{ $.level = "error" }'
        [transformation] = f["MetricTransformations"]
        assert transformation["MetricNamespace"] == "wordbot"
        assert transformation["MetricName"] == "ErrorLines"
        assert transformation["MetricValue"] == "1"


def test_one_alarm_adds_up_every_kind_of_error(template):
    [alarm] = [a["Properties"] for a in template.find_resources("AWS::CloudWatch::Alarm").values()]
    assert alarm["AlarmName"] == "wordbot-errors"
    assert alarm["Threshold"] == 1
    assert alarm["ComparisonOperator"] == "GreaterThanOrEqualToThreshold"
    assert alarm["EvaluationPeriods"] == 1
    assert alarm["TreatMissingData"] == "notBreaching"

    queries = {q["Id"]: q for q in alarm["Metrics"]}
    [expression] = [q["Expression"] for q in queries.values() if "Expression" in q]
    counted = {
        q["MetricStat"]["Metric"]["MetricName"] for q in queries.values() if "MetricStat" in q
    }
    assert counted == {"Errors", "ErrorLines"}
    errors = [q for q in queries.values() if "MetricStat" in q]
    assert len(errors) == len(wordbot_functions(template)) + 1  # each Lambda, and error lines
    for q in errors:
        assert f"FILL({q['Id']}, 0)" in expression
        assert q["MetricStat"]["Stat"] == "Sum"
        assert q["MetricStat"]["Period"] == 300


def test_the_alarm_emails_when_it_goes_off_and_when_it_clears(template):
    [alarm] = [a["Properties"] for a in template.find_resources("AWS::CloudWatch::Alarm").values()]
    [topic] = template.find_resources("AWS::SNS::Topic")
    assert alarm["AlarmActions"] == [{"Ref": topic}]
    assert alarm["OKActions"] == [{"Ref": topic}]
