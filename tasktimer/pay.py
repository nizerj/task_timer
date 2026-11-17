"""Pay rates and expected payment.

Each task has a pay setting ``{"flat": float, "hourly": float, "limit": float|None}``:

- ``flat``   - paid once for the first hour; earned as soon as any time is worked;
- ``hourly`` - paid for every hour after the first (pro rata, to the second);
- ``limit``  - maximum payable hours for the task (first hour included).
               Time beyond it is still tracked but earns nothing. None = no limit.

Payment is attributed to the sessions in the order they were worked, so a
day/week/month gets the money for the work done in it (the flat amount goes
to the task's first session, nothing to sessions past the limit).
"""

import math
from typing import Any, Dict, Iterable, List, Optional

Pay = Dict[str, Any]

NO_PAY: Pay = {"flat": 0.0, "hourly": 0.0, "limit": None}
MAX_AMOUNT = 1e9


def _number(value: Any, label: str) -> Optional[float]:
    """Parse '12', '12.5', '12,5', 12 -> float; '' / None -> None."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    else:
        text = str(value).strip().replace(" ", "")
        if not text:
            return None
        if "," in text and "." not in text:
            text = text.replace(",", ".")  # decimal comma
        try:
            number = float(text)
        except ValueError:
            raise ValueError(f"{label} must be a number.") from None
    if math.isnan(number) or math.isinf(number) or number < 0 or number > MAX_AMOUNT:
        raise ValueError(f"{label} must be zero or a positive number.")
    return number


def clean_pay(data: Optional[Dict[str, Any]]) -> Pay:
    """Validated pay setting from user input (strings or numbers). Empty rates
    mean 0; an empty or zero limit means no limit. Raises ValueError."""
    if data is not None and not isinstance(data, dict):
        raise ValueError("Pay setting must have flat, hourly and limit values.")
    data = data or {}
    flat = _number(data.get("flat"), "Flat rate") or 0.0
    hourly = _number(data.get("hourly"), "Hour rate") or 0.0
    limit = _number(data.get("limit"), "Limit") or None
    return {"flat": flat, "hourly": hourly, "limit": limit}


def session_payments(seconds_in_order: Iterable[float], pay: Optional[Pay]) -> List[float]:
    """Payment earned by each session (given in the order worked)."""
    pay = pay or NO_PAY
    flat, hourly = float(pay.get("flat") or 0), float(pay.get("hourly") or 0)
    cap = float(pay["limit"]) if pay.get("limit") else math.inf
    payments = []
    worked = 0.0  # hours before this session
    for seconds in seconds_in_order:
        hours = max(0.0, float(seconds)) / 3600.0
        start, end = min(worked, cap), min(worked + hours, cap)  # payable part of this session
        worked += hours
        amount = 0.0
        if end > start:
            if start == 0.0:
                amount += flat                                  # the first hour's flat amount
            amount += hourly * max(0.0, end - max(start, 1.0))  # hours after the first
        payments.append(amount)
    return payments


def payable_hours(total_hours: float, pay: Optional[Pay]) -> float:
    limit = (pay or NO_PAY).get("limit")
    return min(total_hours, float(limit)) if limit else total_hours


def format_amount(value: Optional[float]) -> str:
    """12 -> '12', 12.5 -> '12.50', None -> '' (for files and inputs)."""
    if value is None:
        return ""
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"


def describe(pay: Optional[Pay]) -> str:
    """Short human text, e.g. '50 first hour + 20/h, max 10 h'."""
    pay = pay or NO_PAY
    if not pay.get("flat") and not pay.get("hourly"):
        return "unpaid"
    parts = []
    if pay.get("flat"):
        parts.append(f"{format_amount(pay['flat'])} first hour")
    if pay.get("hourly"):
        parts.append(f"{format_amount(pay['hourly'])}/h")
    text = " + ".join(parts)
    if pay.get("limit"):
        text += f", max {format_amount(pay['limit'])} h"
    return text
