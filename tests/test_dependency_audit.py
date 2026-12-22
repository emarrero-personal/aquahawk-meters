"""Ensure scoped exceptions never turn into blanket vulnerability ignores."""

import json
from datetime import date
from types import SimpleNamespace

import pytest

from scripts import audit_dependencies as audit

EXCEPTIONS = [
    {
        "scope": "test",
        "package": "orjson",
        "version": "3.11.9",
        "advisories": ["PYSEC-2026-4403"],
    }
]


def report(name="orjson", version="3.11.9", advisory="PYSEC-2026-4403"):
    return {
        "dependencies": [
            {
                "name": name,
                "version": version,
                "vulns": [{"id": advisory, "aliases": []}],
            }
        ]
    }


def test_reviewed_finding_is_accepted_only_in_test_scope():
    assert audit.check_report("test", report(), EXCEPTIONS)
    assert not audit.check_report("runtime", report(), EXCEPTIONS)
    bad_policy = [{**EXCEPTIONS[0], "scope": "runtime"}]
    assert not audit.check_report("runtime", report(), bad_policy)


@pytest.mark.parametrize(
    "finding",
    [
        report(name="another-package"),
        report(version="3.13.0"),
        report(advisory="NEW-ADVISORY"),
    ],
)
def test_unreviewed_findings_fail(finding):
    assert not audit.check_report("test", finding, EXCEPTIONS)


def test_matching_alias_is_accepted():
    finding = report(advisory="CVE-ALIAS")
    finding["dependencies"][0]["vulns"][0]["aliases"] = ["PYSEC-2026-4403"]
    assert audit.check_report("test", finding, EXCEPTIONS)


@pytest.fixture
def reviewed_pillow_policy(monkeypatch):
    class ReviewDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 22)

    monkeypatch.setattr(audit, "date", ReviewDate)
    return json.loads((audit.ROOT / ".github/audit-exceptions.json").read_text())[
        "exceptions"
    ]


@pytest.mark.parametrize("scope,version", [("runtime", "13.0.0"), ("test", "12.3.0")])
@pytest.mark.parametrize("advisory", ["CVE-2026-137940", "GHSA-rr9w-vmjp-9cg9"])
def test_reviewed_pillow_advisory_and_alias(
    scope, version, advisory, reviewed_pillow_policy
):
    assert audit.check_report(
        scope, report("pillow", version, advisory), reviewed_pillow_policy
    )


@pytest.mark.parametrize(
    "scope,name,version,advisory",
    [
        ("runtime", "pillow", "12.3.0", "CVE-2026-137940"),
        ("test", "pillow", "13.0.0", "CVE-2026-137940"),
        ("runtime", "pillow", "13.0.1", "CVE-2026-137940"),
        ("test", "pillow", "12.3.1", "CVE-2026-137940"),
        ("runtime", "another-package", "13.0.0", "CVE-2026-137940"),
        ("runtime", "pillow", "13.0.0", "NEW-ADVISORY"),
        ("test", "pillow", "12.3.0", "NEW-ADVISORY"),
        ("other-scope", "pillow", "13.0.0", "CVE-2026-137940"),
    ],
)
def test_pillow_exception_does_not_expand_scope(
    scope, name, version, advisory, reviewed_pillow_policy
):
    assert not audit.check_report(
        scope, report(name, version, advisory), reviewed_pillow_policy
    )


@pytest.mark.parametrize("scope,version", [("runtime", "13.0.0"), ("test", "12.3.0")])
@pytest.mark.parametrize("expires", ["2026-12-22", "2026-12-21", "invalid", 123])
def test_dated_pillow_exceptions_fail_closed(
    scope, version, expires, reviewed_pillow_policy
):
    for exception in reviewed_pillow_policy:
        if "CVE-2026-137940" in exception["advisories"]:
            exception["expires"] = expires
    assert not audit.check_report(
        scope, report("pillow", version, "CVE-2026-137940"), reviewed_pillow_policy
    )


def test_runtime_pillow_exception_requires_expiry(reviewed_pillow_policy):
    for exception in reviewed_pillow_policy:
        if exception["scope"] == "runtime":
            del exception["expires"]
    assert not audit.check_report(
        "runtime", report("pillow", "13.0.0", "CVE-2026-137940"), reviewed_pillow_policy
    )


def test_new_finding_alongside_accepted_finding_fails():
    finding = report()
    finding["dependencies"][0]["vulns"].append({"id": "NEW-ADVISORY"})
    assert not audit.check_report("test", finding, EXCEPTIONS)


def test_skipped_and_empty_reports_fail():
    finding = report()
    finding["dependencies"][0]["skip_reason"] = "Not available from PyPI"
    assert not audit.check_report("test", finding, EXCEPTIONS)
    assert not audit.check_report("test", {"dependencies": []}, EXCEPTIONS)


@pytest.mark.parametrize(
    "status,output",
    [
        (2, ""),
        (1, "resolver failed"),
        (0, "{}"),
        (0, '{"dependencies": []}'),
        (1, '{"dependencies": [{"name": "demo", "version": "1", "vulns": []}]}'),
    ],
)
def test_audit_errors_fail_closed(tmp_path, monkeypatch, status, output):
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github/audit-exceptions.json").write_text(
        json.dumps({"exceptions": []})
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "requirements", lambda scope: ["demo==1"])
    monkeypatch.setattr(
        audit.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=status,
            stdout=output,
            stderr="audit error",
        ),
    )
    assert audit.main() == 1
    assert (tmp_path / "dist/dependency-audit-runtime.json").read_text() == output
