from datetime import UTC, datetime, timedelta

from wordbot.core.snowflakes import created_at, snowflake_at


def test_reads_the_time_from_a_real_message_id():
    # The fixture message 2026-12-01_1099 was posted at 06:43:25.812 UTC
    assert created_at("1577213517625561099") == datetime(2026, 12, 1, 6, 43, 25, 812000, UTC)


def test_an_id_made_at_a_moment_reads_back_as_that_moment():
    moment = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    assert created_at(snowflake_at(moment)) == moment


def test_later_moments_make_bigger_ids():
    now = datetime(2026, 12, 15, tzinfo=UTC)
    assert snowflake_at(now - timedelta(days=3)) < snowflake_at(now)
