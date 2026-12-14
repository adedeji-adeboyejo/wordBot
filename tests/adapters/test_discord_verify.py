"""Checking that a request really came from Discord."""

from nacl.signing import SigningKey

from wordbot.adapters.discord_verify import verify_request

KEY = SigningKey.generate()
PUBLIC_KEY = KEY.verify_key.encode().hex()
TIMESTAMP = "1765650000"
BODY = '{"type":1}'


def sign(timestamp: str, body: str, key: SigningKey = KEY) -> str:
    return key.sign((timestamp + body).encode()).signature.hex()


def test_a_correct_signature_passes():
    assert verify_request(PUBLIC_KEY, sign(TIMESTAMP, BODY), TIMESTAMP, BODY)


def test_bytes_and_text_bodies_both_work():
    assert verify_request(PUBLIC_KEY, sign(TIMESTAMP, BODY), TIMESTAMP, BODY.encode())


def test_a_changed_body_fails():
    assert not verify_request(PUBLIC_KEY, sign(TIMESTAMP, BODY), TIMESTAMP, '{"type":2}')


def test_a_changed_timestamp_fails():
    assert not verify_request(PUBLIC_KEY, sign(TIMESTAMP, BODY), "1765650001", BODY)


def test_a_signature_from_another_key_fails():
    other = SigningKey.generate()
    assert not verify_request(PUBLIC_KEY, sign(TIMESTAMP, BODY, other), TIMESTAMP, BODY)


def test_missing_or_malformed_headers_fail_instead_of_crashing():
    assert not verify_request(PUBLIC_KEY, None, TIMESTAMP, BODY)
    assert not verify_request(PUBLIC_KEY, sign(TIMESTAMP, BODY), None, BODY)
    assert not verify_request(PUBLIC_KEY, "not-hex", TIMESTAMP, BODY)
    assert not verify_request(PUBLIC_KEY, "ab" * 10, TIMESTAMP, BODY)  # wrong length
