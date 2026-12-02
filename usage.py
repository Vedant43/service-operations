"""Clean the input once and summarize the observations in a selected window."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from math import isfinite


def parse_date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Use YYYY-MM-DD for dates.")
    return parsed


def days_between(start, end):
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def valid_number(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def clean(raw):
    if not isinstance(raw, list):
        raise ValueError("Expected a JSON array of usage records.")

    groups = defaultdict(list)
    issues = Counter()
    for row in raw:
        try:
            day = parse_date(row["date"])
            service = row["service"].strip().casefold()
            region = row["region"].strip().casefold()
            requests, errors = row["requests"], row["errors"]
            if not service or not region or type(requests) is not int or type(errors) is not int:
                raise ValueError
            if not 0 <= errors <= requests:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            issues["invalid_rows"] += 1
            continue

        latency, cost = row.get("p95_ms"), row.get("cost_usd")
        groups[day, service, region].append((requests, errors, latency, cost))

    rows, conflicts = [], []
    for (day, service, region), observations in sorted(groups.items()):
        unique = []
        for observation in observations:
            if observation in unique:
                issues["duplicate_rows"] += 1
            else:
                unique.append(observation)
        if len(unique) > 1:
            conflicts.append({"date": day.isoformat(), "service": service, "region": region})
            continue

        requests, errors, latency, cost = unique[0]
        if not valid_number(latency):
            issues["unknown_latency"] += 1
            latency = None
        if not valid_number(cost):
            issues["unknown_cost"] += 1
            cost = None
        rows.append({
            "date": day.isoformat(), "service": service, "region": region,
            "requests": requests, "errors": errors, "p95_ms": latency, "cost_usd": cost,
        })

    if not groups:
        raise ValueError("The file has no valid service dates.")
    start = min(day for day, _, _ in groups)
    end = max(day for day, _, _ in groups)
    service_regions = sorted({(service, region) for _, service, region in groups})
    missing = [
        {"date": day.isoformat(), "service": service, "region": region}
        for day in days_between(start, end)
        for service, region in service_regions
        if (day, service, region) not in groups
    ]
    return rows, {
        "start": start.isoformat(), "end": end.isoformat(),
        "services": sorted({service for service, _ in service_regions}),
        "source_rows": len(raw), "usable_rows": len(rows),
        "quality": {
            "duplicate_rows": issues["duplicate_rows"],
            "invalid_rows": issues["invalid_rows"],
            "unknown_latency": issues["unknown_latency"],
            "unknown_cost": issues["unknown_cost"],
            "conflicts": conflicts, "missing": missing,
        },
    }


def totals(rows):
    requests = 0
    errors = 0
    for row in rows:
        requests += row["requests"]
        errors += row["errors"]
    return {
        "requests": requests, "errors": errors,
        "error_rate": 100 * errors / requests if requests else None,
    }


def summarize_comparison(days):
    if len(days) < 5:
        return None
    latest = totals(day["recent"] for day in days)
    earlier = totals(day["prior"] for day in days)
    delta = latest["error_rate"] - earlier["error_rate"]
    excess = latest["errors"] - latest["requests"] * earlier["error_rate"] / 100
    return {
        "recent_rate": latest["error_rate"], "prior_rate": earlier["error_rate"],
        "delta_pp": delta, "paired_days": len(days),
        "excess_errors": round(excess), "worsening": delta >= 0.5 and excess >= 25,
    }


def compare_weeks(rows, start, end):
    if end - start < timedelta(days=13):
        return None

    by_date = defaultdict(dict)
    for row in rows:
        if row["requests"] > 0:
            by_date[row["date"]][row["region"]] = row

    days = []
    for day in days_between(end - timedelta(days=6), end):
        recent_date = day.isoformat()
        prior_date = (day - timedelta(days=7)).isoformat()
        recent = by_date.get(recent_date, {})
        prior = by_date.get(prior_date, {})
        regions = recent.keys() & prior.keys()
        if regions:
            days.append({
                "recent_date": recent_date, "prior_date": prior_date,
                "recent": totals(recent[region] for region in regions),
                "prior": totals(prior[region] for region in regions),
            })

    comparison = summarize_comparison(days)
    if comparison and comparison["worsening"]:
        # Use the observed recent rate on matched traffic. Ties pick the earliest day.
        worst = max(days, key=lambda day: day["recent"]["error_rate"])
        comparison["challenge"] = {
            "removed_recent_date": worst["recent_date"],
            "removed_prior_date": worst["prior_date"],
            "without_worst_day": summarize_comparison([day for day in days if day is not worst]),
            "matched_days": days,
        }
    return comparison


def dashboard(rows, meta, start, end, service="", search=""):
    first, last = start.isoformat(), end.isoformat()
    services = [
        name for name in meta["services"]
        if (not service or name == service) and search in name
    ]
    selected = [
        row for row in rows
        if row["service"] in services and first <= row["date"] <= last
    ]
    by_service, by_day = defaultdict(list), defaultdict(list)
    for row in selected:
        by_service[row["service"]].append(row)
        by_day[row["date"]].append(row)

    unavailable = [
        {**entry, "reason": reason}
        for reason in ("missing", "conflicts")
        for entry in meta["quality"][reason]
        if entry["service"] in services and first <= entry["date"] <= last
    ]
    gaps_by_day = Counter(entry["date"] for entry in unavailable)
    gaps_by_service = Counter(entry["service"] for entry in unavailable)
    daily = []
    for day in days_between(start, end):
        key = day.isoformat()
        observations = by_day[key]
        daily.append({
            "date": key, **totals(observations), "observed": bool(observations),
            "gaps": gaps_by_day[key],
        })

    summaries = [
        {
            "service": name, **totals(by_service[name]),
            "observed_days": len({row["date"] for row in by_service[name]}),
            "gaps": gaps_by_service[name],
            "comparison": compare_weeks(by_service[name], start, end),
        }
        for name in services
    ]
    summaries.sort(key=lambda item: (-item["errors"], item["service"]))
    alerts = sorted(
        (item for item in summaries if item["comparison"] and item["comparison"]["worsening"]),
        key=lambda item: -item["comparison"]["excess_errors"],
    )
    return {
        "meta": meta, "start": first, "end": last,
        "totals": totals(selected), "observed_rows": len(selected),
        "services": summaries, "daily": daily, "alerts": alerts, "unavailable": unavailable,
        "rows": selected,
    }
