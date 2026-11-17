from pdf_extract_ingest_gmail.auth import parse_authentication_results
from pdf_extract_ingest_gmail.config import AuthPolicy
from pdf_extract_ingest_gmail.models import AuthResults, AuthStatus


def test_parses_all_three_methods() -> None:
    header = (
        "mx.google.com; spf=pass smtp.mailfrom=acme.com; "
        "dkim=pass header.i=@acme.com; dmarc=pass (p=REJECT) header.from=acme.com"
    )
    auth = parse_authentication_results([header])
    assert auth.spf is AuthStatus.PASS
    assert auth.dkim is AuthStatus.PASS
    assert auth.dmarc is AuthStatus.PASS
    assert auth.raw == (header,)


def test_parses_failures_and_softfail() -> None:
    auth = parse_authentication_results(["x; spf=softfail; dkim=fail; dmarc=fail"])
    assert auth.spf is AuthStatus.SOFTFAIL
    assert auth.dkim is AuthStatus.FAIL
    assert auth.dmarc is AuthStatus.FAIL


def test_missing_methods_default_to_none() -> None:
    auth = parse_authentication_results(["mx.google.com; spf=pass"])
    assert auth.spf is AuthStatus.PASS
    assert auth.dkim is AuthStatus.NONE
    assert auth.dmarc is AuthStatus.NONE


def test_no_headers_is_all_none() -> None:
    auth = parse_authentication_results([])
    assert (auth.spf, auth.dkim, auth.dmarc) == (
        AuthStatus.NONE,
        AuthStatus.NONE,
        AuthStatus.NONE,
    )


def test_first_header_wins_per_method() -> None:
    # Several Authentication-Results headers (one per hop); the first seen wins per method.
    auth = parse_authentication_results(
        ["boundary-mta; dkim=pass", "internal-mta; dkim=fail; spf=pass"]
    )
    assert auth.dkim is AuthStatus.PASS
    assert auth.spf is AuthStatus.PASS


def test_unknown_token_maps_to_unknown() -> None:
    auth = parse_authentication_results(["x; dmarc=bestguess"])
    assert auth.dmarc is AuthStatus.UNKNOWN


def test_case_and_spacing_tolerant() -> None:
    auth = parse_authentication_results(["x; SPF = Pass ; DKIM=PASS"])
    assert auth.spf is AuthStatus.PASS
    assert auth.dkim is AuthStatus.PASS


def _auth(spf: AuthStatus, dkim: AuthStatus, dmarc: AuthStatus) -> AuthResults:
    return parse_authentication_results(
        [f"x; spf={spf.value}; dkim={dkim.value}; dmarc={dmarc.value}"]
    )


def test_default_policy_accepts_dmarc_plus_one() -> None:
    policy = AuthPolicy()
    passed, reason = policy.evaluate(_auth(AuthStatus.PASS, AuthStatus.FAIL, AuthStatus.PASS))
    assert passed is True
    assert reason == "auth ok"


def test_default_policy_rejects_dmarc_fail() -> None:
    policy = AuthPolicy()
    passed, reason = policy.evaluate(_auth(AuthStatus.PASS, AuthStatus.PASS, AuthStatus.FAIL))
    assert passed is False
    assert "dmarc=fail" in reason


def test_default_policy_rejects_when_neither_spf_nor_dkim_pass() -> None:
    policy = AuthPolicy()
    passed, reason = policy.evaluate(_auth(AuthStatus.FAIL, AuthStatus.FAIL, AuthStatus.PASS))
    assert passed is False
    assert "neither spf nor dkim" in reason


def test_strict_policy_requires_each() -> None:
    policy = AuthPolicy(require_spf_pass=True, require_dkim_pass=True)
    passed, reason = policy.evaluate(_auth(AuthStatus.FAIL, AuthStatus.PASS, AuthStatus.PASS))
    assert passed is False
    assert "spf=fail" in reason


def test_relaxed_policy_accepts_anything() -> None:
    policy = AuthPolicy(require_dmarc_pass=False, require_spf_or_dkim=False)
    passed, _ = policy.evaluate(_auth(AuthStatus.NONE, AuthStatus.NONE, AuthStatus.NONE))
    assert passed is True
