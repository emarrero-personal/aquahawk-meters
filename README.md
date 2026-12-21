# AquaHawk Meters

A[nother] Home Assistant integration for AquaHawk water usage.

<p align="center">
  <a href="https://github.com/emarrero-personal/aquahawk_meters/stargazers"><img src="https://img.shields.io/github/stars/emarrero-personal/aquahawk_meters?style=for-the-badge&amp;label=Stars&amp;color=d6a102" alt="Stars"></a>
  <a href="https://github.com/emarrero-personal/aquahawk_meters/releases"><img src="https://img.shields.io/github/downloads/emarrero-personal/aquahawk_meters/total?style=for-the-badge&amp;label=Downloads&amp;color=e8604c" alt="Downloads"></a>
  <a href="https://github.com/emarrero-personal/aquahawk_meters/releases/latest"><img src="https://img.shields.io/github/v/release/emarrero-personal/aquahawk_meters?style=for-the-badge&amp;label=Version&amp;color=5da3a6" alt="Version"></a>
  <a href="https://github.com/emarrero-personal/aquahawk_meters/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/emarrero-personal/aquahawk_meters/ci.yml?style=for-the-badge&amp;label=Build&amp;color=3fbf5f&amp;branch=main&amp;event=push" alt="Build"></a>
</p>

<p align="center">
  <img src="branding/aquahawk_meters.png" alt="AquaHawk Meters hawk and water-drop icon" width="160">
</p>

### First, a shout out
This project is firmly based on the great work done by @ablyler over at
* [home-assistant-aquahawk](https://github.com/ablyler/home-assistant-aquahawk) 
* [aquahawk_client](https://github.com/ablyler/aquahawk_client)

All this does here is expose usage for each meter under the account instead of the combined total.

## Install

You need an AquaHawk account with your water utility and its portal hostname.
The integration appears as **AquaHawk Meters** in Home Assistant.

### Manual installation

1. Copy the entire `custom_components/aquahawk_meters` folder from this repository into
   your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and select
   **AquaHawk Meters**.
4. Enter your utility hostname, account number, username, and password.

Use only the hostname, such as `city.aquahawk.us`, without `https://` or a path.
The client is included with the integration; no separate client installation
is needed.

### With Marketplace

Requires Home Assistant **2026.10.4 or newer**. Add this project as a custom
repository; a default catalog listing is not required.

[Open AquaHawk Meters in Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=emarrero-personal&repository=aquahawk_meters&category=integration),
or use the menu:

1. In Home Assistant, open **Settings → Marketplace**.
2. Add `https://github.com/emarrero-personal/aquahawk_meters` as a custom
   repository with the **Integration** category.
3. Install **AquaHawk Meters** and restart Home Assistant.
4. Add **AquaHawk Meters** from **Settings → Devices & services → Add integration**
   and enter your utility credentials.

## Moving from the old `aquahawk` domain

Version 0.1.0 uses the integration domain `aquahawk_meters`. The repository and
release archive also use underscores: `aquahawk_meters` and
`aquahawk_meters.zip`. The display name remains **AquaHawk Meters**.

If you installed the original integration or an earlier version of this fork:

1. Back up Home Assistant and note the entities used by dashboards, automations,
   and water statistics.
2. Disable the old **AquaHawk** entry under **Settings → Devices & services**.
   Keep it if you need its existing entity records; this update does not delete it.
3. Install this version through Marketplace, or copy the new
   `custom_components/aquahawk_meters` directory for a manual installation.
   Restart Home Assistant.
4. Add **AquaHawk Meters** again with your utility credentials.
5. Update dashboards, automations, and water sources to use the new entities.
   Avoid counting the same water through both integrations.

The new domain creates separate config entries, devices, and entity identities.
Old history and statistics are not transferred automatically. Reauthentication
updates an entry within the new domain; it does not convert an old entry.

## What you can do with it

| Use case | What Home Assistant shows |
| --- | --- |
| **View separate household and irrigation usage if they are on their own meters** | A device for each meter discovered under your account, using the utility's meter labels when available. |
| **See the physical meter reading** | The newest valid cumulative reading and a **Last meter reading** timestamp for each meter. |
| **Track recent consumption** | **Daily usage** and **Last 24 hours** sensors for each meter. |
| **Compare longer periods** | **Monthly usage** and **Yearly usage** sensors for each meter. Monthly usage follows the calendar month, rather than your billing cycle. |
| **See account totals alongside meters** | Account **Today** and **Yearly** sensors retain the original calculation behavior. |

## Configure

- **Account and meters.** Add one integration entry per utility account. Meters
  are discovered automatically, with no manual meter numbers or extra logins.
  Discovery runs at startup and daily; reloading the integration also checks
  for new meters.
- **Units and periods.** Water values are reported in gallons. Calendar usage
  follows the provider's time-series timezone, including daylight saving time.
  The rolling 24-hour window ends at the current whole hour.
- **Water dashboard.** Use each meter's **Meter reading** sensor as a cumulative
  water source. If you select domestic and irrigation meters, avoid also adding
  the account aggregate for the same water. Daily, rolling, monthly, and yearly
  usage sensors are period totals and should not be selected as cumulative
  sources.

## Reading the data

The integration checks for updates every five minutes, but your utility may
publish observations hours or even a day later. Check **Last meter reading**
to see when the latest physical reading was observed. That timestamp comes
from the provider's hourly data, rather than the time Home Assistant fetched it.

The account-level diagnostic sensor **AquaHawk Meters Last successful API query**
shows when a data API query last returned a JSON response with `success: true`,
independently of the age of the utility's readings. A later failed refresh keeps
that timestamp visible. It starts unavailable until the first successful query
following integration startup.

The latest parsed JSON data response is saved to
`<config>/.storage/aquahawk_meters/<entry_id>.json`; the sensor's `response_file`
attribute gives its exact path. Each account has one file shared by all of its
meters and query types. Each response atomically overwrites the previous file,
including API error JSON, without saving login responses, credentials, or request
headers. The file contains raw utility data and may include account and meter
identifiers. HTTP failures without a parsed JSON body leave the file unchanged.
A file write failure is logged without interrupting sensor updates.

Usage totals can include utility estimates and later corrections. Missing
readings, failed queries, and incomplete rolling windows show as unavailable
instead of zero. A meter reading outside the 48-hour query window is also
unavailable. Removed meters retain their history and become unavailable.

The existing account **Today** sensor keeps its original latest-daily-bucket
behavior; use a meter's **Daily usage** sensor for calendar-day-to-date usage.

## Documentation

- [Installation, sensor details, dashboard use, and troubleshooting](docs/integration.md)
- [Client API and data handling](docs/client.md)
- [Verified API behavior and fixture provenance](docs/API_CONTRACT.md)
- [Marketplace validation and releases](docs/releasing.md)
- [Dependency scanning and security maintenance](SECURITY.md)

## Development

Use Python 3.14 for the pinned Home Assistant test environment. From the
repository root:

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test,dev]'
python -m pytest -q
ruff check custom_components tests
ruff format --check custom_components tests
```

One test run covers the client and integration using local HTTP mocks and
sanitized fixtures. Utility credentials are not required. GitHub CI runs the
same tests and lint checks. The client lives inside
`custom_components/aquahawk_meters/aquahawk_client`, so changes to both parts are tested
together.

## Sources and credits

- **Water data.** Your utility supplies meter readings and usage through its
  AquaHawk portal. Observation times and availability depend on the utility.
- **Original integration and client.** Andy Blyler's projects linked above
  provide the foundation for this codebase. Their MIT attribution is retained.

This is a community project and is not affiliated with AquaHawk or your water
utility. AquaHawk and other names are trademarks of their respective owners.
The project uses the [MIT license](LICENSE).
Upstream project credits are retained in [NOTICE.md](NOTICE.md).
