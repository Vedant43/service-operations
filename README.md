# Service Operations

A one-page morning dashboard for the eight services in the October 2026 take-home dataset. Start with **Needs attention**, then select a service to inspect its trend and daily counts.

## Run

With Python 3.10 or newer, run this from the repository root. There are no packages to install.

```sh
python3 app.py
```

Open [localhost:8000](http://127.0.0.1:8000). Use `--port 8001` if port 8000 is in use. Run the data tests with `python3 -m unittest -v`.

## What the dashboard shows

- **Requests** is the sum of reported requests in the selected period.
- **Error rate** is total failed requests divided by total requests. Busy days and services contribute in proportion to their traffic.
- **Services to review** counts services that meet the alert rule. For each service, compare the last seven calendar days of the selected range with the prior seven. Compare matching weekdays and regions with traffic in both periods, with at least five matched days. Flag increases of at least 0.50 percentage points and at least 25 excess failures at the prior week's rate.

In the supplied snapshot, **search** is the only flagged service. Its error rate rose from **0.84% to 2.70%** across those two weeks, about **29,009** more failed requests than expected at its prior rate.

The service, date, and name filters apply to the cards, alerts, chart, and table. The breakdown ranks services by failed requests. The daily chart also has a table of the underlying values.

## Challenge an alert

In **Needs attention**, select **Challenge this alert** under `search`. The dialog shows the original comparison of **0.84% to 2.70%** and the result with October 30 and its October 23 match removed, **0.77% to 2.50%**. The alert still holds across the six remaining matched days. The daily counts show the requests and failures behind both calculations.

The check removes the matched day with the highest recent error rate and reruns the same alert rule. With fewer than five pairs left, the result is inconclusive. A synthetic one-day spike exposed why both comparisons matter. It met the original weekly threshold but fell below it when the spike and its matched weekday were removed. The tests also cover sparse data and a large percentage jump caused by a single failure on tiny traffic.

## Data decisions

- Normalize service and region names before matching rows on date, service, and region. Count the identical October 12 payments row once.
- Exclude both conflicting October 19 payments rows. The mixed-case row's traffic resembles web-gateway, whose October 19 record is missing. The file alone cannot establish that attribution, so the dashboard shows both coverage gaps.
- Preserve traffic counts for two rows with missing latency and one row with negative cost. Expose those optional values as null in the API. A missing traffic record leaves a gap in the chart if no other records are available. Partial days are shaded and show only reported traffic.
- Keep the supplied JSON as the input. The API serves 238 usable observations from 241 source rows.

**One thing I'd change:** Add a stable observation ID and correction timestamp to the source feed so a corrected record can replace its predecessor without leaving a coverage gap.

## Code and API

`usage.py` cleans and summarizes the input. `app.py` serves the page and the read-only `GET /api/usage` endpoint. The endpoint returns filtered observations, daily and service summaries, alerts, and source quality metadata.

Example request:

```text
/api/usage?service=search&start=2026-10-17&end=2026-10-30
```

All filters are optional. Dates are inclusive, and `q` matches part of a service name.

## Deploy the demo

In Render, create a Blueprint from the repository's `main` branch. It uses `render.yaml` to run the tests and start the Python service. Open the generated Render URL to check the dashboard and API before connecting a domain.

In the service's **Settings → Custom Domains**, add `ops.vedantsuthar.in`. In Hostinger DNS, add a CNAME named `ops` pointing to the exact hostname Render provides. Then verify the custom domain in Render.
