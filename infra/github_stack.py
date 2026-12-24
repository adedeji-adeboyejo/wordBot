"""WordbotGithub: lets GitHub Actions deploy wordbot, with no AWS keys stored anywhere.

GitHub signs each workflow run with a short-lived OIDC token that says which repo and
branch it came from. AWS trusts those tokens through an OIDC provider, and lets them
assume one role, only when the token says it came from this repo's main branch.

The role can do one thing: assume the roles `cdk bootstrap` created (cdk-hnb659fds-*),
which are what `cdk deploy` uses anyway. So GitHub can deploy, and nothing else.

Deploy this stack once from your laptop; the pipeline never deploys it, so it can't
change its own access:

    cd infra
    cdk deploy WordbotGithub -c github_repo=your-name/wordBot
"""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk import aws_iam as iam
from constructs import Construct

GITHUB_ISSUER = "token.actions.githubusercontent.com"
AUDIENCE = "sts.amazonaws.com"  # what configure-aws-credentials asks GitHub to put in the token
BOOTSTRAP_QUALIFIER = "hnb659fds"  # cdk bootstrap's default qualifier


class GithubDeployStack(cdk.Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        github_repo: str,
        branch: str = "main",
        oidc_provider_arn: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)
        if github_repo.count("/") != 1 or " " in github_repo:
            raise ValueError(f"github_repo should look like owner/repo, not {github_repo!r}")

        # An account can have only one OIDC provider per URL. If GitHub's is already
        # there (from another project), pass its ARN to use it instead of creating one.
        if oidc_provider_arn is None:
            provider = iam.CfnOIDCProvider(
                self,
                "GithubOidc",
                url=f"https://{GITHUB_ISSUER}",
                client_id_list=[AUDIENCE],
            )
            oidc_provider_arn = provider.attr_arn

        role = iam.Role(
            self,
            "DeployRole",
            description=f"GitHub Actions deploys wordbot from {github_repo}@{branch}",
            assumed_by=iam.WebIdentityPrincipal(
                oidc_provider_arn,
                conditions={
                    "StringEquals": {
                        f"{GITHUB_ISSUER}:aud": AUDIENCE,
                        f"{GITHUB_ISSUER}:sub": f"repo:{github_repo}:ref:refs/heads/{branch}",
                    }
                },
            ),
            max_session_duration=cdk.Duration.hours(1),
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="AssumeCdkBootstrapRoles",
                actions=["sts:AssumeRole"],
                resources=[
                    f"arn:{self.partition}:iam::{self.account}:role/"
                    f"cdk-{BOOTSTRAP_QUALIFIER}-*-{self.account}-{self.region}"
                ],
            )
        )

        cdk.CfnOutput(
            self,
            "DeployRoleArn",
            value=role.role_arn,
            description="Set as the GitHub repository variable AWS_DEPLOY_ROLE_ARN",
        )
