"""Check that downloadable installs are complete and versions cannot drift."""

import json
import shutil
from zipfile import ZipFile

import pytest

from scripts import build_release


@pytest.fixture
def release_tree(tmp_path, monkeypatch):
    original = build_release.ROOT
    integration = tmp_path / "custom_components/aquahawk_meters"
    shutil.copytree(original / "custom_components/aquahawk_meters", integration)
    for name in ("LICENSE", "NOTICE.md", "pyproject.toml"):
        shutil.copyfile(original / name, tmp_path / name)
    monkeypatch.setattr(build_release, "ROOT", tmp_path)
    monkeypatch.setattr(build_release, "INTEGRATION", integration)
    return tmp_path


def test_install_archive_contains_bundled_runtime_and_licenses(release_tree):
    (release_tree / "custom_components/aquahawk_meters/local.pyc").write_bytes(b"cache")
    with ZipFile(build_release.build()) as archive:
        files = set(archive.namelist())
        required = {
            "__init__.py",
            "config_flow.py",
            "coordinator.py",
            "sensor.py",
            "manifest.json",
            "strings.json",
            "translations/en.json",
            "aquahawk_client/client.py",
            "aquahawk_client/types.py",
            "brand/icon.png",
            "brand/icon@2x.png",
            "LICENSE",
            "NOTICE.md",
        }
        assert {
            f"custom_components/aquahawk_meters/{name}" for name in required
        } <= files
        assert {"LICENSE", "NOTICE.md"} <= files
        assert all(
            name in {"LICENSE", "NOTICE.md"}
            or name.startswith("custom_components/aquahawk_meters/")
            for name in files
        )
        assert not any(name.endswith(".pyc") for name in files)
        assert archive.read("LICENSE") == archive.read(
            "custom_components/aquahawk_meters/LICENSE"
        )
        assert archive.read("NOTICE.md") == archive.read(
            "custom_components/aquahawk_meters/NOTICE.md"
        )


def test_wrong_tag_cannot_create_release(release_tree):
    with pytest.raises(ValueError, match="Release tag must be"):
        build_release.build(tag="v99.0.0")
    assert not (release_tree / "dist").exists()


def test_mismatched_versions_cannot_create_release(release_tree):
    manifest = release_tree / "custom_components/aquahawk_meters/manifest.json"
    data = json.loads(manifest.read_text())
    data["version"] = "99.0.0"
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="versions must match"):
        build_release.build()
    assert not (release_tree / "dist").exists()
