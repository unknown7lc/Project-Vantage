from app.tick_auth import MAX_SKEW_SECONDS, sign, verify

SECRET = "unit-test-secret"
BODY = b'{"scheduled_for": "2026-11-23T10:00:00+05:30"}'
NOW = 1_800_000_000


def good(ts=NOW, body=BODY, secret=SECRET):
    return str(ts), sign(secret, ts, body)


def test_a_correct_signature_is_accepted():
    ts, sig = good()
    assert verify(SECRET, ts, sig, BODY, now=NOW)


def test_wrong_secret_tampered_body_or_signature_are_rejected():
    ts, sig = good()
    assert not verify("other-secret", ts, sig, BODY, now=NOW)
    assert not verify(SECRET, ts, sig, BODY + b" ", now=NOW)
    assert not verify(SECRET, ts, sig[:-1] + "0", BODY, now=NOW)
    assert not verify(SECRET, ts, "not hex \u00e9", BODY, now=NOW)


def test_stale_or_future_timestamps_are_rejected():
    ts, sig = good(ts=NOW - MAX_SKEW_SECONDS - 1)
    assert not verify(SECRET, ts, sig, BODY, now=NOW)
    ts, sig = good(ts=NOW + MAX_SKEW_SECONDS + 1)
    assert not verify(SECRET, ts, sig, BODY, now=NOW)
    ts, sig = good(ts=NOW - MAX_SKEW_SECONDS)
    assert verify(SECRET, ts, sig, BODY, now=NOW)


def test_missing_pieces_fail_closed():
    ts, sig = good()
    assert not verify(None, ts, sig, BODY, now=NOW)
    assert not verify("", ts, sig, BODY, now=NOW)
    assert not verify(SECRET, None, sig, BODY, now=NOW)
    assert not verify(SECRET, ts, None, BODY, now=NOW)
    assert not verify(SECRET, "abc", sig, BODY, now=NOW)