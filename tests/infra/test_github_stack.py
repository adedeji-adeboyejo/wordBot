"""WordbotGithub: GitHub may deploy from this repo's main branch, and do nothing else.

Needs the infra extra: pip install -e ".[infra]".
"""

import sys
from pathlib import Path

import pytest

cdk = pytest.importorskip("aws_cdk")
from aws_cdk.assertions import Template  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "infra"))
from github_stack import GithubDeployStack  # noqa: E402

REPO = "deji/wordBot"
ENV = cdk.Environment(account="123456789012", region="ca-central-1")


def make(**kwargs) -> Template:
    stack = GithubDeployStack(cdk.App(), "Test", github_repo=REPO, env=ENV, **kwargs)
    return Template.from_stack(stack)


@pytest.fixture(scope="module")
def template() -> Template:
    return make()


def only(template: Template, kind: str) -> dict:
    [resource] = template.find_resources(kind).values()
    return resource["Properties"]


def test_it_creates_githubs_oidc_provider(template):
    provider = only(template, "AWS::IAM::OIDCProvider")
    assert provider["Url"] == "https://token.actions.githubusercontent.com"
    assert provider["ClientIdList"] == ["sts.amazonaws.com"]


def test_the_role_trusts_only_this_repos_main_branch(template):
    [statement] = only(template, "AWS::IAM::Role")["AssumeRolePolicyDocument"]["Statement"]
    assert statement["Action"] == "sts:AssumeRoleWithWebIdentity"
    assert statement["Condition"] == {
        "StringEquals": {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            "token.actions.githubusercontent.com:sub": f"repo:{REPO}:ref:refs/heads/main",
        }
    }


def test_the_role_can_only_assume_cdks_bootstrap_roles(template):
    [statement] = only(template, "AWS::IAM::Policy")["PolicyDocument"]["Statement"]
    assert statement["Effect"] == "Allow"
    assert statement["Action"] == "sts:AssumeRole"
    resource = statement["Resource"]["Fn::Join"][1]
    assert resource[2:] == [":iam::123456789012:role/cdk-hnb659fds-*-123456789012-ca-central-1"]
    assert not template.find_resources("AWS::IAM::ManagedPolicy")
    assert "ManagedPolicyArns" not in only(template, "AWS::IAM::Role")


def test_it_outputs_the_role_arn(template):
    assert "DeployRoleArn" in template.find_outputs("*")


def test_an_existing_provider_is_used_instead_of_a_new_one():
    arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
    template = make(oidc_provider_arn=arn)
    assert not template.find_resources("AWS::IAM::OIDCProvider")
    [statement] = only(template, "AWS::IAM::Role")["AssumeRolePolicyDocument"]["Statement"]
    assert statement["Principal"] == {"Federated": arn}


@pytest.mark.parametrize("repo", ["wordBot", "deji/wordBot/extra", "deji /wordBot"])
def test_a_repo_that_isnt_owner_slash_name_is_refused(repo):
    with pytest.raises(ValueError, match="owner/repo"):
        GithubDeployStack(cdk.App(), "Test", github_repo=repo, env=ENV)
