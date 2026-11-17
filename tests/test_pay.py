"""Pay settings and expected payment."""

import pytest

from tasktimer.pay import clean_pay, describe, format_amount, payable_hours, session_payments

H = 3600


def test_clean_pay_parsing():
    assert clean_pay({"flat": "50", "hourly": "20,5", "limit": " 10 "}) == {"flat": 50.0, "hourly": 20.5, "limit": 10.0}
    assert clean_pay({"flat": "", "hourly": None, "limit": ""}) == {"flat": 0.0, "hourly": 0.0, "limit": None}
    assert clean_pay(None) == {"flat": 0.0, "hourly": 0.0, "limit": None}
    assert clean_pay({"limit": "0"})["limit"] is None     # 0 = no limit
    assert clean_pay({"flat": 12})["flat"] == 12.0


@pytest.mark.parametrize("data, message", [
    ({"flat": "-1"}, "Flat rate"),
    ({"hourly": "abc"}, "Hour rate"),
    ({"limit": "nan"}, "Limit"),
    ("50", "Pay setting"),
])
def test_clean_pay_rejects(data, message):
    with pytest.raises(ValueError, match=message):
        clean_pay(data)


PAY = {"flat": 50.0, "hourly": 20.0, "limit": None}


def test_flat_covers_the_first_hour():
    assert session_payments([10 * 60], PAY) == [50.0]          # 10 minutes: the whole flat amount
    assert session_payments([H], PAY) == [50.0]
    assert session_payments([2.5 * H], PAY) == [50.0 + 1.5 * 20]


def test_hourly_only_after_the_first_hour():
    assert session_payments([H, H, 0.5 * H], {"flat": 0, "hourly": 20, "limit": None}) == [0.0, 20.0, 10.0]


def test_payment_follows_session_order():
    assert session_payments([0.5 * H, H, H], PAY) == [50.0, 10.0, 20.0]


def test_limit_caps_payable_hours():
    pay = {"flat": 50.0, "hourly": 20.0, "limit": 3.0}
    # 2 h + 2 h: the second session crosses the limit after 1 h
    assert session_payments([2 * H, 2 * H, H], pay) == [70.0, 20.0, 0.0]
    assert payable_hours(5.0, pay) == 3.0
    assert payable_hours(2.0, pay) == 2.0


def test_limit_below_one_hour_still_pays_flat():
    assert session_payments([2 * H], {"flat": 50, "hourly": 20, "limit": 0.5}) == [50.0]


def test_no_pay_and_empty():
    assert session_payments([H], None) == [0.0]
    assert session_payments([], PAY) == []
    assert session_payments([0, H], PAY) == [0.0, 50.0]


def test_texts():
    assert format_amount(12.0) == "12" and format_amount(12.5) == "12.50" and format_amount(None) == ""
    assert describe({"flat": 50, "hourly": 20, "limit": 10}) == "50 first hour + 20/h, max 10 h"
    assert describe({"flat": 0, "hourly": 0, "limit": None}) == "unpaid"


def test_readme_example():
    pay = clean_pay({"flat": "50", "hourly": "20", "limit": "10"})
    assert sum(session_payments([2.5 * H], pay)) == 80
    assert sum(session_payments([12 * H], pay)) == 230
