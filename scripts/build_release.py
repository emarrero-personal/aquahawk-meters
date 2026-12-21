"""Build a manual-install archive containing only the integration and license."""

import argparse
import json
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components" / "aquahawk_meters"


def build(tag=None):
    """Require consistent versions before producing the distribution archive."""
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    version = manifest["version"]
    if project["project"]["version"] != version:
        raise ValueError("pyproject.toml and manifest.json versions must match")
    if tag is not None and tag != f"v{version}":
        raise ValueError(f"Release tag must be v{version}, got {tag!r}")

    output = ROOT / "dist" / "aquahawk_meters.zip"
    output.parent.mkdir(exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for path in sorted(INTEGRATION.rglob("*")):
            if path.is_file() and (
                path.suffix in {".py", ".json", ".png"}
                or path.name in {"LICENSE", "NOTICE.md"}
            ):
                archive.write(path, path.relative_to(ROOT))
        archive.write(ROOT / "LICENSE", "LICENSE")
        archive.write(ROOT / "NOTICE.md", "NOTICE.md")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Require this release tag to match the version")
    print(build(parser.parse_args().tag))
