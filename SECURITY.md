# Security and dependency maintenance

Keep Home Assistant and this integration updated. Home Assistant manages its own
dependency versions; this repository's test configuration does not update an
installed server. Do not install dependency overrides into a production Home
Assistant environment to match the development tests.

## Dependency scanning

CI runs `pip-audit --strict` on pushes, pull requests, weekly scheduled runs,
manual runs, and release validation. It resolves two dependency graphs directly
from `pyproject.toml`, the integration manifest, and `requirements-security.txt`:

- **Runtime and development:** integration dependencies, build requirements,
  development tools, and the scanner itself. Only the exact, dated exception
  below applies; runtime/development exceptions require an enforced expiry.
- **Test fixture:** integration dependencies, the Home Assistant test plugin,
  build requirements, and the scanner. Only the exact exceptions below apply.

Transitive dependencies are included. Resolution errors, skipped packages,
malformed reports, and all unreviewed vulnerabilities fail the check. Full JSON
reports remain available as workflow artifacts, including excepted findings.
Dependabot checks Python requirements and GitHub Actions weekly and opens update
pull requests. Dependency updates require review and validation before merging.

To scan locally in a Python 3.14 virtual environment:

```sh
python -m pip install -r requirements-security.txt
python scripts/audit_dependencies.py
```

The scanner needs network access to package indexes and advisory data. Reports
are written to `dist/dependency-audit-runtime.json` and
`dist/dependency-audit-test.json`.

## Temporary test-fixture exceptions

Reviewed December 21, 2026. The latest available
`pytest-homeassistant-custom-component==0.13.375` requires
`homeassistant==2026.10.4`, which pins `orjson==3.11.9` and `Pillow==12.3.0`.
Upgrading those pins violates the fixture's dependency requirements. The fixture
also imports private HA helpers removed in newer Home Assistant versions.

The December 21 review temporarily accepted 45 reported findings for those two exact
versions **only in the test dependency graph**. The complete advisory list,
reason, review date, and removal condition are recorded in
[audit-exceptions.json](.github/audit-exceptions.json):

- `orjson==3.11.9`: `PYSEC-2026-4403`, `PYSEC-2026-4405`, and `PYSEC-2026-4406`.
  The audit currently reports no fixed versions for these findings.
- `Pillow==12.3.0`: 42 reported findings listed explicitly in the exception file.
  The reported fix is Pillow 13.0.0. Development tooling is audited separately
  and is free to resolve the fixed version.

These exceptions acknowledge unresolved findings; they do not fix the affected
packages or apply to deployed Home Assistant instances. They are not a clean
bill of health for Home Assistant 2026.10.4. Use a maintained Home Assistant
release with its supported dependency updates in production.

Review these exceptions on every test-fixture upgrade. Remove each exception
when a compatible fixture permits a dependency version addressing its findings.
New advisories, different package versions, and findings outside an exception's
scope still fail, even if other findings are excepted. Matching advisory aliases are
supported, as advisory services can use different identifiers for the same issue.

## Temporary Pillow ImageMath exception

Reviewed December 22, 2026; **expires January 5, 2027** (the audit fails on or
after that date). The exception covers only `CVE-2026-137940`, also identified
as `GHSA-rr9w-vmjp-9cg9`, for these exact combinations:

- Runtime/development graph: `pillow==13.0.0`, included through the `dev` extra
  for `scripts/generate_brand.py`. The integration does not import Pillow. The
  script resizes checked-in PNG artwork with `Image` and `ImageOps`; it does not
  use `ImageMath` or process untrusted images.
- Test graph: `pillow==12.3.0`, pinned by the existing Home Assistant fixture.
  Integration tests do not invoke `ImageMath` or process untrusted images
  through it.

The [upstream advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
describes a crash in ImageMath integer division/modulo and lists no patched
release at review time. This accepts the dependency finding temporarily based
on the reviewed usage; it does not fix Pillow or assess deployed Home Assistant.
Both versions and scopes have separate entries in
[audit-exceptions.json](.github/audit-exceptions.json). Other Pillow advisories
and versions remain blocked unless separately reviewed.

Remove each exception when a compatible patched release becomes available or
the dependency is removed/replaced. Re-review before expiry, and immediately
if ImageMath or untrusted-image processing is introduced. Keep the full audit
findings in workflow artifacts.

## Reporting issues

Report dependency-scan failures with the workflow link and package/advisory IDs.
Do not include passwords, account numbers, tokens, or unredacted utility data in
public issues. Report sensitive security issues privately to the maintainer.
