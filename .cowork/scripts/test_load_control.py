#!/usr/bin/env python3
"""
Tests for load-control.py — SRS date placement logic.

Run: python3 -m pytest test_load_control.py -v
  or: python3 test_load_control.py
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

# Import load-control.py despite the hyphen in filename
_script_dir = Path(__file__).parent
_spec = importlib.util.spec_from_file_location(
    "load_control", _script_dir / "load-control.py"
)
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)


def make_topic(key, interval_days=5, score=3, **kwargs):
    """Helper to build a topic dict."""
    t = {
        "key": key,
        "lesson_file": "JPLessons/Udemy/N4/Grammar/UN4GL5.md",
        "grammar_header": f"Header for {key}",
        "last_reviewed": "2026-06-18",
        "score": score,
        "interval_days": interval_days,
        "ease": 2.5,
        "streak": 2,
        "total_reviews": 3,
        "weak_points": [],
    }
    t.update(kwargs)
    return t


class TestBasicPlacement(unittest.TestCase):
    """Topic lands on a day with room — no shift."""

    def test_basic_no_shift(self):
        today = date(2026, 6, 18)  # Thursday
        topics = [make_topic("t1", interval_days=3, score=3)]
        # 2026-06-21 is Sunday — not blocked, no existing load
        results = lc.place_topics(topics, {}, today)
        self.assertEqual(len(results), 1)
        placed = results[0][1]
        self.assertEqual(placed, date(2026, 6, 21))
        # No shift
        self.assertIsNone(results[0][2])


class TestSaturdaySkip(unittest.TestCase):
    """Raw date is Saturday — shifted to next valid day."""

    def test_saturday_skipped(self):
        # 2026-06-18 is Thursday. interval=2 → candidate 2026-06-20 = Saturday
        today = date(2026, 6, 18)
        topics = [make_topic("t1", interval_days=2, score=3)]
        results = lc.place_topics(topics, {}, today)
        placed = results[0][1]
        # Should skip Saturday, land on Sunday 2026-06-21
        self.assertEqual(placed, date(2026, 6, 21))
        self.assertIsNotNone(results[0][2])  # shifted


class TestDailyCap(unittest.TestCase):
    """Day has DAILY_CAP topics — shifted forward."""

    def test_daily_cap_shifts(self):
        today = date(2026, 6, 18)
        # Pre-fill 2026-06-21 (Sunday) with DAILY_CAP existing topics
        gp = {}
        for i in range(lc.DAILY_CAP):
            gp[f"existing-{i}"] = {
                "next_review": "2026-06-21",
                "last_score": 3,
            }
        topics = [make_topic("t1", interval_days=3, score=3)]
        # candidate = 2026-06-21, but that's full
        results = lc.place_topics(topics, gp, today)
        placed = results[0][1]
        # Should be shifted past 2026-06-21
        self.assertGreater(placed, date(2026, 6, 21))
        self.assertNotEqual(placed.weekday(), 5)  # not Saturday


class TestWeakCap(unittest.TestCase):
    """Day has WEAK_CAP weak topics (score 1 or 2), new weak topic — shifted forward."""

    def test_weak_cap_shifts_weak_topic(self):
        today = date(2026, 6, 18)
        # Pre-fill 2026-06-21 with WEAK_CAP weak entries (last_score=2, total < DAILY_CAP)
        gp = {}
        for i in range(lc.WEAK_CAP):
            gp[f"weak-{i}"] = {
                "next_review": "2026-06-21",
                "last_score": 2,
            }
        topics = [make_topic("t1", interval_days=3, score=2)]
        results = lc.place_topics(topics, gp, today)
        placed = results[0][1]
        # Weak cap hit, should shift
        self.assertGreater(placed, date(2026, 6, 21))


class TestWeakCapNotAppliedToStrong(unittest.TestCase):
    """Day has WEAK_CAP weak topics, score-3 topic — placed (total < DAILY_CAP)."""

    def test_strong_topic_placed_despite_weak_cap(self):
        today = date(2026, 6, 18)
        gp = {}
        for i in range(lc.WEAK_CAP):
            gp[f"weak-{i}"] = {
                "next_review": "2026-06-21",
                "last_score": 2,
            }
        topics = [make_topic("t1", interval_days=3, score=3)]
        results = lc.place_topics(topics, gp, today)
        placed = results[0][1]
        # Total is WEAK_CAP < DAILY_CAP, and score=3 is not weak, so placed
        self.assertEqual(placed, date(2026, 6, 21))


class TestPriorityOrdering(unittest.TestCase):
    """Score-1 topics placed before score-3 — weak slots filled first."""

    def test_weak_placed_first(self):
        today = date(2026, 6, 18)
        # 3 weak slots available on 2026-06-21
        gp = {
            "existing-weak": {
                "next_review": "2026-06-21",
                "last_score": 1,
            }
        }
        # Submit: one score-3, one score-1, both aiming at 2026-06-21
        topics = [
            make_topic("strong", interval_days=3, score=3),
            make_topic("weak", interval_days=3, score=1),
        ]
        results = lc.place_topics(topics, gp, today)

        # Results are ordered by score (sorted): weak first, then strong
        placed_keys = [(r[0]["key"], r[1]) for r in results]
        # The weak topic (score=1) should be placed first in processing order
        self.assertEqual(placed_keys[0][0], "weak")


class TestFallback(unittest.TestCase):
    """All days in 30-day window are full except one with 9 — the hard-cap
    forward search lands on the first day under cap (no over-cap fallback)."""

    def test_fallback_to_least_loaded(self):
        today = date(2026, 6, 18)
        gp = {}
        # Fill every day in the next 30 days with DAILY_CAP topics
        for offset in range(1, 35):
            d = today + timedelta(days=offset)
            if d.weekday() == 5:  # skip Saturdays (blocked anyway)
                continue
            d_str = d.isoformat()
            for i in range(lc.DAILY_CAP):
                gp[f"fill-{d_str}-{i}"] = {
                    "next_review": d_str,
                    "last_score": 3,
                }

        # But leave one day with only DAILY_CAP - 1 topics (least loaded)
        least_loaded_date = today + timedelta(days=5)
        # If it's Saturday, pick next day
        while least_loaded_date.weekday() == 5:
            least_loaded_date += timedelta(days=1)
        least_loaded_str = least_loaded_date.isoformat()
        # Remove one entry from that day
        key_to_remove = f"fill-{least_loaded_str}-{lc.DAILY_CAP - 1}"
        if key_to_remove in gp:
            del gp[key_to_remove]

        topics = [make_topic("t1", interval_days=3, score=3)]
        results = lc.place_topics(topics, gp, today)
        placed = results[0][1]
        # Should fallback to the least-loaded day
        self.assertEqual(placed, least_loaded_date)


class TestIntervalDaysPreserved(unittest.TestCase):
    """Shifted topic keeps original SM-2 interval_days, only next_review changes."""

    def test_interval_preserved_on_shift(self):
        today = date(2026, 6, 18)
        topics = [make_topic("t1", interval_days=2, score=3)]
        # candidate=Saturday, will shift
        results = lc.place_topics(topics, {}, today)
        topic_out = results[0][0]
        # interval_days should remain 2
        self.assertEqual(topic_out["interval_days"], 2)
        # But next_review (placed date) should not be Saturday
        self.assertNotEqual(results[0][1].weekday(), 5)


class TestMultipleTopicsSameSession(unittest.TestCase):
    """Second topic sees first topic's placement."""

    def test_second_sees_first(self):
        today = date(2026, 6, 18)
        # Both topics aim at same date
        # Fill existing to DAILY_CAP - 1
        gp = {}
        target = date(2026, 6, 21)
        target_str = target.isoformat()
        for i in range(lc.DAILY_CAP - 1):
            gp[f"existing-{i}"] = {
                "next_review": target_str,
                "last_score": 3,
            }

        topics = [
            make_topic("t1", interval_days=3, score=3),
            make_topic("t2", interval_days=3, score=3),
        ]
        results = lc.place_topics(topics, gp, today)

        dates = [r[1] for r in results]
        # First should land on 2026-06-21 (last free slot)
        # Second should be shifted (cap reached)
        self.assertEqual(dates[0], target)
        self.assertGreater(dates[1], target)


class TestSaturdayPlusFullSunday(unittest.TestCase):
    """Raw date Saturday, Sunday also full — searches further."""

    def test_saturday_and_full_sunday(self):
        today = date(2026, 6, 18)
        # candidate = 2026-06-20 (Saturday)
        # Sunday 2026-06-21 is full
        gp = {}
        for i in range(lc.DAILY_CAP):
            gp[f"sun-{i}"] = {
                "next_review": "2026-06-21",
                "last_score": 3,
            }

        topics = [make_topic("t1", interval_days=2, score=3)]
        results = lc.place_topics(topics, gp, today)
        placed = results[0][1]
        # Should skip Saturday (blocked) and Sunday (full) → Monday 2026-06-22
        self.assertEqual(placed, date(2026, 6, 22))


class TestExistingJSONPreserved(unittest.TestCase):
    """Topics not in session input remain unchanged in JSON."""

    def test_existing_entries_preserved(self):
        today = date(2026, 6, 18)
        existing_entry = {
            "lesson_file": "JPLessons/test.md",
            "grammar_header": "Existing",
            "next_review": "2026-06-25",
            "interval_days": 7,
            "ease": 2.5,
            "streak": 3,
            "total_reviews": 3,
            "last_score": 4,
            "weak_points": [],
        }
        gp = {"existing::point": existing_entry.copy()}
        state_data = {"grammar_points": gp}

        topics = [make_topic("new::point", interval_days=3, score=3)]
        results = lc.place_topics(topics, gp, today)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_path = Path(f.name)

        try:
            lc.merge_and_write(results, gp, tmp_path, state_data)
            with open(tmp_path) as f:
                written = json.load(f)

            # Existing entry should still be there
            self.assertIn("existing::point", written["grammar_points"])
            self.assertEqual(
                written["grammar_points"]["existing::point"]["ease"], 2.5
            )
            # New entry should also be there
            self.assertIn("new::point", written["grammar_points"])
        finally:
            tmp_path.unlink(missing_ok=True)


class TestMinimumCandidateDate(unittest.TestCase):
    """interval_days=0 → candidate becomes today+1, never today."""

    def test_zero_interval_uses_tomorrow(self):
        today = date(2026, 6, 18)  # Thursday
        topics = [make_topic("t1", interval_days=0, score=3)]
        results = lc.place_topics(topics, {}, today)
        placed = results[0][1]
        # Should be at least tomorrow
        self.assertGreaterEqual(placed, today + timedelta(days=1))


class TestCountIncludesToday(unittest.TestCase):
    """Topics already on today in JSON are counted correctly."""

    def test_today_entries_counted(self):
        today = date(2026, 6, 18)
        # Fill today with entries — they should be counted
        gp = {}
        for i in range(lc.DAILY_CAP):
            gp[f"today-{i}"] = {
                "next_review": today.isoformat(),
                "last_score": 3,
            }

        counts = lc.build_day_counts(gp, today)
        self.assertEqual(counts[today.isoformat()]["total"], lc.DAILY_CAP)


class TestErrorHandling(unittest.TestCase):
    """Malformed input → exit 1, missing state file → creates empty."""

    def test_malformed_json_exits_1(self):
        script = str(_script_dir / "load-control.py")
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_state = f.name
            json.dump({"grammar_points": {}}, f)

        try:
            result = subprocess.run(
                [sys.executable, script, "--state", tmp_state],
                input="not valid json",
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("Error", result.stderr)
        finally:
            os.unlink(tmp_state)

    def test_missing_state_creates_empty(self):
        script = str(_script_dir / "load-control.py")
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = os.path.join(tmpdir, "nonexistent.json")
            topic = make_topic("t1", interval_days=3, score=3)
            result = subprocess.run(
                [
                    sys.executable, script,
                    "--state", state_path,
                    "--today", "2026-06-18",
                ],
                input=json.dumps([topic]),
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0)
            # State file should now exist
            self.assertTrue(os.path.exists(state_path))
            with open(state_path) as f:
                data = json.load(f)
            self.assertIn("t1", data["grammar_points"])

    def test_empty_stdin_exits_1(self):
        script = str(_script_dir / "load-control.py")
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_state = f.name
            json.dump({"grammar_points": {}}, f)

        try:
            result = subprocess.run(
                [sys.executable, script, "--state", tmp_state],
                input="",
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1)
        finally:
            os.unlink(tmp_state)

    def test_missing_key_field_exits_1(self):
        script = str(_script_dir / "load-control.py")
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_state = f.name
            json.dump({"grammar_points": {}}, f)

        try:
            result = subprocess.run(
                [sys.executable, script, "--state", tmp_state],
                input=json.dumps([{"score": 3}]),  # no 'key' field
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("missing 'key'", result.stderr)
        finally:
            os.unlink(tmp_state)


class TestIsBlocked(unittest.TestCase):
    """Verify Saturday detection."""

    def test_saturday_blocked(self):
        # 2026-06-20 is Saturday
        self.assertTrue(lc.is_blocked(date(2026, 6, 20)))

    def test_sunday_not_blocked(self):
        self.assertFalse(lc.is_blocked(date(2026, 6, 21)))

    def test_friday_not_blocked(self):
        self.assertFalse(lc.is_blocked(date(2026, 6, 19)))


class TestLoadRules(unittest.TestCase):
    """Tests for load_rules(): file loading, defaults, and error handling."""

    def test_valid_rules_file(self):
        """A complete JSON rules file loads all values into Config."""
        rules = {
            "DAILY_CAP": 8,
            "WEAK_CAP": 2,
            "BLOCKED_WEEKDAY": 6,
            "SEARCH_WINDOW": 14,
            "holidays_file": ".cowork/progress/my-holidays.json",
        }
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump(rules, f)
            tmp_path = f.name

        try:
            config = lc.load_rules(tmp_path)
            self.assertEqual(config.daily_cap, 8)
            self.assertEqual(config.weak_cap, 2)
            self.assertEqual(config.blocked_weekday, 6)
            self.assertEqual(config.search_window, 14)
            self.assertEqual(config.holidays_file, ".cowork/progress/my-holidays.json")
        finally:
            os.unlink(tmp_path)

    def test_missing_file_returns_defaults_with_warning(self):
        """Missing rules file returns Config() defaults and prints warning to stderr."""
        import io
        from contextlib import redirect_stderr

        nonexistent = os.path.join(tempfile.gettempdir(), "no-such-rules-file.json")
        # Ensure it doesn't exist
        if os.path.exists(nonexistent):
            os.unlink(nonexistent)

        captured = io.StringIO()
        with redirect_stderr(captured):
            config = lc.load_rules(nonexistent)

        defaults = lc.Config()
        self.assertEqual(config.daily_cap, defaults.daily_cap)
        self.assertEqual(config.weak_cap, defaults.weak_cap)
        self.assertEqual(config.blocked_weekday, defaults.blocked_weekday)
        self.assertEqual(config.search_window, defaults.search_window)
        self.assertEqual(config.holidays_file, defaults.holidays_file)
        self.assertIn("Warning", captured.getvalue())

    def test_malformed_json_exits_1(self):
        """Malformed JSON in rules file causes sys.exit(1)."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            f.write("this is not valid json {{{")
            tmp_path = f.name

        try:
            with self.assertRaises(SystemExit) as cm:
                lc.load_rules(tmp_path)
            self.assertEqual(cm.exception.code, 1)
        finally:
            os.unlink(tmp_path)

    def test_missing_key_uses_default(self):
        """JSON with only DAILY_CAP — other keys use Config() defaults."""
        rules = {"DAILY_CAP": 15}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump(rules, f)
            tmp_path = f.name

        try:
            config = lc.load_rules(tmp_path)
            defaults = lc.Config()
            # DAILY_CAP was overridden
            self.assertEqual(config.daily_cap, 15)
            # All other keys should be defaults
            self.assertEqual(config.weak_cap, defaults.weak_cap)
            self.assertEqual(config.blocked_weekday, defaults.blocked_weekday)
            self.assertEqual(config.search_window, defaults.search_window)
            self.assertEqual(config.holidays_file, defaults.holidays_file)
        finally:
            os.unlink(tmp_path)


class TestSummaryLineSaturdayShift(unittest.TestCase):
    """Summary line includes ', Saturday' label when raw date is a Saturday."""

    def test_saturday_shift_label(self):
        today = date(2026, 6, 18)  # Thursday
        config = lc.Config()       # blocked_weekday=5 (Saturday)
        # interval=2 → candidate = 2026-06-20 (Saturday) → shifted
        topics = [make_topic("sat-topic", interval_days=2, score=3)]
        results = lc.place_topics(topics, {}, today, config)

        # Confirm the topic was shifted from Saturday
        self.assertIsNotNone(results[0][2])  # raw_date present = shifted
        self.assertEqual(results[0][2], date(2026, 6, 20))  # the Saturday

        # Now call merge_and_write and inspect summary lines
        gp = {}
        state_data = {"grammar_points": gp}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_path = Path(f.name)

        try:
            summary = lc.merge_and_write(results, gp, tmp_path, state_data, config)
            self.assertEqual(len(summary), 1)
            self.assertIn("(shifted from 2026-06-20, Saturday)", summary[0])
        finally:
            tmp_path.unlink(missing_ok=True)


class TestSummaryLineHolidayShift(unittest.TestCase):
    """Summary line includes ', holiday' label when raw date is a holiday."""

    def test_holiday_shift_label(self):
        today = date(2026, 6, 18)  # Thursday
        # 2026-06-21 is Sunday — not blocked by weekday, but we mark it as holiday
        holiday_date = date(2026, 6, 21)
        config = lc.Config(holidays={holiday_date})

        # interval=3 → candidate = 2026-06-21 (Sunday, our holiday)
        # is_blocked() blocks holidays, so the topic shifts forward.
        # Capacity fill ensures the shift is recorded as coming from the holiday date.
        gp = {}
        for i in range(lc.DAILY_CAP):
            gp[f"fill-{i}"] = {
                "next_review": "2026-06-21",
                "last_score": 3,
            }

        topics = [make_topic("hol-topic", interval_days=3, score=3)]
        results = lc.place_topics(topics, gp, today, config)

        # The raw_date should be the holiday (2026-06-21) and it was shifted
        self.assertIsNotNone(results[0][2])
        self.assertEqual(results[0][2], holiday_date)

        # Now call merge_and_write — the label should say ', holiday'
        state_data = {"grammar_points": gp}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_path = Path(f.name)

        try:
            summary = lc.merge_and_write(results, gp, tmp_path, state_data, config)
            self.assertEqual(len(summary), 1)
            self.assertIn("(shifted from 2026-06-21, holiday)", summary[0])
        finally:
            tmp_path.unlink(missing_ok=True)


class TestSummaryLineCapacityOnlyShift(unittest.TestCase):
    """Summary line has NO trailing label when shift is due to capacity only."""

    def test_capacity_shift_no_label(self):
        today = date(2026, 6, 18)  # Thursday
        config = lc.Config()
        # interval=3 → candidate = 2026-06-21 (Sunday — not Saturday, not holiday)
        # Fill Sunday to capacity so the topic shifts
        gp = {}
        for i in range(lc.DAILY_CAP):
            gp[f"fill-{i}"] = {
                "next_review": "2026-06-21",
                "last_score": 3,
            }

        topics = [make_topic("cap-topic", interval_days=3, score=3)]
        results = lc.place_topics(topics, gp, today, config)

        # The topic was shifted from Sunday (not Sat, not holiday)
        self.assertIsNotNone(results[0][2])
        self.assertEqual(results[0][2], date(2026, 6, 21))  # Sunday

        # merge_and_write should produce label WITHOUT ', Saturday' or ', holiday'
        state_data = {"grammar_points": gp}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_path = Path(f.name)

        try:
            summary = lc.merge_and_write(results, gp, tmp_path, state_data, config)
            self.assertEqual(len(summary), 1)
            self.assertIn("(shifted from 2026-06-21)", summary[0])
            self.assertNotIn("Saturday", summary[0])
            self.assertNotIn("holiday", summary[0])
        finally:
            tmp_path.unlink(missing_ok=True)


class TestHolidayBlocked(unittest.TestCase):
    """A date in the holidays set returns is_blocked = True."""

    def test_holiday_date_is_blocked(self):
        # 2026-07-04 is Saturday, pick a non-Saturday holiday to isolate the test
        # 2026-12-25 is Friday
        holiday = date(2026, 12, 25)
        config = lc.Config(holidays={holiday})
        self.assertTrue(lc.is_blocked(holiday, config))

    def test_weekday_holiday_is_blocked(self):
        # 2026-06-23 is Tuesday — not blocked by weekday, but marked holiday
        holiday = date(2026, 6, 23)
        config = lc.Config(holidays={holiday})
        self.assertTrue(lc.is_blocked(holiday, config))


class TestNonHolidayNotBlocked(unittest.TestCase):
    """A regular weekday not in the holidays set returns is_blocked = False."""

    def test_regular_weekday_not_blocked(self):
        # 2026-06-23 is Tuesday — not Saturday, not in holidays
        config = lc.Config(holidays=set())
        self.assertFalse(lc.is_blocked(date(2026, 6, 23), config))

    def test_weekday_with_other_holidays_not_blocked(self):
        # 2026-06-23 is Tuesday, holidays contain other dates but not this one
        config = lc.Config(holidays={date(2026, 12, 25), date(2026, 1, 1)})
        self.assertFalse(lc.is_blocked(date(2026, 6, 23), config))


class TestSaturdayPlusHoliday(unittest.TestCase):
    """Saturday that is also a holiday — still blocked, no double-counting issue."""

    def test_saturday_and_holiday_still_blocked(self):
        # 2026-07-04 is Saturday
        saturday_holiday = date(2026, 7, 4)
        config = lc.Config(holidays={saturday_holiday})
        self.assertTrue(lc.is_blocked(saturday_holiday, config))

    def test_saturday_holiday_in_placement_skips(self):
        # Topic candidate lands on Saturday that is also a holiday — skipped once
        today = date(2026, 7, 2)  # Thursday
        saturday_holiday = date(2026, 7, 4)  # Saturday + holiday
        config = lc.Config(holidays={saturday_holiday})
        topics = [make_topic("t1", interval_days=2, score=3)]
        # candidate = 2026-07-04 (Saturday + holiday) → should skip to Sunday 2026-07-05
        results = lc.place_topics(topics, {}, today, config)
        placed = results[0][1]
        self.assertEqual(placed, date(2026, 7, 5))  # Sunday


class TestHolidaySkipInPlacement(unittest.TestCase):
    """Topic candidate falls on a holiday, gets shifted forward."""

    def test_placement_skips_holiday(self):
        today = date(2026, 6, 18)  # Thursday
        # Mark 2026-06-21 (Sunday) as holiday
        holiday = date(2026, 6, 21)
        config = lc.Config(holidays={holiday})

        # interval=3 → candidate = 2026-06-21 (holiday) → should skip to Monday 2026-06-22
        topics = [make_topic("t1", interval_days=3, score=3)]
        results = lc.place_topics(topics, {}, today, config)
        placed = results[0][1]
        self.assertEqual(placed, date(2026, 6, 22))
        # raw_date recorded as the holiday
        self.assertEqual(results[0][2], holiday)


class TestConsecutiveHolidays(unittest.TestCase):
    """Consecutive holidays (e.g. Dec 31 + Jan 1) — topic skips both."""

    def test_skips_consecutive_holidays(self):
        today = date(2026, 12, 29)  # Tuesday
        # Mark Dec 31 (Thursday) and Jan 1 (Friday) as holidays
        holidays = {date(2026, 12, 31), date(2027, 1, 1)}
        config = lc.Config(holidays=holidays)

        # interval=2 → candidate = 2026-12-31 (Thu, holiday) → Jan 1 (Fri, holiday)
        # → Jan 2 (Sat, blocked weekday) → lands on Jan 3 (Sun)
        topics = [make_topic("t1", interval_days=2, score=3)]
        results = lc.place_topics(topics, {}, today, config)
        placed = results[0][1]
        self.assertEqual(placed, date(2027, 1, 3))

    def test_skips_holiday_plus_saturday(self):
        # Holiday on Friday, Saturday follows — both blocked, land on Sunday
        today = date(2026, 6, 16)  # Tuesday
        holiday_friday = date(2026, 6, 19)  # Friday = holiday
        config = lc.Config(holidays={holiday_friday})

        # interval=3 → candidate = 2026-06-19 (Friday, holiday) → Saturday (blocked) → Sunday 2026-06-21
        topics = [make_topic("t1", interval_days=3, score=3)]
        results = lc.place_topics(topics, {}, today, config)
        placed = results[0][1]
        self.assertEqual(placed, date(2026, 6, 21))


class TestEmptyHolidaysFile(unittest.TestCase):
    """Empty holidays file — no dates blocked beyond the regular weekday."""

    def test_empty_array_returns_empty_set(self):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump([], f)
            tmp_path = f.name

        try:
            holidays = lc.load_holidays(tmp_path)
            self.assertEqual(holidays, set())
        finally:
            os.unlink(tmp_path)

    def test_empty_holidays_no_extra_blocking(self):
        """With an empty holidays file, only Saturday is blocked."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump([], f)
            tmp_path = f.name

        try:
            holidays = lc.load_holidays(tmp_path)
            config = lc.Config(holidays=holidays)
            # Wednesday 2026-06-24 should NOT be blocked
            self.assertFalse(lc.is_blocked(date(2026, 6, 24), config))
            # Saturday 2026-06-20 should still be blocked
            self.assertTrue(lc.is_blocked(date(2026, 6, 20), config))
        finally:
            os.unlink(tmp_path)


class TestMissingHolidaysFile(unittest.TestCase):
    """Missing holidays file — treated as empty, no error."""

    def test_missing_file_returns_empty_set(self):
        nonexistent = os.path.join(tempfile.gettempdir(), "no-such-holidays.json")
        if os.path.exists(nonexistent):
            os.unlink(nonexistent)

        holidays = lc.load_holidays(nonexistent)
        self.assertEqual(holidays, set())

    def test_missing_file_no_exception(self):
        """Calling load_holidays on a missing file does not raise any exception."""
        nonexistent = os.path.join(tempfile.gettempdir(), "definitely-missing-holidays.json")
        if os.path.exists(nonexistent):
            os.unlink(nonexistent)

        # Should not raise
        try:
            lc.load_holidays(nonexistent)
        except Exception as e:
            self.fail(f"load_holidays raised {type(e).__name__}: {e}")


class TestMalformedHolidaysFile(unittest.TestCase):
    """Malformed holidays file — graceful degradation, empty set returned."""

    def test_invalid_json_returns_empty_set(self):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            f.write("this is not valid json {{{")
            tmp_path = f.name

        try:
            holidays = lc.load_holidays(tmp_path)
            self.assertEqual(holidays, set())
        finally:
            os.unlink(tmp_path)

    def test_non_array_json_returns_empty_set(self):
        """JSON file contains an object instead of an array."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump({"not": "an array"}, f)
            tmp_path = f.name

        try:
            holidays = lc.load_holidays(tmp_path)
            self.assertEqual(holidays, set())
        finally:
            os.unlink(tmp_path)

    def test_mixed_valid_invalid_entries(self):
        """Array with some valid dates and some invalid entries — valid ones kept, invalid skipped."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump(["2026-12-25", "not-a-date", 42, "2027-01-01"], f)
            tmp_path = f.name

        try:
            holidays = lc.load_holidays(tmp_path)
            self.assertEqual(len(holidays), 2)
            self.assertIn(date(2026, 12, 25), holidays)
            self.assertIn(date(2027, 1, 1), holidays)
        finally:
            os.unlink(tmp_path)


class TestMergeWriteOnlyChangesDate(unittest.TestCase):
    """merge_and_write should only update next_review — never overwrite SM-2 fields."""

    def test_interval_days_not_overwritten_by_input(self):
        """Existing entry has interval_days=6. Input sends interval_days=1.
        After merge_and_write, persisted interval_days must remain 6."""
        today = date(2026, 6, 18)
        existing_entry = {
            "lesson_file": "JPLessons/Udemy/N4/Grammar/UN4GL5.md",
            "grammar_header": "いこうけい Group 1",
            "last_reviewed": "2026-06-14",
            "next_review": "2026-06-20",
            "interval_days": 6,
            "ease": 2.35,
            "streak": 4,
            "total_reviews": 4,
            "last_score": 4,
            "weak_points": [],
        }
        gp = {"UN4GL5::ikoukei-group-1": existing_entry.copy()}
        state_data = {"grammar_points": gp}

        topics = [make_topic(
            "UN4GL5::ikoukei-group-1",
            interval_days=1, score=4,
            ease=2.35, streak=4, total_reviews=4,
        )]
        results = lc.place_topics(topics, gp, today)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_path = Path(f.name)

        try:
            lc.merge_and_write(results, gp, tmp_path, state_data)
            with open(tmp_path) as f:
                written = json.load(f)

            entry = written["grammar_points"]["UN4GL5::ikoukei-group-1"]
            # next_review should have changed (placed by load control)
            self.assertNotEqual(entry["next_review"], "2026-06-20")
            # interval_days must NOT be overwritten — should remain 6
            self.assertEqual(entry["interval_days"], 6)
            # ease must NOT be overwritten
            self.assertEqual(entry["ease"], 2.35)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_sm2_fields_preserved_for_new_session_topic(self):
        """Even for normal sessions, existing SM-2 fields should not be
        corrupted if the input happens to differ from state."""
        today = date(2026, 6, 18)
        existing_entry = {
            "lesson_file": "JPLessons/test.md",
            "grammar_header": "Test Point",
            "last_reviewed": "2026-06-15",
            "next_review": "2026-06-18",
            "interval_days": 4,
            "ease": 2.5,
            "streak": 2,
            "total_reviews": 3,
            "last_score": 3,
            "weak_points": [],
        }
        gp = {"test::point": existing_entry.copy()}
        state_data = {"grammar_points": gp}

        topics = [make_topic(
            "test::point",
            interval_days=10, score=3,
            ease=2.5, streak=3, total_reviews=4,
        )]
        results = lc.place_topics(topics, gp, today)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_path = Path(f.name)

        try:
            lc.merge_and_write(results, gp, tmp_path, state_data)
            with open(tmp_path) as f:
                written = json.load(f)

            entry = written["grammar_points"]["test::point"]
            # next_review should be updated by load control
            self.assertNotEqual(entry["next_review"], "2026-06-18")
            # SM-2 fields should come from EXISTING state, not input
            self.assertEqual(entry["interval_days"], 4)
            self.assertEqual(entry["streak"], 2)
            self.assertEqual(entry["total_reviews"], 3)
        finally:
            tmp_path.unlink(missing_ok=True)


class TestIdentityFieldsNotOverwritten(unittest.TestCase):
    """merge_and_write should never overwrite lesson_file/grammar_header for
    an existing entry — those are identity fields, set only at creation."""

    def test_identity_fields_preserved_on_existing_entry(self):
        """Existing entry has lesson_file='old/path.md', grammar_header='Old
        Header'. Input sends different values for both. After
        merge_and_write, persisted lesson_file/grammar_header must remain
        the original values."""
        today = date(2026, 6, 18)
        existing_entry = {
            "lesson_file": "old/path.md",
            "grammar_header": "Old Header",
            "last_reviewed": "2026-06-14",
            "next_review": "2026-06-20",
            "interval_days": 6,
            "ease": 2.35,
            "streak": 4,
            "total_reviews": 4,
            "last_score": 4,
            "weak_points": [],
        }
        gp = {"test::identity-point": existing_entry.copy()}
        state_data = {"grammar_points": gp}

        topics = [make_topic(
            "test::identity-point",
            interval_days=1, score=4,
            lesson_file="grammar-index/grammar/new-path.md",
            grammar_header="New Header",
        )]
        results = lc.place_topics(topics, gp, today)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            tmp_path = Path(f.name)

        try:
            lc.merge_and_write(results, gp, tmp_path, state_data)
            with open(tmp_path) as f:
                written = json.load(f)

            entry = written["grammar_points"]["test::identity-point"]
            # next_review should have changed (placed by load control)
            self.assertNotEqual(entry["next_review"], "2026-06-20")
            # lesson_file/grammar_header must NOT be overwritten
            self.assertEqual(entry["lesson_file"], "old/path.md")
            self.assertEqual(entry["grammar_header"], "Old Header")
        finally:
            tmp_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Per-use-case SRS entries (Plans/practice-grammar-per-use-case-srs-plan.md)
# ---------------------------------------------------------------------------

THREE_UC = "# P\n\n## 1. Alpha\na\n\n## 2. Beta\nb\n\n## 3. Gamma\nc\n"


def make_vault(files: dict) -> Path:
    """Temp vault with .cowork/progress/ and the given relative files."""
    root = Path(tempfile.mkdtemp())
    (root / ".cowork" / "progress").mkdir(parents=True)
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def run_merge(topics, gp, today=date(2026, 6, 18), config=None):
    """place_topics + merge_and_write into a temp file; returns (written, lines)."""
    state_data = {"grammar_points": gp}
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        tmp = Path(f.name)
    try:
        results = lc.place_topics(topics, gp, today, config)
        lines = lc.merge_and_write(results, gp, tmp, state_data, config)
        with open(tmp) as f:
            return json.load(f), lines
    finally:
        tmp.unlink(missing_ok=True)


class TestNewEntryWhitelist(unittest.TestCase):

    def test_identity_fields_copied_on_new_entry(self):
        topic = make_topic(
            "P::alpha", use_case_id="alpha", use_case_label="Alpha",
            anchor={"type": "h2-numbered", "text": "Alpha"}, parent_id="P",
            legacy_split=True, also_lessons=["UN5GL1"], retires=[],
        )
        written, _ = run_merge([topic], {})
        e = written["grammar_points"]["P::alpha"]
        self.assertEqual(e["use_case_id"], "alpha")
        self.assertEqual(e["use_case_label"], "Alpha")
        self.assertEqual(e["anchor"]["text"], "Alpha")
        self.assertEqual(e["parent_id"], "P")
        self.assertTrue(e["legacy_split"])
        self.assertEqual(e["also_lessons"], ["UN5GL1"])
        self.assertNotIn("retires", e)

    def test_identity_backfill_only_when_absent(self):
        gp = {
            "K::a": {"lesson_file": "f.md", "grammar_header": "H", "next_review": "2026-06-18",
                     "interval_days": 3, "ease": 2.5, "streak": 2, "use_case_label": "Stored"},
        }
        topic = make_topic("K::a", use_case_id="a", use_case_label="Other",
                           anchor={"type": "lesson-h3", "text": "A"}, ease=9.9)
        written, _ = run_merge([topic], gp)
        e = written["grammar_points"]["K::a"]
        self.assertEqual(e["use_case_id"], "a")                 # backfilled
        self.assertEqual(e["anchor"]["type"], "lesson-h3")      # backfilled
        self.assertEqual(e["use_case_label"], "Stored")         # not overwritten
        self.assertEqual(e["ease"], 2.5)                        # SM-2 untouched


class TestRetire(unittest.TestCase):

    def parent_gp(self):
        return {"P": {"lesson_file": "f.md", "grammar_header": "H", "next_review": "2026-06-18",
                      "interval_days": 5, "ease": 2.5, "streak": 2}}

    def test_retire_success(self):
        gp = self.parent_gp()
        topics = [
            make_topic("P::a", use_case_id="a", parent_id="P", retires=["P"]),
            make_topic("P::b", use_case_id="b", parent_id="P"),
        ]
        written, lines = run_merge(topics, gp)
        self.assertNotIn("P", written["grammar_points"])
        self.assertIn("P::a", written["grammar_points"])
        self.assertIn("retired P → 2 children", lines)

    def test_children_by_parent_id_only(self):
        gp = self.parent_gp()
        topics = [make_topic("X::a", parent_id="P", retires=["P"])]
        written, lines = run_merge(topics, gp)
        self.assertNotIn("P", written["grammar_points"])

    def _assert_refused(self, topics, gp):
        state_data = {"grammar_points": gp}
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(state_data, f)
            tmp = Path(f.name)
        before = tmp.read_text()
        try:
            results = lc.place_topics(topics, gp, date(2026, 6, 18))
            with self.assertRaises(lc.RetireError):
                lc.merge_and_write(results, gp, tmp, state_data)
            self.assertEqual(tmp.read_text(), before)
        finally:
            tmp.unlink(missing_ok=True)

    def test_refuse_retired_key_is_input_key(self):
        gp = self.parent_gp()
        self._assert_refused([make_topic("P", retires=["P"])], gp)

    def test_refuse_retired_key_missing(self):
        self._assert_refused([make_topic("Q::a", parent_id="Q", retires=["Q"])], {})

    def test_refuse_no_children(self):
        gp = self.parent_gp()
        self._assert_refused([make_topic("other", retires=["P"])], gp)

    def test_cli_refusal_exit_1_no_write(self):
        root = make_vault({})
        state = root / ".cowork" / "progress" / "grammar-state.json"
        state.write_text(json.dumps({"grammar_points": self.parent_gp()}))
        before = state.read_text()
        r = subprocess.run(
            [sys.executable, str(_script_dir / "load-control.py"), "--state", str(state),
             "--rules", "/nonexistent", "--today", "2026-06-18"],
            input=json.dumps([make_topic("other", retires=["P"])]),
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 1)
        self.assertEqual(state.read_text(), before)

    def test_retiring_key_excluded_from_day_counts(self):
        today = date(2026, 6, 18)
        d = "2026-06-21"
        gp = {f"f{i}": {"next_review": d, "last_score": 3} for i in range(lc.DAILY_CAP - 1)}
        gp["P"] = {"next_review": d, "last_score": 3, "lesson_file": "f.md"}
        topics = [make_topic("P::a", parent_id="P", interval_days=3, retires=["P"])]
        results = lc.place_topics(topics, gp, today)
        self.assertEqual(results[0][1], date(2026, 6, 21))


class TestTopLevelKeysPreserved(unittest.TestCase):

    def test_key_aliases_preserved(self):
        gp = {}
        state_data = {"grammar_points": gp, "key_aliases": {"old": "new"}}
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            tmp = Path(f.name)
        try:
            results = lc.place_topics([make_topic("t")], gp, date(2026, 6, 18))
            lc.merge_and_write(results, gp, tmp, state_data)
            written = json.loads(tmp.read_text())
            self.assertEqual(written["key_aliases"], {"old": "new"})
        finally:
            tmp.unlink(missing_ok=True)


class TestEntryWeight(unittest.TestCase):

    def setUp(self):
        self.root = make_vault({
            "grammar-index/grammar/three.md": THREE_UC,
            "grammar-index/grammar/one.md": "# P\n\n## Structure\nx\n",
        })
        lc._weight_cache.clear()

    def test_weights(self):
        r = self.root
        self.assertEqual(lc.entry_weight("k", {"lesson_file": "grammar-index/grammar/three.md"}, {}, r), 3)
        self.assertEqual(lc.entry_weight("k", {"lesson_file": "grammar-index/grammar/one.md"}, {}, r), 1)
        self.assertEqual(lc.entry_weight("k", {"lesson_file": "grammar-index/grammar/three.md",
                                               "use_case_id": "alpha"}, {}, r), 1)
        self.assertEqual(lc.entry_weight("k", {"lesson_file": "grammar-index/grammar/three.md",
                                               "legacy_split": True}, {}, r), 1)
        self.assertEqual(lc.entry_weight("k", {"lesson_file": "JPLessons/x.md"}, {}, r), 1)
        self.assertEqual(lc.entry_weight("k", {"lesson_file": "grammar-index/grammar/three.md"}, {}, None), 1)

    def test_missing_file_weight_1(self):
        self.assertEqual(
            lc.entry_weight("k", {"lesson_file": "grammar-index/grammar/missing.md"}, {}, self.root), 1)

    def test_legacy_entry_fills_three_slots(self):
        cfg = lc.Config(vault_root=self.root)
        gp = {"L": {"lesson_file": "grammar-index/grammar/three.md", "next_review": "2026-06-21",
                    "last_score": 3}}
        counts = lc.build_day_counts(gp, date(2026, 6, 18), cfg)
        self.assertEqual(counts["2026-06-21"]["total"], 3)

    def test_weighted_placement_respects_cap(self):
        cfg = lc.Config(daily_cap=10, weak_cap=4, vault_root=self.root)
        today = date(2026, 6, 18)
        gp = {f"f{i}": {"next_review": "2026-06-21", "last_score": 3} for i in range(8)}
        topics = [make_topic("L", interval_days=3,
                             lesson_file="grammar-index/grammar/three.md")]
        results = lc.place_topics(topics, gp, today, cfg)
        # 8 + 3 > 10 -> next day
        self.assertEqual(results[0][1], date(2026, 6, 22))

    def test_weak_weighting(self):
        cfg = lc.Config(daily_cap=10, weak_cap=4, vault_root=self.root)
        today = date(2026, 6, 18)
        gp = {f"w{i}": {"next_review": "2026-06-21", "last_score": 1} for i in range(2)}
        topics = [make_topic("L", interval_days=3, score=1,
                             lesson_file="grammar-index/grammar/three.md")]
        results = lc.place_topics(topics, gp, today, cfg)
        # weak 2 + 3 > 4 -> next day
        self.assertEqual(results[0][1], date(2026, 6, 22))
        counts = lc.build_day_counts(
            {"L": {"lesson_file": "grammar-index/grammar/three.md",
                   "next_review": "2026-06-22", "last_score": 2}}, today, cfg)
        self.assertEqual(counts["2026-06-22"]["weak"], 3)

    def test_heavier_than_cap_goes_on_empty_day(self):
        cfg = lc.Config(daily_cap=2, vault_root=self.root)
        today = date(2026, 6, 18)
        gp = {"f": {"next_review": "2026-06-21", "last_score": 3}}
        topics = [make_topic("L", interval_days=3,
                             lesson_file="grammar-index/grammar/three.md")]
        results = lc.place_topics(topics, gp, today, cfg)
        self.assertEqual(results[0][1], date(2026, 6, 22))

    def test_vault_root_derived_from_state(self):
        state = self.root / ".cowork" / "progress" / "grammar-state.json"
        self.assertEqual(lc.derive_vault_root(state), self.root.resolve())
        self.assertIsNone(lc.derive_vault_root(Path("/tmp/x/state.json")))


class TestHardCapNoFallback(unittest.TestCase):

    def test_beyond_window_never_over_cap(self):
        today = date(2026, 6, 18)
        gp = {}
        for offset in range(1, 60):
            d = (today + timedelta(days=offset)).isoformat()
            for i in range(lc.DAILY_CAP):
                gp[f"fill-{d}-{i}"] = {"next_review": d, "last_score": 3}
        results = lc.place_topics([make_topic("t1", interval_days=3)], gp, today)
        placed = results[0][1]
        self.assertGreaterEqual(placed, today + timedelta(days=60))
        self.assertNotEqual(placed.weekday(), 5)


def write_vault_state(root, gp):
    state = root / ".cowork" / "progress" / "grammar-state.json"
    state.write_text(json.dumps({"grammar_points": gp}, ensure_ascii=False, indent=2))
    return state


def run_respread(state, today, *extra, holidays=None):
    rules = state.parent / "rules.json"
    hol = state.parent / "holidays.json"
    hol.write_text(json.dumps(holidays or []))
    rules.write_text(json.dumps({"DAILY_CAP": 10, "WEAK_CAP": 4, "holidays_file": str(hol)}))
    return subprocess.run(
        [sys.executable, str(_script_dir / "load-control.py"), "--state", str(state),
         "--rules", str(rules), "--today", today, "--respread-overdue", *extra],
        capture_output=True, text=True,
    )


class TestRespreadOverdue(unittest.TestCase):

    def setUp(self):
        lc._weight_cache.clear()
        self.root = make_vault({"grammar-index/grammar/three.md": THREE_UC})
        self.gp = {}
        for i in range(25):
            self.gp[f"o{i:02d}"] = {
                "next_review": (date(2026, 6, 1) + timedelta(days=i % 10)).isoformat(),
                "interval_days": 7, "ease": 2.4, "streak": 3, "total_reviews": 4,
                "score": 3, "last_score": 1 if i % 3 == 0 else 3, "weak_points": ["x"],
            }
        self.gp["legacy"] = {"lesson_file": "grammar-index/grammar/three.md",
                             "next_review": "2026-05-01", "last_score": 4, "interval_days": 3}
        self.gp["future"] = {"next_review": "2026-06-30", "last_score": 3}

    def test_dry_run_writes_nothing(self):
        state = write_vault_state(self.root, self.gp)
        before = state.read_text()
        r = run_respread(state, "2026-06-18", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Last placement date:", r.stdout)
        self.assertEqual(state.read_text(), before)

    def test_only_next_review_changes(self):
        state = write_vault_state(self.root, self.gp)
        r = run_respread(state, "2026-06-18")
        self.assertEqual(r.returncode, 0, r.stderr)
        after = json.loads(state.read_text())["grammar_points"]
        for k, e in self.gp.items():
            a = after[k]
            moved = ("next_review", "placed_weight")
            self.assertEqual({f: v for f, v in a.items() if f not in moved},
                             {f: v for f, v in e.items() if f not in moved})
            if k != "future":
                self.assertGreater(a["next_review"], "2026-06-18")
        self.assertEqual(after["future"]["next_review"], "2026-06-30")

    def test_caps_saturdays_holidays(self):
        holidays = ["2026-06-19", "2026-06-22"]
        cfg = lc.Config(vault_root=self.root, holidays={date.fromisoformat(h) for h in holidays})
        moves, per_day = lc.respread_overdue(self.gp, date(2026, 6, 18), cfg)
        self.assertEqual(len(moves), 26)
        final = dict(self.gp)
        final = {k: dict(v) for k, v in self.gp.items()}
        for k, _, new, _w in moves:
            final[k]["next_review"] = new.isoformat()
        counts = lc.build_day_counts(final, date(2026, 6, 18), cfg)
        for d_str, c in counts.items():
            self.assertLessEqual(c["total"], cfg.daily_cap, d_str)
            self.assertLessEqual(c["weak"], cfg.weak_cap, d_str)
            d = date.fromisoformat(d_str)
            self.assertNotEqual(d.weekday(), 5)
            self.assertNotIn(d_str, holidays)
        # legacy whole-topic (most overdue) placed first and weighs 3
        self.assertEqual(moves[0][0], "legacy")
        self.assertEqual(per_day[moves[0][2].isoformat()]["exercises"] >= 3, True)

    def test_most_overdue_first_ties_by_key(self):
        cfg = lc.Config(vault_root=self.root)
        moves, _ = lc.respread_overdue(self.gp, date(2026, 6, 18), cfg)
        order = [m[0] for m in moves]
        olds = [m[1] for m in moves]
        self.assertEqual(olds, sorted(olds))
        self.assertEqual(order[1:3], ["o00", "o10"])

    def test_dry_run_flag_requires_respread(self):
        state = write_vault_state(self.root, {})
        r = subprocess.run(
            [sys.executable, str(_script_dir / "load-control.py"), "--state", str(state),
             "--dry-run"], input="[]", capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)


# ===========================================================================
# Follow-up fixes (Plans/practice-grammar-per-use-case-srs-followup-plan.md)
# ===========================================================================

LC_SCRIPT = str(_script_dir / "load-control.py")
SM2_FIELDS = ("interval_days", "ease", "streak", "total_reviews", "last_score",
              "last_reviewed", "score", "weak_points")


def merge_into_file(topics, state_data, today=date(2026, 6, 18), config=None):
    """Write state_data to a temp file, run place_topics + merge_and_write.
    Returns (tmp_path, before_text, lines_or_exception)."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(state_data, f, ensure_ascii=False)
        tmp = Path(f.name)
    before = tmp.read_text()
    gp = state_data["grammar_points"]
    try:
        results = lc.place_topics(topics, gp, today, config)
        lines = lc.merge_and_write(results, gp, tmp, state_data, config)
    except (lc.RetireError, lc.DuplicateError, lc.AliasError) as e:
        lines = e
    return tmp, before, lines


def run_cli(state, *args, stdin=None, cwd=None):
    return subprocess.run(
        [sys.executable, LC_SCRIPT, "--state", str(state), *args],
        input=stdin, capture_output=True, text=True, cwd=cwd,
    )


def child(parent, uc, lesson_file="grammar-index/grammar/p.md", **kw):
    e = {"lesson_file": lesson_file, "grammar_header": "H", "next_review": "2026-06-25",
         "interval_days": 4, "ease": 2.5, "streak": 1, "total_reviews": 2,
         "last_score": 3, "use_case_id": uc, "parent_id": parent}
    e.update(kw)
    return e


class TestRetireSurvivors(unittest.TestCase):
    """(1) Re-split / legacy-group retire check."""

    def test_resplit_with_new_siblings_succeeds(self):
        gp = {"P::old-a": child("P", "old-a")}
        topics = [
            make_topic("P::x", use_case_id="x", parent_id="P", retires=["P::old-a"],
                       lesson_file="grammar-index/grammar/p.md"),
            make_topic("P::y", use_case_id="y", parent_id="P",
                       lesson_file="grammar-index/grammar/p.md"),
        ]
        written, lines = run_merge(topics, gp)
        self.assertNotIn("P::old-a", written["grammar_points"])
        self.assertIn("retired P::old-a → 2 children", lines)

    def test_resplit_without_sibling_refused(self):
        gp = {"P::old-a": child("P", "old-a")}
        tmp, before, res = merge_into_file(
            [make_topic("other", retires=["P::old-a"])], {"grammar_points": gp})
        try:
            self.assertIsInstance(res, lc.RetireError)
            self.assertEqual(tmp.read_text(), before)
        finally:
            tmp.unlink(missing_ok=True)

    def test_legacy_resplit_succeeds(self):
        lf = "grammar-index/grammar/stem.md"
        gp = {"UN4GL9::stem::a": {"lesson_file": lf, "grammar_header": "H", "legacy_split": True,
                                  "parent_id": None, "next_review": "2026-06-25",
                                  "use_case_id": "a"}}
        topics = [make_topic("UN4GL9::stem::b", lesson_file=lf, legacy_split=True,
                             parent_id=None, use_case_id="b", retires=["UN4GL9::stem::a"])]
        written, lines = run_merge(topics, gp)
        self.assertNotIn("UN4GL9::stem::a", written["grammar_points"])
        self.assertIn("UN4GL9::stem::b", written["grammar_points"])
        self.assertIn("retired UN4GL9::stem::a → 1 children", lines)


class TestAliasRewriteOnRetire(unittest.TestCase):
    """(2) key_aliases values pointing at a retired key are rewritten."""

    def test_alias_to_retired_child_rewritten_to_parent(self):
        state = {"grammar_points": {"P::old-a": child("P", "old-a")},
                 "key_aliases": {"X::q": "P::old-a"}}
        topics = [make_topic("P::x", use_case_id="x", parent_id="P", retires=["P::old-a"],
                             lesson_file="grammar-index/grammar/p.md")]
        tmp, _, lines = merge_into_file(topics, state)
        try:
            w = json.loads(tmp.read_text())
            self.assertEqual(w["key_aliases"]["X::q"], "P")
            self.assertEqual(w["key_aliases"]["P::old-a"], "P")
            self.assertIn("alias X::q → P", lines)
            self.assertIn("alias P::old-a → P", lines)
        finally:
            tmp.unlink(missing_ok=True)

    def test_alias_to_retired_top_level_parent_unchanged(self):
        state = {"grammar_points": {"P": {"lesson_file": "grammar-index/grammar/p.md",
                                          "grammar_header": "H", "next_review": "2026-06-25"}},
                 "key_aliases": {"X::q": "P"}}
        topics = [
            make_topic("P::a", use_case_id="a", parent_id="P", retires=["P"],
                       lesson_file="grammar-index/grammar/p.md"),
            make_topic("P::b", use_case_id="b", parent_id="P",
                       lesson_file="grammar-index/grammar/p.md"),
        ]
        tmp, _, lines = merge_into_file(topics, state)
        try:
            w = json.loads(tmp.read_text())
            self.assertEqual(w["key_aliases"], {"X::q": "P"})
            self.assertFalse(any(l.startswith("alias ") for l in lines))
        finally:
            tmp.unlink(missing_ok=True)

    def test_legacy_retire_rewrites_to_first_new_key(self):
        lf = "grammar-index/grammar/stem.md"
        state = {"grammar_points": {"L::stem::a": {"lesson_file": lf, "legacy_split": True,
                                                   "parent_id": None, "use_case_id": "a",
                                                   "next_review": "2026-06-25"}},
                 "key_aliases": {"X::q": "L::stem::a"}}
        topics = [
            make_topic("L::stem::c", lesson_file=lf, legacy_split=True, use_case_id="c",
                       retires=["L::stem::a"]),
            make_topic("L::stem::b", lesson_file=lf, legacy_split=True, use_case_id="b",
                       retires=["L::stem::a"]),
        ]
        tmp, _, lines = merge_into_file(topics, state)
        try:
            w = json.loads(tmp.read_text())
            self.assertEqual(w["key_aliases"]["X::q"], "L::stem::b")
            self.assertEqual(w["key_aliases"]["L::stem::a"], "L::stem::b")
        finally:
            tmp.unlink(missing_ok=True)

    def test_retire_error_leaves_aliases_unchanged(self):
        state = {"grammar_points": {"P::old-a": child("P", "old-a")},
                 "key_aliases": {"X::q": "P::old-a"}}
        tmp, before, res = merge_into_file([make_topic("other", retires=["P::old-a"])], state)
        try:
            self.assertIsInstance(res, lc.RetireError)
            self.assertEqual(tmp.read_text(), before)
        finally:
            tmp.unlink(missing_ok=True)


class TestInputKeysExcludedFromDayCounts(unittest.TestCase):
    """(3) An input key's own old slot does not count against its day."""

    def test_own_slot_not_counted(self):
        today = date(2026, 6, 18)
        d = "2026-06-21"
        gp = {f"f{i}": {"next_review": d, "last_score": 3} for i in range(lc.DAILY_CAP - 1)}
        gp["K"] = {"next_review": d, "last_score": 3, "lesson_file": "x.md"}
        results = lc.place_topics([make_topic("K", interval_days=3)], gp, today)
        self.assertEqual(results[0][1], date(2026, 6, 21))


class TestPlacedWeight(unittest.TestCase):
    """(4) placed_weight stored on placement; SM-2 untouched."""

    def setUp(self):
        lc._weight_cache.clear()
        self.root = make_vault({"grammar-index/grammar/three.md": THREE_UC})

    def test_merge_writes_placed_weight(self):
        cfg = lc.Config(vault_root=self.root)
        gp = {"W": {"lesson_file": "grammar-index/grammar/three.md", "next_review": "2026-06-19",
                    "interval_days": 3, "ease": 2.3, "streak": 2, "total_reviews": 5}}
        topics = [make_topic("W", interval_days=3, lesson_file="grammar-index/grammar/three.md"),
                  make_topic("S::a", use_case_id="a", parent_id="S",
                             lesson_file="grammar-index/grammar/s.md")]
        results = lc.place_topics(topics, gp, date(2026, 6, 18), cfg)
        self.assertEqual({r[0]["key"]: r[3] for r in results}, {"W": 3, "S::a": 1})
        written, _ = run_merge(topics, gp, config=cfg)
        self.assertEqual(written["grammar_points"]["W"]["placed_weight"], 3)
        self.assertEqual(written["grammar_points"]["W"]["ease"], 2.3)
        self.assertEqual(written["grammar_points"]["S::a"]["placed_weight"], 1)

    def test_respread_writes_placed_weight(self):
        gp = {"legacy": {"lesson_file": "grammar-index/grammar/three.md",
                         "next_review": "2026-05-01", "last_score": 4, "interval_days": 3,
                         "ease": 2.2, "streak": 1}}
        state = write_vault_state(self.root, gp)
        r = run_respread(state, "2026-06-18")
        self.assertEqual(r.returncode, 0, r.stderr)
        e = json.loads(state.read_text())["grammar_points"]["legacy"]
        self.assertEqual(e["placed_weight"], 3)
        self.assertEqual((e["ease"], e["streak"], e["interval_days"]), (2.2, 1, 3))


def sm2(entry):
    return {f: entry.get(f) for f in SM2_FIELDS}


class TestDefer(unittest.TestCase):
    """(5) --defer moves entries forward, SM-2 untouched."""

    def setUp(self):
        lc._weight_cache.clear()
        self.root = make_vault({})
        self.full = {f"f{i}": {"next_review": "2026-06-19", "last_score": 3} for i in range(lc.DAILY_CAP)}

    def entry(self, nr, **kw):
        e = {"lesson_file": "x.md", "grammar_header": "H", "next_review": nr,
             "interval_days": 6, "ease": 2.35, "streak": 3, "total_reviews": 7,
             "last_score": 3, "score": 3, "last_reviewed": "2026-06-10", "weak_points": ["w"]}
        e.update(kw)
        return e

    def rules(self, holidays=()):
        hol = self.root / ".cowork" / "progress" / "holidays.json"
        hol.write_text(json.dumps(list(holidays)))
        rules = self.root / ".cowork" / "progress" / "rules.json"
        rules.write_text(json.dumps({"holidays_file": str(hol)}))
        return str(rules)

    def test_cli_sm2_untouched_and_cap_saturday_holiday(self):
        gp = dict(self.full)
        gp["K"] = self.entry("2026-06-15")
        state = write_vault_state(self.root, gp)
        r = run_cli(state, "--rules", self.rules(["2026-06-21"]), "--today", "2026-06-18",
                    "--defer", stdin=json.dumps(["K"]))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("deferred K: 2026-06-15 → 2026-06-22", r.stdout)
        after = json.loads(state.read_text())["grammar_points"]
        # 06-19 full, 06-20 Saturday, 06-21 holiday -> 06-22
        self.assertEqual(after["K"]["next_review"], "2026-06-22")
        self.assertEqual(after["K"]["placed_weight"], 1)
        self.assertEqual(sm2(after["K"]), sm2(gp["K"]))
        self.assertEqual(set(after["K"]) - set(gp["K"]), {"placed_weight"})
        for k in self.full:
            self.assertEqual(after[k], gp[k])

    def test_weak_cap_respected(self):
        gp = {f"w{i}": {"next_review": "2026-06-19", "last_score": 1} for i in range(lc.WEAK_CAP)}
        gp["K"] = self.entry("2026-06-15", last_score=2, score=2)
        moves = lc.defer_keys(["K"], gp, date(2026, 6, 18), lc.Config())
        self.assertEqual(moves[0][2], date(2026, 6, 21))

    def test_dry_run_writes_nothing(self):
        gp = {"K": self.entry("2026-06-15")}
        state = write_vault_state(self.root, gp)
        before = state.read_text()
        r = run_cli(state, "--rules", self.rules(), "--today", "2026-06-18",
                    "--defer", "--dry-run", stdin=json.dumps(["K"]))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("deferred K:", r.stdout)
        self.assertEqual(state.read_text(), before)

    def test_alias_resolved(self):
        gp = {"NEW": self.entry("2026-06-15")}
        moves = lc.defer_keys(["OLD"], gp, date(2026, 6, 18), lc.Config(), {"OLD": "NEW"})
        self.assertEqual([m[0] for m in moves], ["NEW"])

    def test_unknown_key_warns_and_all_unknown_exit_1(self):
        gp = {"K": self.entry("2026-06-15")}
        state = write_vault_state(self.root, gp)
        r = run_cli(state, "--rules", self.rules(), "--today", "2026-06-18",
                    "--defer", stdin=json.dumps(["K", "nope"]))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("key not found in state: nope", r.stderr)
        before = state.read_text()
        r = run_cli(state, "--rules", self.rules(), "--today", "2026-06-18",
                    "--defer", stdin=json.dumps(["nope"]))
        self.assertEqual(r.returncode, 1)
        self.assertEqual(state.read_text(), before)

    def test_own_slot_excluded(self):
        gp = {f"f{i}": {"next_review": "2026-06-19", "last_score": 3} for i in range(lc.DAILY_CAP - 1)}
        gp["K"] = self.entry("2026-06-19")
        moves = lc.defer_keys(["K"], gp, date(2026, 6, 18), lc.Config())
        self.assertEqual(moves[0][2], date(2026, 6, 19))

    def test_input_order_is_priority(self):
        gp = {f"f{i}": {"next_review": "2026-06-19", "last_score": 3} for i in range(lc.DAILY_CAP - 1)}
        gp["A"] = self.entry("2026-06-10")
        gp["B"] = self.entry("2026-06-12")
        moves = lc.defer_keys(["B", "A"], gp, date(2026, 6, 18), lc.Config())
        self.assertEqual([(m[0], m[2]) for m in moves],
                         [("B", date(2026, 6, 19)), ("A", date(2026, 6, 21))])

    def test_modes_mutually_exclusive(self):
        state = write_vault_state(self.root, {})
        for combo in (("--defer", "--respread-overdue"), ("--defer", "--check-duplicates"),
                      ("--respread-overdue", "--check-duplicates")):
            r = run_cli(state, *combo, stdin="[]")
            self.assertEqual(r.returncode, 1, combo)

    def test_dry_run_accepted_with_defer_only(self):
        state = write_vault_state(self.root, {})
        r = run_cli(state, "--dry-run", stdin="[]")
        self.assertEqual(r.returncode, 1)
        self.assertIn("--respread-overdue or --defer", r.stderr)


class TestHolidaysFileResolution(unittest.TestCase):
    """(7) Relative holidays_file / --rules resolved against the vault root."""

    def test_relative_paths_from_unrelated_cwd(self):
        root = make_vault({})
        prog = root / ".cowork" / "progress"
        (prog / "holidays.json").write_text(json.dumps(["2026-06-19"]))
        (prog / "load-control-rules.json").write_text(
            json.dumps({"holidays_file": ".cowork/progress/holidays.json"}))
        state = write_vault_state(root, {})
        with tempfile.TemporaryDirectory() as cwd:
            # --rules left at its relative default: missing at CWD -> vault root
            r = run_cli(state, "--today", "2026-06-18",
                        stdin=json.dumps([make_topic("t", interval_days=1)]), cwd=cwd)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("rules file not found", r.stderr)
        # 06-19 holiday, 06-20 Saturday -> 06-21
        self.assertEqual(json.loads(state.read_text())["grammar_points"]["t"]["next_review"],
                         "2026-06-21")

    def test_helper(self):
        self.assertEqual(lc.resolve_holidays_path("/abs/h.json", Path("/v")), Path("/abs/h.json"))
        self.assertEqual(lc.resolve_holidays_path("rel/h.json", Path("/v")), Path("/v/rel/h.json"))
        self.assertEqual(lc.resolve_holidays_path("rel/h.json", None), Path("rel/h.json"))


class TestPayloadAliases(unittest.TestCase):
    """(7c) Per-item "aliases" written in the same atomic write."""

    def test_alias_written_with_merge(self):
        state = {"grammar_points": {}, "key_aliases": {"A": "B"}}
        tmp, _, lines = merge_into_file(
            [make_topic("NEW", aliases=["UN5GL3::would-be"])], state)
        try:
            w = json.loads(tmp.read_text())
            self.assertEqual(w["key_aliases"], {"A": "B", "UN5GL3::would-be": "NEW"})
            self.assertIn("alias UN5GL3::would-be → NEW", lines)
            self.assertNotIn("aliases", w["grammar_points"]["NEW"])
        finally:
            tmp.unlink(missing_ok=True)

    def test_alias_source_live_key_cli_exit_1(self):
        root = make_vault({})
        gp = {"LIVE": {"lesson_file": "a.md", "next_review": "2026-06-25"},
              "K": {"lesson_file": "b.md", "next_review": "2026-06-25"}}
        state = write_vault_state(root, gp)
        before = state.read_text()
        r = run_cli(state, "--rules", "/nonexistent", "--today", "2026-06-18",
                    stdin=json.dumps([make_topic("K", lesson_file="b.md", aliases=["LIVE"])]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("live key", r.stderr)
        self.assertEqual(state.read_text(), before)

    def test_alias_source_input_key_refused(self):
        with self.assertRaises(lc.AliasError):
            lc.validate_payload_aliases(
                [make_topic("A", aliases=["B"]), make_topic("B")], {}, {})

    def test_conflicting_alias_refused(self):
        state = {"grammar_points": {}, "key_aliases": {"OLD": "OTHER"}}
        tmp, before, res = merge_into_file([make_topic("NEW", aliases=["OLD"])], state)
        try:
            self.assertIsInstance(res, lc.AliasError)
            self.assertEqual(tmp.read_text(), before)
        finally:
            tmp.unlink(missing_ok=True)

    def test_same_alias_again_noop(self):
        state = {"grammar_points": {"NEW": {"lesson_file": "a.md", "next_review": "2026-06-25"}},
                 "key_aliases": {"OLD": "NEW"}}
        tmp, _, lines = merge_into_file(
            [make_topic("NEW", lesson_file="a.md", aliases=["OLD"])], state)
        try:
            self.assertEqual(json.loads(tmp.read_text())["key_aliases"], {"OLD": "NEW"})
            self.assertFalse(any(l.startswith("alias ") for l in lines))
        finally:
            tmp.unlink(missing_ok=True)

    def test_bad_format_refused(self):
        for bad in ("OLD", [""], [3]):
            with self.assertRaises(lc.AliasError):
                lc.validate_payload_aliases([make_topic("NEW", aliases=bad)], {}, {})

    def test_retire_error_leaves_key_aliases_unchanged(self):
        state = {"grammar_points": {"P::old-a": child("P", "old-a")},
                 "key_aliases": {"Z": "Y"}}
        tmp, before, res = merge_into_file(
            [make_topic("other", aliases=["would-be"], retires=["P::old-a"])], state)
        try:
            self.assertIsInstance(res, lc.RetireError)
            self.assertEqual(tmp.read_text(), before)
        finally:
            tmp.unlink(missing_ok=True)


GF = "grammar-index/grammar/g.md"


class TestDuplicateGuard(unittest.TestCase):
    """(7d) check_new_entry_conflicts / DuplicateError."""

    def assert_refused(self, topics, gp, names, aliases=None):
        state = {"grammar_points": gp}
        if aliases is not None:
            state["key_aliases"] = aliases
        tmp, before, res = merge_into_file(topics, state)
        try:
            self.assertIsInstance(res, lc.DuplicateError)
            self.assertIn(names, str(res))
            self.assertEqual(tmp.read_text(), before)
        finally:
            tmp.unlink(missing_ok=True)

    def test_same_file_same_use_case_refused(self):
        gp = {"UN4GL1::g::a": child("UN4GL1::g", "a", lesson_file=GF)}
        self.assert_refused(
            [make_topic("UN5GL2::g2::a", lesson_file=GF, use_case_id="a", parent_id="UN5GL2::g2")],
            gp, "UN4GL1::g::a")

    def test_same_file_whole_topic_refused(self):
        gp = {"UN4GL1::g": {"lesson_file": GF, "next_review": "2026-06-25"}}
        self.assert_refused([make_topic("UN5GL2::g", lesson_file=GF)], gp, "UN4GL1::g")

    def test_whole_scoped_mix_refused_both_directions(self):
        gp = {"UN4GL1::g::a": child("UN4GL1::g", "a", lesson_file=GF)}
        self.assert_refused([make_topic("UN5GL2::g", lesson_file=GF)], gp, "UN4GL1::g::a")
        gp = {"UN4GL1::g": {"lesson_file": GF, "next_review": "2026-06-25"}}
        self.assert_refused(
            [make_topic("UN5GL2::g::b", lesson_file=GF, use_case_id="b")], gp, "UN4GL1::g")

    def test_duplicates_among_new_keys_refused(self):
        self.assert_refused([make_topic("A", lesson_file=GF), make_topic("B", lesson_file=GF)],
                            {}, "'A'")

    def test_split_allowed(self):
        gp = {"P": {"lesson_file": GF, "next_review": "2026-06-25"}}
        topics = [make_topic("P::a", lesson_file=GF, use_case_id="a", parent_id="P", retires=["P"]),
                  make_topic("P::b", lesson_file=GF, use_case_id="b", parent_id="P")]
        written, _ = run_merge(topics, gp)
        self.assertEqual(sorted(written["grammar_points"]), ["P::a", "P::b"])

    def test_resplit_allowed(self):
        gp = {"P::a": child("P", "a", lesson_file=GF), "P::b": child("P", "b", lesson_file=GF)}
        topics = [make_topic("P::a2", lesson_file=GF, use_case_id="a2", parent_id="P",
                             retires=["P::a"])]
        written, _ = run_merge(topics, gp)
        self.assertEqual(sorted(written["grammar_points"]), ["P::a2", "P::b"])

    def test_new_legacy_key_allowed(self):
        gp = {"L::g::x": {"lesson_file": GF, "legacy_split": True, "parent_id": None,
                          "next_review": "2026-06-25"}}
        written, _ = run_merge([make_topic("L::g::y", lesson_file=GF, legacy_split=True,
                                           parent_id=None)], gp)
        self.assertIn("L::g::y", written["grammar_points"])

    def test_alias_source_key_refused(self):
        self.assert_refused([make_topic("OLD", lesson_file="other.md")], {}, "OLD",
                            aliases={"OLD": "NEW"})

    def test_existing_key_rescored_never_triggers(self):
        gp = {"A": {"lesson_file": GF, "next_review": "2026-06-25"},
              "B": {"lesson_file": GF, "next_review": "2026-06-25"}}
        written, _ = run_merge([make_topic("A", lesson_file=GF), make_topic("B", lesson_file=GF)], gp)
        self.assertEqual(sorted(written["grammar_points"]), ["A", "B"])

    def test_cli_exit_1(self):
        root = make_vault({})
        state = write_vault_state(root, {"UN4GL1::g": {"lesson_file": GF,
                                                        "next_review": "2026-06-25"}})
        before = state.read_text()
        r = run_cli(state, "--rules", "/nonexistent", "--today", "2026-06-18",
                    stdin=json.dumps([make_topic("UN5GL2::g", lesson_file=GF)]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("UN4GL1::g", r.stderr)
        self.assertEqual(state.read_text(), before)


def current_like_gp():
    """Fixture modelled on the real state: four legacy groups + normal entries."""
    gp = {}
    groups = {
        "ikoukei": ["group-1", "group-2", "group-3"],
        "tara": ["verb", "i-adj", "na-adj-n"],
        "tsumori": ["affirmative", "negative"],
        "yotei": ["noun", "verb"],
    }
    for stem, parts in groups.items():
        for p in parts:
            gp[f"UN4GL5::{stem}-{p}"] = {
                "lesson_file": f"grammar-index/grammar/{stem}.md", "legacy_split": True,
                "parent_id": None, "next_review": "2026-06-25"}
    gp["UN4GL5::joshi-mo-listing"] = {
        "lesson_file": "grammar-index/grammar/joshimo.md", "legacy_split": True,
        "parent_id": None, "use_case_id": "listing", "next_review": "2026-06-25"}
    gp["UN4GL5::joshi-mo-both"] = {
        "lesson_file": "grammar-index/grammar/joshimo.md", "legacy_split": True,
        "parent_id": None, "use_case_id": "both", "next_review": "2026-06-25"}
    gp["UN4GL6::mada"] = {"lesson_file": "grammar-index/grammar/mada.md",
                          "next_review": "2026-06-25"}
    gp["UN4GL7::p::a"] = child("UN4GL7::p", "a", lesson_file="grammar-index/grammar/p7.md")
    gp["UN4GL7::p::b"] = child("UN4GL7::p", "b", lesson_file="grammar-index/grammar/p7.md")
    gp["UN4GL14::teineigo-polite-expressions"] = {
        "lesson_file": "grammar-index/grammar/teineigo-polite-expressions.md",
        "next_review": "2026-06-25"}
    return gp


class TestCheckDuplicates(unittest.TestCase):
    """(7e) --check-duplicates read-only audit."""

    def test_current_like_clean(self):
        self.assertEqual(lc.find_duplicates(current_like_gp()), [])
        root = make_vault({})
        state = write_vault_state(root, current_like_gp())
        before = state.read_text()
        r = run_cli(state, "--check-duplicates")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertEqual(state.read_text(), before)

    def test_injected_duplicate_exit_2(self):
        gp = current_like_gp()
        gp["UN5GL11::mada"] = {"lesson_file": "grammar-index/grammar/mada.md",
                               "next_review": "2026-06-25"}
        gp["UN5GL9::p::a"] = child("UN5GL9::p", "a", lesson_file="grammar-index/grammar/p7.md")
        gp["UN5GL9::whole"] = {"lesson_file": "grammar-index/grammar/p7.md",
                               "next_review": "2026-06-25"}
        root = make_vault({})
        state = write_vault_state(root, gp)
        before = state.read_text()
        r = run_cli(state, "--check-duplicates")
        self.assertEqual(r.returncode, 2)
        self.assertIn("DUPLICATE grammar-index/grammar/mada.md [whole]: UN4GL6::mada, UN5GL11::mada",
                      r.stdout)
        self.assertIn("DUPLICATE grammar-index/grammar/p7.md [a]: UN4GL7::p::a, UN5GL9::p::a",
                      r.stdout)
        self.assertIn("DUPLICATE grammar-index/grammar/p7.md [whole/scoped mix]:", r.stdout)
        self.assertEqual(state.read_text(), before)

    def test_mixed_legacy_and_normal_reported(self):
        gp = current_like_gp()
        gp["UN5GL3::tara"] = {"lesson_file": "grammar-index/grammar/tara.md",
                              "next_review": "2026-06-25"}
        groups = lc.find_duplicates(gp)
        self.assertEqual([g[0] for g in groups], ["grammar-index/grammar/tara.md"])


class TestAlsoLessonsUnion(unittest.TestCase):
    """(13-prep) also_lessons on an existing entry is unioned, not skipped."""

    def test_union_appends(self):
        gp = {"K": {"lesson_file": GF, "next_review": "2026-06-25", "also_lessons": ["UN5GL1"],
                    "ease": 2.5}}
        written, _ = run_merge([make_topic("K", lesson_file=GF,
                                           also_lessons=["UN5GL1", "UN4GL9"])], gp)
        self.assertEqual(written["grammar_points"]["K"]["also_lessons"], ["UN5GL1", "UN4GL9"])

    def test_union_creates_field(self):
        gp = {"K": {"lesson_file": GF, "next_review": "2026-06-25"}}
        written, _ = run_merge([make_topic("K", lesson_file=GF, also_lessons=["UN4GL9"])], gp)
        self.assertEqual(written["grammar_points"]["K"]["also_lessons"], ["UN4GL9"])

if __name__ == "__main__":
    unittest.main()
