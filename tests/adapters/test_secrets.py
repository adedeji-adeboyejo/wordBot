"""The bot token from Parameter Store (faked by moto)."""

import boto3
import pytest

from wordbot.adapters import secrets


@pytest.fixture(autouse=True)
def fresh_cache():
    secrets.bot_token.cache_clear()
    yield
    secrets.bot_token.cache_clear()


def put(value):
    boto3.client("ssm").put_parameter(
        Name="/wordbot/discord-bot-token", Value=value, Type="SecureString", Overwrite=True
    )


def test_reads_the_secure_string(aws):
    put("the-token")
    assert secrets.bot_token() == "the-token"


def test_reads_it_once_until_the_cache_is_cleared(aws):
    put("old")
    assert secrets.bot_token() == "old"
    put("new")
    assert secrets.bot_token() == "old"  # same cold start
    secrets.bot_token.cache_clear()
    assert secrets.bot_token() == "new"


def test_the_parameter_name_comes_from_the_environment(aws, monkeypatch):
    boto3.client("ssm").put_parameter(Name="/other/name", Value="x", Type="SecureString")
    monkeypatch.setenv("TOKEN_PARAMETER", "/other/name")
    assert secrets.bot_token() == "x"
