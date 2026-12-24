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

## What you can do with it

| Use case | What Home Assistant shows |
| --- | --- |
| **View separate household and irrigation usage if they are on their own meters** | A device for each meter discovered under your account, using the utility's meter labels when available. |
| **See the physical meter reading** | The newest valid cumulative reading and a **Last meter reading** timestamp for each meter. |
| **Track recent consumption** | **Calendar day usage** and **Last 24 hours** sensors for each meter. |
| **Compare longer periods** | **Calendar month usage**, **Calendar year usage**, and **Last 365 days** sensors for each meter. Monthly usage follows the calendar month, rather than your billing cycle. |
| **See account totals alongside meters** | Account **Today** follows the latest reported calendar day; **Yearly** retains the original calculation behavior. |

## Configure

- **Account and meters.** Add one integration entry per utility account. Meters
  are discovered automatically, with no manual meter numbers or extra logins.
  Discovery runs at startup and daily; reloading the integration also checks
  for new meters.
- **Units and periods.** Water values are reported in gallons. Calendar usage
  follows the provider's time-series timezone, including daylight saving time.
  Usage periods follow the latest reported hourly observation, as on the portal.
  The rolling 24-hour window includes the 24 buckets ending with that observation.
- **Water dashboard.** Use each meter's **Meter reading** sensor as a cumulative
  water source. If you select domestic and irrigation meters, avoid also adding
  the account aggregate for the same water. Daily, rolling, monthly, and yearly
  usage sensors are period totals and should not be selected as cumulative
  sources.

## Reading the data

The integration checks for updates every five minutes, but your utility may
publish observations hours or even a day later. Check **Last meter reading**, **Meter reading age**, and **Meter reading status**
to see when the latest physical reading was observed and whether it is stale. That timestamp comes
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

Usage totals can include utility estimates and later corrections. Each meter's
usage sensors expose an `as_of` attribute with the latest reported hourly
observation label and `data_through` with the end of that bucket. Daily, monthly,
and yearly totals use the calendar day, month, and year of that observation,
even if Home Assistant fetches them on a later day. The hourly query includes
seven days of history so delayed data can still supply a full rolling window.
Missing buckets inside a reported period and failed queries show as unavailable
instead of zero; empty trailing hours do not hide the latest reported totals.
The last verified physical reading and its observation timestamp survive
reporting delays and integration restarts. Failed refreshes and removed meters
remain unavailable; cached readings are not extrapolated.

The account **Today** sensor uses the account's latest reported calendar day,
even when that observation is delayed. Use each meter's **Calendar day usage**
sensor for individual-meter consumption.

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
