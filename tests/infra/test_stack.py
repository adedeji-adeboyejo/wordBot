"""The CDK stack builds the template we expect. Needs the infra extra: pip install -e ".[infra]".

Bundling (pip downloading the Lambda's packages) is switched off here, so these tests
check the template quickly and offline; `cdk synth` in infra/ does the real build.
"""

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
    stack = WordbotStack(app, "Test", public_key="ab" * 32)
    return Template.from_stack(stack)


def test_one_lambda_on_python_314_arm(template):
    template.resource_count_is("AWS::Lambda::Function", 1)
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Runtime": "python3.14",
            "Architectures": ["arm64"],
            "Handler": "wordbot.handlers.interactions.handler",
            "Timeout": 5,
            "Environment": {"Variables": {"DISCORD_PUBLIC_KEY": "ab" * 32}},
        },
    )


def test_only_post_interactions_is_routed(template):
    template.resource_count_is("AWS::ApiGatewayV2::Route", 1)
    template.has_resource_properties("AWS::ApiGatewayV2::Route", {"RouteKey": "POST /interactions"})


def test_requests_are_throttled(template):
    template.has_resource_properties(
        "AWS::ApiGatewayV2::Stage",
        {"DefaultRouteSettings": {"ThrottlingRateLimit": 10, "ThrottlingBurstLimit": 20}},
    )


def test_logs_are_kept_two_weeks(template):
    template.has_resource_properties("AWS::Logs::LogGroup", {"RetentionInDays": 14})


def test_the_endpoint_url_and_log_group_are_printed_after_deploy(template):
    template.has_output("InteractionsEndpointUrl", {"Value": Match.any_value()})
    template.has_output("LogGroupName", {"Value": Match.any_value()})
