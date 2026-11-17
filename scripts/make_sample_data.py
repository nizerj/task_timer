#!/usr/bin/env python3
"""Generate the sample data in ``samples/`` (task_records.csv + graph_data.csv).

The files are written by the app's own engine (with a simulated clock), so
they have exactly the format the app uses and the two files match each other.
The output is deterministic: running this again gives the same files.

    python3 scripts/make_sample_data.py [output folder]   (default: samples/)

What the data covers (six weeks of weekday work ending Friday 2026-11-13):
- task codes with letters and digits, digits with leading zeros (00417),
  digits only (2031) and no code;
- pay settings: flat + hourly, flat = hourly (pure hourly), flat only (fixed
  fee), unpaid, and limits - one task ends well beyond its limit;
- active and ended tasks (ended ones below the blank line, by ended date).
"""

import os
import random
import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from tasktimer import StorageManager, Stopwatch, TaskTimerEngine  # noqa: E402

LAST_DAY = date(2026, 11, 13)     # a Friday
WEEKS = 6
SEED = 2026

# name, code, pay, first day offset (working days from the start), ends after (working days) or None
TASKS = [
    ("Quarterly financial report", "FIN2024Q3", {"flat": "80", "hourly": "45", "limit": "30"}, 0, None),
    ("Client onboarding - Acme", "00417", {"flat": "60", "hourly": "35", "limit": ""}, 0, None),
    ("Emails and admin", "", {"flat": "0", "hourly": "0", "limit": ""}, 0, None),
    ("API integration", "API7", {"flat": "100", "hourly": "55", "limit": "12"}, 5, 18),
    ("Training workshop", "2031", {"flat": "150", "hourly": "0", "limit": ""}, 9, 14),
    ("Website redesign", "WEB12", {"flat": "40", "hourly": "40", "limit": ""}, 14, None),
]
DURATIONS_H = [0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3]


def working_days():
    first = LAST_DAY - timedelta(weeks=WEEKS) + timedelta(days=3)  # the Monday six weeks back
    day = first
    while day <= LAST_DAY:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def generate(out_dir: Path) -> None:
    rng = random.Random(SEED)
    clock = [datetime.combine(LAST_DAY, datetime.min.time()).timestamp()]
    now = lambda: datetime.fromtimestamp(clock[0])  # noqa: E731

    with tempfile.TemporaryDirectory() as tmp, \
            mock.patch("tasktimer.engine.get_current_date", lambda: now().strftime("%Y-%m-%d")), \
            mock.patch("tasktimer.engine.get_current_timestamp", lambda: now().strftime("%Y-%m-%d %H:%M:%S")):
        engine = TaskTimerEngine(StorageManager(tmp), stopwatch=Stopwatch(lambda: clock[0]))
        ids = {}
        for n, day in enumerate(working_days()):
            clock[0] = datetime.combine(day, datetime.min.time()).replace(hour=9).timestamp()
            for name, code, pay, start, end in TASKS:          # tasks appear on their first day
                if n == start and name not in ids:
                    ids[name] = engine.add_task(name, code, pay)["task_id"]
            available = [name for name, _, _, start, end in TASKS
                         if name in ids and ids[name] in engine.tasks and (end is None or n < end)]
            for name in rng.sample(available, k=min(len(available), rng.randint(2, 3))):
                engine.switch_task(ids[name])
                clock[0] += rng.choice(DURATIONS_H) * 3600
                engine.record_task()
                clock[0] += rng.choice([0, 10, 15, 45]) * 60    # break
            for name, _, _, start, end in TASKS:                # finish tasks at their end day
                if end is not None and n == end - 1 and ids.get(name) in engine.tasks:
                    clock[0] += 600
                    engine.mark_done(ids[name])

        out_dir.mkdir(parents=True, exist_ok=True)
        for filename in ("task_records.csv", "graph_data.csv"):
            shutil.copyfile(os.path.join(tmp, filename), out_dir / filename)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else PROJECT_ROOT / "samples"
    generate(target)
    print(f"Wrote {target / 'task_records.csv'} and {target / 'graph_data.csv'}")
