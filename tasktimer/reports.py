"""Numbers for the graph view: hours worked and expected payment per period.

``build_graph_data(tasks, period, today)`` returns a JSON-ready dict:

    {
      "period": "day" | "week" | "month",
      "labels": ["2026-11-01", ...],            # oldest -> newest, ends with the current period
      "series": [{"label": "[AB12] Report", "color": 0, "hours": [...], "payment": [...]}, ...],
      "shown_totals": {"hours": h, "payment": p},  # all shown periods
      "default_selected": ["2026-11-06", ...],      # periods counted until the user picks others
      "default_totals": {"hours": h, "payment": p}, # ... and their totals
      "all_time": {"hours": h, "payment": p},
      "tasks": [{"id", "label", "name", "code", "status", "hours", "payable_hours",
                 "flat", "hourly", "limit", "payment", "pay_text"}, ...],
    }

A session counts for the period of the day it started. Weeks are ISO weeks
(Monday-Sunday, label "2026-W46"); months are labelled "2026-11".

The summary counts a shorter default range than the chart shows (the last
week of the 14 days, the last 4 of the 12 weeks, all 12 months); in the UI
the user can click periods to count those instead. The series
hold the tasks with the most hours in the shown range (others are summed
into "Other tasks").
"""

from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from .pay import NO_PAY, describe, payable_hours, session_payments
from .storage.graph_layout import ordered_log

PERIOD_COUNTS = {"day": 14, "week": 12, "month": 12}       # periods shown in the chart
DEFAULT_SELECTION = {"day": 7, "week": 4, "month": 12}     # the most recent ones counted by default
MAX_SERIES = 8


def period_key(day: date, period: str) -> str:
    if period == "day":
        return day.isoformat()
    if period == "week":
        year, week, _ = day.isocalendar()
        return f"{year}-W{week:02d}"
    if period == "month":
        return f"{day.year}-{day.month:02d}"
    raise ValueError(f"unknown period {period!r}")


def period_labels(period: str, today: date, count: Optional[int] = None) -> List[str]:
    """The last ``count`` period keys, oldest first, ending with today's."""
    count = count or PERIOD_COUNTS[period]
    keys: List[str] = []
    if period == "day":
        keys = [(today - timedelta(days=i)).isoformat() for i in range(count)]
    elif period == "week":
        monday = today - timedelta(days=today.weekday())
        keys = [period_key(monday - timedelta(weeks=i), "week") for i in range(count)]
    elif period == "month":
        y, m = today.year, today.month
        for _ in range(count):
            keys.append(f"{y}-{m:02d}")
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    else:
        raise ValueError(f"unknown period {period!r}")
    return list(reversed(keys))


def _label(task: Dict[str, Any]) -> str:
    return f"[{task['code']}] {task['name']}" if task.get("code") else task.get("name", "")


def _parse_date(text: str) -> Optional[date]:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def build_graph_data(tasks: Iterable[Dict[str, Any]], period: str = "day", today: Optional[date] = None,
                     live: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """``live``: ``{"task": <task dict>, "entry": <log entry>}`` for the running
    session, counted as if it were recorded now."""
    if period not in PERIOD_COUNTS:
        raise ValueError(f"period must be one of {sorted(PERIOD_COUNTS)}")
    today = today or date.today()
    labels = period_labels(period, today)
    index = {key: i for i, key in enumerate(labels)}

    per_task = []
    all_hours = all_payment = 0.0
    for task in tasks:
        log = ordered_log(task)
        if live and live.get("task") is task:
            log = log + [live["entry"]]
        pay = task.get("pay") or NO_PAY
        payments = session_payments([e["seconds"] for e in log], pay)
        hours = [0.0] * len(labels)
        money = [0.0] * len(labels)
        for entry, payment in zip(log, payments):
            day = _parse_date(entry.get("date", ""))
            i = index.get(period_key(day, period)) if day else None
            if i is not None:
                hours[i] += entry["seconds"] / 3600
                money[i] += payment
        total_hours = sum(e["seconds"] for e in log) / 3600
        total_payment = sum(payments)
        all_hours += total_hours
        all_payment += total_payment
        per_task.append({
            "id": task.get("id"), "label": _label(task), "name": task.get("name", ""), "code": task.get("code", ""),
            "status": "ENDED" if task.get("is_done") else "ACTIVE",
            "hours": round(total_hours, 4), "payable_hours": round(payable_hours(total_hours, pay), 4),
            "flat": pay.get("flat") or 0.0, "hourly": pay.get("hourly") or 0.0, "limit": pay.get("limit"),
            "payment": round(total_payment, 2), "pay_text": describe(pay),
            "_hours": hours, "_money": money,
        })

    # A task keeps its colour whatever period is shown: colour = rank by all-time hours.
    for rank, t in enumerate(sorted(per_task, key=lambda t: (-t["hours"], t["label"]))):
        t["_color"] = rank % MAX_SERIES

    in_range = [t for t in per_task if sum(t["_hours"]) > 0 or sum(t["_money"]) > 0]
    in_range.sort(key=lambda t: sum(t["_hours"]), reverse=True)
    series = [{"label": t["label"], "color": t["_color"], "hours": [round(h, 4) for h in t["_hours"]],
               "payment": [round(p, 2) for p in t["_money"]]} for t in in_range[:MAX_SERIES]]
    rest = in_range[MAX_SERIES:]
    if rest:
        series.append({
            "label": f"Other tasks ({len(rest)})", "color": MAX_SERIES,
            "hours": [round(sum(t["_hours"][i] for t in rest), 4) for i in range(len(labels))],
            "payment": [round(sum(t["_money"][i] for t in rest), 2) for i in range(len(labels))],
        })

    def totals(indices):
        return {"hours": round(sum(t["_hours"][i] for t in per_task for i in indices), 4),
                "payment": round(sum(t["_money"][i] for t in per_task for i in indices), 2)}

    default_indices = list(range(len(labels)))[-DEFAULT_SELECTION[period]:]
    shown_totals, default_totals = totals(range(len(labels))), totals(default_indices)
    for t in per_task:
        del t["_hours"], t["_money"], t["_color"]
    per_task.sort(key=lambda t: (t["status"] != "ACTIVE", -t["payment"], t["label"]))

    return {
        "period": period,
        "labels": labels,
        "series": series,
        "shown_totals": shown_totals,
        "default_selected": [labels[i] for i in default_indices],
        "default_totals": default_totals,
        "all_time": {"hours": round(all_hours, 4), "payment": round(all_payment, 2)},
        "tasks": per_task,
    }
