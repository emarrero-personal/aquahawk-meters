"""Audit declared runtime, test, development, build, and scanner dependencies."""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def requirements(scope):
    """Read the source manifests so the audit cannot drift from their requirements."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    integration = json.loads(
        (ROOT / "custom_components/aquahawk_meters/manifest.json").read_text()
    )
    dependencies = set(project["project"]["dependencies"])
    dependencies.update(project["build-system"]["requires"])
    dependencies.update(integration["requirements"])
    group = "test" if scope == "test" else "dev"
    dependencies.update(project["project"]["optional-dependencies"][group])
    dependencies.update(
        line.strip()
        for line in (ROOT / "requirements-security.txt").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    return sorted(dependencies)


def exception_is_current(exception):
    """Expire dated reviews; runtime/development reviews must have an expiry."""
    expires = exception.get("expires")
    if expires is None:
        return exception.get("scope") == "test"
    try:
        return date.today() < date.fromisoformat(expires)
    except (TypeError, ValueError):
        return False


def is_excepted(scope, dependency, vulnerability, exceptions):
    """Match only reviewed advisory IDs for an exact package, version, and scope."""
    if scope not in {"runtime", "test"}:
        return False
    identifiers = {vulnerability["id"], *vulnerability.get("aliases", [])}
    return any(
        exception["scope"] == scope
        and exception_is_current(exception)
        and exception["package"] == dependency["name"].lower().replace("_", "-")
        and exception["version"] == dependency["version"]
        and identifiers.intersection(exception["advisories"])
        for exception in exceptions
    )


def check_report(scope, report, exceptions):
    """Reject skipped packages and every finding outside the explicit exceptions."""
    dependencies = report["dependencies"]
    if not dependencies:
        return False
    passed = True
    for dependency in dependencies:
        if dependency.get("skip_reason"):
            print(f"Blocked skipped package: {dependency['name']}", flush=True)
            passed = False
        for vulnerability in dependency["vulns"]:
            if is_excepted(scope, dependency, vulnerability, exceptions):
                print(
                    f"Temporary {scope} exception: {dependency['name']} "
                    f"{dependency['version']} {vulnerability['id']}",
                    flush=True,
                )
            else:
                print(
                    f"Blocked finding: {dependency['name']} "
                    f"{dependency['version']} {vulnerability['id']}",
                    flush=True,
                )
                passed = False
    return passed


def main():
    """Audit both dependency graphs with narrowly scoped reviewed exceptions."""
    exceptions = json.loads((ROOT / ".github/audit-exceptions.json").read_text())[
        "exceptions"
    ]
    cache = Path(os.environ.get("PIP_AUDIT_CACHE_DIR", ROOT / ".audit-cache"))
    cache.mkdir(parents=True, exist_ok=True)
    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    failed = False
    with tempfile.TemporaryDirectory(prefix="aquahawk-audit-") as directory:
        path = Path(directory) / "requirements.txt"
        for scope in ("runtime", "test"):
            path.write_text("\n".join(requirements(scope)) + "\n")
            print(f"Auditing {scope} dependency graph", flush=True)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip_audit",
                    "--strict",
                    "--format=json",
                    "--cache-dir",
                    str(cache),
                    "-r",
                    str(path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            print(result.stderr, end="", file=sys.stderr, flush=True)
            (output / f"dependency-audit-{scope}.json").write_text(result.stdout)
            if result.returncode not in (0, 1):
                failed = True
                continue
            try:
                report = json.loads(result.stdout)
                print(f"Checked {len(report['dependencies'])} packages", flush=True)
                has_findings = any(d["vulns"] for d in report["dependencies"])
                if (result.returncode == 1 and not has_findings) or not check_report(
                    scope, report, exceptions
                ):
                    failed = True
            except (ValueError, KeyError, TypeError):
                failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
