# Marketplace validation and releases

## Distribution

This repository contains one integration, `custom_components/aquahawk_meters`. All
runtime code, the bundled client, translations, and brand assets live there.
The integration domain and directory name are `aquahawk_meters`, separate from
the original `aquahawk` integration. This gives the fork its own identity and
brand lookup. Existing `aquahawk` entries are not migrated automatically; follow
the [transition instructions](../README.md#moving-from-the-old-aquahawk-domain).

The display name is **AquaHawk Meters**. The repository manifest, `hacs.json`,
uses the standard subdirectory layout and requires Home Assistant 2026.10.4,
the version supplied by the pinned runtime test environment. It does not enable
ZIP-only downloads, so installations can use the default branch before a release
exists. This minimum is a supported baseline, not a claim that earlier versions
cannot work.

Marketplace requires a public GitHub repository with a description, topics,
issues, a README, and an appropriate license. Repository visibility is a
separate publication decision; local preparation does not make it public.
Custom repository installation does not require acceptance into the default
catalog. Do not describe this project as a default catalog integration until
it has been accepted.

## Validation

The CI workflow runs the combined client/integration suite, Ruff, a wheel build,
Home Assistant's official hassfest validator, and the Marketplace repository
validator (`hacs/action`). The repository validator checks the GitHub repository
and therefore requires the changes to be pushed. It must pass without ignored
checks before release.

CI also audits the full runtime, development, and test dependency chains. Its
temporary test-fixture exceptions and removal conditions are documented in
[SECURITY.md](../SECURITY.md). The runtime/development audit has no exceptions.

```sh
python -m pip install -e '.[test,dev]'
python -m pytest -q
ruff check custom_components tests scripts
ruff format --check custom_components tests scripts
python scripts/build_release.py
```

To run hassfest locally with Docker (or replace `docker` with `podman`):

```sh
docker run --rm -v "$PWD:/github/workspace:ro" ghcr.io/home-assistant/hassfest
```

The hawk-and-water-drop artwork is kept in `branding/aquahawk_meters.png`.
Run `python scripts/generate_brand.py` to export its 256px and 512px icons while
preserving transparency. Both PNG sizes are included in source
installs, wheels, and manual-install archives and use the repository's MIT license.

## Publish a release

1. Update `version` in both `custom_components/aquahawk_meters/manifest.json` and
   `pyproject.toml`. Keep their values equal.
2. Run local validation, then commit and push the changes. Wait for CI to pass.
3. Open **Actions → Release → Run workflow**, select the branch or tag to
   release, and enter its matching version tag, for example `v0.1.0` for version
   `0.1.0`. Alternatively, create and push the matching tag to trigger the same
   workflow automatically.
4. The workflow checks both versions and refuses an existing tag that points
   to another commit, then reruns CI. After all checks pass it creates the tag
   if needed and publishes a GitHub release with `aquahawk_meters.zip`, generated
   release notes, and the selected commit as its target. Its contents start at
   `custom_components/aquahawk_meters/`, ready to extract into the HA configuration
   directory, with the MIT license and upstream attribution notice alongside it.
5. Check the release installation on a test instance: discovery, setup,
   reauthentication, refresh, unload/reload, and retained account identities.
   Check the physical readings against the utility portal before wider rollout.

No tags or releases are created by the preparation scripts.

## References

- [Integration distribution requirements](https://www.hacs.xyz/docs/publish/integration/)
- [Repository manifest and version handling](https://www.hacs.xyz/docs/publish/start/)
- [Repository validation action](https://www.hacs.xyz/docs/publish/action/)
- [Home Assistant integration brand assets](https://contributors.home-assistant.io/core/integrations/brands/)
