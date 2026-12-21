# Read-only contract verification

Verified against the configured Babcock portal on 2026-12-21 using environment
credentials. No utility configuration was changed. Credentials, cookies,
account numbers, meter/radio identifiers and private account metadata are not
included here. Raw responses were retained only in a private temporary folder
outside the repository.

## Authentication and discovery

`POST /login`, form username/password, `Accept: application/json`, returned HTTP
200 and `{success: true, message: ..., activeUser: ...}`. Only `success` is used;
the user object is deliberately excluded from fixtures. Failed authentication
and HTTP expiry are mocked; no deliberate live failure/expiry was induced.

`GET /meters` with districtName/accountNumber and page/start/limit returned
`{success: bool, message: str, total: int, meters: list}` with two records.
The account-number lookup works without an internal account-ID lookup.

Observed top-level meter fields:

| Fields | Type |
| --- | --- |
| `__v`, `alertCount` | integer |
| `_id`, `accountNumber`, `districtName`, `meterNumber`, `radioNumber` | string |
| `meterType`, `meterDescription`, `regExSearch` | string |
| `alertNotifiedTime`, `alertUpdatedTime`, `firstActiveTime`, `lastActiveTime` | ISO string |
| `accountId` | object with `_id` and `accountNumber` strings |
| `districtId` | object with `_id` and `name` strings |
| `attributes`, `metricActiveTimes`, `metricAggregates` | objects |
| `multiplier` | floating point |
| `rate`, `period`, `accountNumbers` | lists |
| `active` | boolean |
| `units` | optional string; present on one meter only |

`meterType` was a vendor/type label, **not** the Water/Irrigation designation.
`attributes["Meter Function"]` supplied those designations; `meterDescription`
started with `.75 in`. `attributes["Meter Type"]` supplied a vendor label.
Size parsing is restricted to an explicit leading `number in` description.
No manufacturer/model/serial metadata is advertised in HA.

The checked-in discovery fixture retains the envelope and consumed metadata,
substitutes fictional identifiers and omits unrelated account, alert, rate and
billing metadata. Missing optional fields are preserved. Numeric meter IDs
were not observed and are intentionally not guessed/coerced.

## Usage and physical readings

Account and individual-meter requests succeeded at hourly and daily resolution
with `extraStartTime=true`, `extraEndTime=true` and metrics waterUse,
waterUseReading, temperature and rainfall. The response envelope is
`success/message/total/timeseries/firstTime/lastTime`.

Rows carry interval, timezone (`US/Eastern`), timestamp, startTime, endTime,
msec, and optional waterUse, waterUseActual, waterUseReading and weather.
The hourly rows were aligned to whole hours; daily rows to local midnight.
The provider may extend beyond the requested boundaries and include trailing
empty buckets. Window totals must filter these extras and check coverage.

`waterUseReading` was absent from account queries and present in one hourly
and daily bucket per individual meter. It is an object containing num, min,
max, sum, sumSq, sumIx, sumPos, **reading**, **gallons**, plus converted units
(thousand/hundred gallons, liters, cubic meters/feet and acre units).
Both integer and fractional gallon readings were observed. With num=1,
reading and gallons agreed. The irrigation value matched the rounded portal
reading recorded in the implementation brief; a fresh UI comparison of both
meters is still pending. The hourly timestamp matched the meter's
waterUse lastActiveTime. Daily aggregates also had nested period objects;
these are not used to infer physical reading times. `metricAggregates` in
meter metadata also contained current/prior waterUseReading objects, but no
separately verified reading timestamp; this implementation uses hourly rows.

Only num=1 hourly readings are accepted; multiple readings in a bucket require
further verification. Missing, malformed, non-finite and negative readings are
ignored, zero is valid, and decreases are not clamped. HA's total-increasing
semantics handle decreases as counter resets. Physical replacements and
provider corrections still require validation before production rollout.

`waterUse` was spread over intervals with repeated values while
`waterUseActual` appeared only in the physical observation bucket. Therefore
calendar/rolling usage is explicitly provider-reported, potentially estimated
or revised. There is no claim that each interval was directly measured.
Sampled same-day account gallons equaled the sum of both individual meters.
The current rolling window had missing late buckets and is correctly unknown.

Fixtures contain real row structures and usage/weather samples. Account,
meter and radio identifiers are fictional; cumulative readings and their
derived statistics are replaced. Nested period aggregates and repeated weather objects were removed to keep
fixtures focused; the first row retains the observed weather structure. No raw
login response or HAR is committed.

## Limits

No production HA deployment, publication, artificial login expiry, physical
meter reset/replacement or matched Droplet-baseline comparison was performed.
Readings are delayed observations, not live streams. The current browser host
was unavailable, so the API reading comparison uses the portal observations
recorded in the implementation brief rather than a new browser capture.

Additional live checks confirmed two distinct one-record pages, each scoped to
the configured account, with total=2 on both. Daily queries around 2026-03-08
and 2026-11-01 returned local-midnight intervals of 23 and 25 hours respectively,
plus extra boundary rows. Filtering those extras produced valid daily totals.
A complete historical hourly window ending 2026-12-21T12:00:00Z reconciled
account usage with domestic plus irrigation with a 0.0-gallon discrepancy.
