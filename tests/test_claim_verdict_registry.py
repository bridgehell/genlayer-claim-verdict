"""Unit tests for ClaimVerdictRegistry logic (plain CPython, genlayer stub)."""

import importlib.util
import json
import pathlib
import sys
import types


class _Msg:
    sender_address = "0x" + "11" * 20
    value = 0


class _GL:
    message = _Msg()
    message_raw = {"datetime": "2026-12-18T10:00:00Z"}

    class Contract:
        pass

    class public:
        class write:
            def __init__(self, fn=None):
                self.fn = fn

            def __call__(self, *a, **k):
                return self.fn(*a, **k)

            def __get__(self, obj, objtype=None):
                if obj is None:
                    return self
                fn = self.fn
                return lambda *a, **k: fn(obj, *a, **k)

            @staticmethod
            def payable(fn):
                return fn

        @staticmethod
        def view(fn):
            return fn

    class nondet:
        pages = {}
        reply = {}

        class web:
            @staticmethod
            def render(url, mode="text"):
                return _GL.nondet.pages.get(url, "")

        @staticmethod
        def exec_prompt(prompt, response_format=None):
            return _GL.nondet.reply

    class eq_principle:
        @staticmethod
        def strict_eq(fn):
            return fn()


stub = types.ModuleType("genlayer")
stub.gl = _GL
stub.TreeMap = dict
stub.u256 = int
stub.Address = str
stub.__all__ = ["gl", "TreeMap", "u256", "Address"]
sys.modules["genlayer"] = stub

spec = importlib.util.spec_from_file_location(
    "registry",
    pathlib.Path(__file__).parent.parent / "contracts" / "claim_verdict_registry.py",
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

CLAIM = "Bitcoin's total supply is capped at 21 million coins."
SOURCES = json.dumps(
    ["https://en.wikipedia.org/wiki/Bitcoin", "https://bitcoin.org/en/faq"]
)


def fresh():
    c = mod.ClaimVerdictRegistry.__new__(mod.ClaimVerdictRegistry)
    c.claims = {}
    c.claim_fingerprints = {}
    c.claim_count = 0
    c.verified_count = 0
    c.refuted_count = 0
    _GL.message.sender_address = "0x" + "11" * 20
    _GL.nondet.pages = {
        "https://en.wikipedia.org/wiki/Bitcoin": "supply capped at 21 million",
        "https://bitcoin.org/en/faq": "only 21 million bitcoins will exist",
    }
    return c


def expect_fail(fn):
    try:
        fn()
    except Exception:
        return
    raise AssertionError("expected failure")


def test_unanimous_support_verifies_and_is_terminal():
    c = fresh()
    cid = c.register_claim(CLAIM, SOURCES)
    _GL.nondet.reply = {
        "verdict": "SUPPORTED", "agreement": "ALL",
        "sources_relevant": True, "confidence": "HIGH",
        "reason_code": "SOURCES_AGREE",
    }
    out = json.loads(c.resolve(cid))
    assert out["status"] == "VERIFIED" and out["final"] is True
    assert c.verified_count == 1
    expect_fail(lambda: c.resolve(cid))
    expect_fail(lambda: c.appeal(cid, "https://example.com/x", "again"))


def test_partial_agreement_is_disputed_not_verified():
    c = fresh()
    cid = c.register_claim(CLAIM, SOURCES)
    _GL.nondet.reply = {
        "verdict": "SUPPORTED", "agreement": "SOME",
        "sources_relevant": True, "confidence": "HIGH",
        "reason_code": "SOURCES_CONFLICT",
    }
    out = json.loads(c.resolve(cid))
    assert out["status"] == "DISPUTED" and out["final"] is False
    assert c.verified_count == 0


def test_appeal_once_with_new_hostname_then_final():
    c = fresh()
    cid = c.register_claim(CLAIM, SOURCES)
    _GL.nondet.reply = {
        "verdict": "MIXED", "agreement": "SOME",
        "sources_relevant": True, "confidence": "MEDIUM",
        "reason_code": "SOURCES_CONFLICT",
    }
    assert json.loads(c.resolve(cid))["status"] == "DISPUTED"
    # appeal source must be a new hostname
    expect_fail(lambda: c.appeal(cid, "https://bitcoin.org/other", "dup host"))
    c.appeal(cid, "https://www.investopedia.com/terms/b/bitcoin.asp", "third source")
    expect_fail(lambda: c.appeal(cid, "https://example.com/y", "second appeal"))
    _GL.nondet.reply = {
        "verdict": "REFUTED", "agreement": "ALL",
        "sources_relevant": True, "confidence": "HIGH",
        "reason_code": "SOURCES_AGREE",
    }
    out = json.loads(c.resolve(cid))
    assert out["status"] == "REFUTED" and out["final"] is True
    assert c.refuted_count == 1
    expect_fail(lambda: c.appeal(cid, "https://example.com/z", "too late"))


def test_garbage_reply_degrades_to_unverified():
    verdict = mod._normalise_verdict("totally true trust me")
    assert verdict["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert mod._status_for(verdict) == "UNVERIFIED"
    c = fresh()
    cid = c.register_claim(CLAIM, SOURCES)
    _GL.nondet.reply = {"verdict": "SUPPORTED", "agreement": "ALL",
                        "sources_relevant": True, "confidence": "LOW",
                        "reason_code": "SOURCES_AGREE"}
    # low confidence can never verify
    assert json.loads(c.resolve(cid))["status"] == "UNVERIFIED"


def test_validation_and_anti_replay():
    c = fresh()
    expect_fail(lambda: c.register_claim("too short", SOURCES))
    expect_fail(lambda: c.register_claim(CLAIM, json.dumps(["https://a.com/x"])))
    expect_fail(lambda: c.register_claim(
        CLAIM, json.dumps(["https://a.com/x", "https://www.a.com/y"])))
    expect_fail(lambda: c.register_claim(
        CLAIM, json.dumps(["http://a.com/x", "https://b.com/y"])))
    expect_fail(lambda: c.register_claim(CLAIM, "not json"))
    c.register_claim(CLAIM, SOURCES)
    # same claim, different casing/spacing -> duplicate fingerprint
    expect_fail(lambda: c.register_claim(
        "  bitcoin's total supply is capped at 21 million coins. ", SOURCES))
    expect_fail(lambda: c.resolve("99"))


def test_appeal_same_hostname_with_default_port_rejected():
    # Regression (Portal review 19 Dec): appeal used to accept an existing
    # source URL with :443 appended, consuming the single appeal without a
    # new hostname. Normalised hostnames must compare equal.
    assert mod._hostname("https://en.wikipedia.org:443/wiki/Bitcoin") == "en.wikipedia.org"
    assert mod._hostname("https://WWW.Bitcoin.ORG.:8443/en/faq") == "bitcoin.org"
    c = fresh()
    cid = c.register_claim(CLAIM, SOURCES)
    _GL.nondet.reply = {
        "verdict": "MIXED", "agreement": "SOME",
        "sources_relevant": True, "confidence": "MEDIUM",
        "reason_code": "SOURCES_CONFLICT",
    }
    assert json.loads(c.resolve(cid))["status"] == "DISPUTED"
    for sneaky in (
        "https://en.wikipedia.org:443/wiki/Bitcoin",
        "https://bitcoin.org:443/en/faq",
        "https://www.bitcoin.org:8443/other",
        "https://EN.WIKIPEDIA.ORG./wiki/Bitcoin",
    ):
        expect_fail(lambda u=sneaky: c.appeal(cid, u, "same host, decorated"))
    # rejected attempts must not consume the appeal or change status
    record = json.loads(c.get_claim(cid))
    assert record["status"] == "DISPUTED" and record["appealed"] is False
    # a genuinely new hostname (even with an explicit port) is accepted
    c.appeal(cid, "https://www.investopedia.com:443/terms/b/bitcoin.asp", "new host")
    record = json.loads(c.get_claim(cid))
    assert record["status"] == "APPEALED" and record["appealed"] is True
    # registration applies the same normalisation between initial sources
    c2 = fresh()
    expect_fail(lambda: c2.register_claim(
        CLAIM, json.dumps(["https://a.com/x", "https://a.com:443/y"])))
    expect_fail(lambda: c2.register_claim(
        CLAIM, json.dumps(["https://user@a.com/x", "https://b.com/y"])))
    expect_fail(lambda: c2.register_claim(
        CLAIM, json.dumps(["https://a.com:99999/x", "https://b.com/y"])))


def test_now_unix():
    c = fresh()
    _GL.message_raw = {"datetime": "2026-12-18T10:00:00Z"}
    assert c._now_unix() == 1797588000


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all tests passed")
