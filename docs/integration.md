# AquaHawk Meters

This integration adds account and per-meter AquaHawk water usage to Home Assistant.

## Development and installation

The AquaHawk client is bundled in `custom_components/aquahawk_meters/aquahawk_client`.
The integration imports that copy directly; Home Assistant no longer downloads
an AquaHawk client from PyPI or a separate GitHub repository. Its manifest only
lists the client's additional runtime dependency, `dataclasses-json`.

For a manual installation, copy the whole `custom_components/aquahawk_meters` directory
into Home Assistant's `config/custom_components/` directory, then restart Home
Assistant. Home Assistant installs the manifest dependency. For Marketplace installation, follow the [README](../README.md#with-marketplace).
Home Assistant 2026.10.4 or newer is the supported baseline.

For development, follow the [root instructions](../README.md). One pytest command
runs both the client and integration suites. The pinned HA test plugin supplies
HA 2026.10.4. The original implementation also passed a mocked-runtime smoke
check on HA 2026.12.3; the older plugin cannot run its full suite on that version
because HA removed private helpers it imports. Tests bypass HA requirement
installation and do not change production configuration or utility settings.

## Configuration and discovery

Add AquaHawk Meters through Settings → Devices & services and enter the utility
hostname, account number, username and password. One entry represents an
account. Its meters are discovered automatically; no manual meter numbers or
additional logins are needed. Each account has its own session/cookie jar.
Authentication failures return the form, and reauthentication updates the
existing entry. Host/account/meter numbers determine stable meter identity;
labels and radio identifiers never determine identity.

Under the integration's Configure menu, set the billing period start day to
match the utility's published cycle (0 disables billing calculations). Days
29–31 are clamped to the last date in shorter months. Irregular cycles are
not inferred or supported by this setting. No default billing day is assumed.

Metadata refreshes on startup and daily, and new meters are added automatically.
Reloading also rediscovers meters. Duplicate designations get a meter-number
suffix. Removed meters become unavailable and retain their history. Accounts
with no meter details keep the legacy aggregate sensors; a metadata failure
also preserves aggregate functionality and retries discovery next refresh.

## Sensors and semantics

Sensor identities remain stable within `aquahawk_meters`. The domain change
from `aquahawk` creates separate entities; it does not migrate their history.

Existing meter entity unique IDs and translation keys remain unchanged; custom
entity names and existing registry IDs are preserved when upgrading.

All water values are gallons with one decimal of suggested display precision;
underlying values are not rounded. HA display-unit preferences may convert them.

| Sensor | Meaning | State class |
| --- | --- | --- |
| Account Today | Account-level provider-reported consumption for the latest reported local calendar day (up to 7 days of hourly lookback) | Legacy total increasing |
| Account Yearly | Existing latest yearly bucket and request boundaries; same calculation semantics | Legacy total increasing |
| Meter reading | Last verified single physical reading, retained through utility reporting delays | Total increasing |
| Calendar day usage | Provider-reported consumption for the latest observation's calendar day | None |
| Last 24 hours | Provider-reported complete 24-hour window ending with the latest reported hourly bucket | None |
| Calendar month usage | Provider-reported calendar-month-to-date consumption as of the latest observation, not billing cycle | None |
| Calendar year usage | Provider-reported calendar-year-to-date consumption as of the latest observation | None |
| Last 365 days | Latest reported calendar date and preceding 364 dates, including the partial final day | None |
| Billing period usage | Consumption since the configured monthly billing start day; unavailable when disabled | None |
| Meter reading age | Elapsed hours since the last verified physical observation | None |
| Meter reading status | Fresh up to 48 hours; stale beyond 48 hours; no reading when no valid observation exists | Enum |
| Last meter reading | Time of the provider's hourly reading observation bucket | Timestamp |

Calendar boundaries use the provider's time-series timezone, including DST.
Calendar-to-date metrics include the provider's partial final day. All usage
periods follow the latest nonempty hourly observation, matching the portal's
delayed reporting rather than requiring data through the time of the query.
The `as_of` attribute is the latest hourly bucket's start label (for example,
7 AM); `data_through` is its exclusive end (8 AM in that example). The rolling
window includes that bucket and the preceding 23 hours. Its duration is always
24 hours in UTC, including across DST changes. Calendar boundaries follow the
observation's day, month and year, including when a fetch crosses midnight or
New Year. Usage may be estimated,
backfilled or revised. Its measured `waterUseActual` field is distinct from
`waterUse`; physical readings use only `waterUseReading.gallons` with num=1.
Cumulative readings are never reconstructed by adding consumption.

Missing observations and failed meter queries are unavailable, never zero.
Window totals also require continuous bucket coverage; extra boundary rows and
identical duplicates are excluded, and conflicting duplicates are unknown.
A seven-day hourly query provides history before delayed observations. Empty
trailing buckets do not invalidate the latest reported totals, but gaps inside
the selected period still do. With no reported usage in that history, usage
sensors are unavailable. The last verified physical reading and timestamp are retained per meter in a
separate account-scoped Home Assistant storage record, including across reloads
and restarts. Successful queries with no newer reading retain that observation;
failed queries and removed meters remain unavailable. Older or future-dated
observations cannot overwrite a newer verified reading. A same-timestamp
correction or a newer lower counter is accepted without reconstructing usage.
Reading timestamps have hourly resolution and describe observations, not HA
fetch times. Always check this timestamp before treating a reading as current.

All entities share one coordinator with a five-minute refresh and at most two
meter query sequences in flight. The daily request covers both calendar-year and rolling 365-day boundaries.
Each meter uses two requests, not one request
per entity; account uses an hourly lookback and a daily request for the latest reported day,
plus the original yearly request. Expect
utility ingestion lag of hours or sometimes a day. A successful refresh does
not make old observations live.

## Water/Energy dashboard

Prefer each meter's **Meter reading** sensor. Select domestic plus irrigation
physical counters **or** the existing account aggregate, never both for the
same total. Do not select rolling/calendar usage sensors as cumulative sources.
Meters without verified physical readings stay unavailable for that metric and
are not a usable dashboard source. Counter decreases are passed through to HA's
total-increasing reset handling; values are never clamped upward or converted
into invented increments. Validate replacements and provider corrections before
production use. Account entity classifications and IDs are retained; Today follows the latest reported local day. Changing
from `aquahawk` to `aquahawk_meters` creates new identities; old history and
statistics are not migrated automatically. See the [transition guide](../README.md#moving-from-the-old-aquahawk-domain).

## Validation and release work

The sanitized API contract and live probe findings are in
[API_CONTRACT.md](API_CONTRACT.md). Tests cover two devices, six sensors per meter, identities within the new domain,
refresh failures, empty/disappearing data, unload/reload, authentication and
reauthentication. A fresh portal comparison for both physical readings and a
Droplet comparison at matched observation times/common baseline remain rollout
checks. No release or deployment is performed automatically.

## Troubleshooting

If there are problems while using integration setup, an advanced debug logging can be activated via `Advanced settings` page.

Once activated, logs can be see by clicking at:

Select `Load Full Home Assistant Log` to see all debug mode logs. Please include as much logs as possible if you open an [issue](https://github.com/emarrero-personal/aquahawk_meters/issues/new?template=issue.md).

[![Home Assistant Logs][ha-logs-badge]][ha-logs]

Debug logging can be activated without going through setup process:

[![Logging service][ha-service-badge]][ha-service]

On entry page, paste following content:

```yaml
service: logger.set_level
data:
  custom_components.aquahawk_meters: DEBUG
```

It is possible to activate debug logging on Home Assistent start. To do this, open Home Assistant's `configuration.yaml` file on your machine, and add following to `logger` configuration:

```yaml
logger:
  # Begging of lines to add
  logs:
    custom_components.aquahawk_meters: debug
  # End of lines to add
```

Home Assistant needs to be restarted after this change.

## Notice

AquaHawk and other names are trademarks of their respective owners.

[add-integration]: https://my.home-assistant.io/redirect/config_flow_start?domain=aquahawk_meters
[add-integration-badge]: https://my.home-assistant.io/badges/config_flow_start.svg
[ha-logs]: https://my.home-assistant.io/redirect/logs
[ha-logs-badge]: https://my.home-assistant.io/badges/logs.svg
[ha-service]: https://my.home-assistant.io/redirect/developer_call_service/?service=logger.set_level
[ha-service-badge]: https://my.home-assistant.io/badges/developer_call_service.svg
