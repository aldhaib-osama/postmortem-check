import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import postmortem_check as pmc

TODAY = datetime.date(2026, 12, 26)


def action(aid="A1", owner="sara", due="2027-01-15", status="open"):
    return {"id": aid, "owner": owner, "due": due, "status": status}


def pm(pid="PM-1", incident="2026-12-20", published="2026-12-22", timeline=True,
       root_cause="expired certificate", actions=None):
    item = {
        "id": pid,
        "incident_date": incident,
        "published": published,
        "timeline": timeline,
        "root_cause": root_cause,
        "actions": [action()] if actions is None else actions,
    }
    return item


def checks(findings):
    return sorted(f["check"] for f in findings)


class Basics(unittest.TestCase):
    def test_clean_postmortem(self):
        self.assertEqual(pmc.check([pm()], TODAY), [])

    def test_missing_root_cause(self):
        findings = pmc.check([pm(root_cause="")], TODAY)
        self.assertEqual(checks(findings), ["missing-root-cause"])
        self.assertEqual(findings[0]["severity"], "high")

    def test_missing_timeline(self):
        findings = pmc.check([pm(timeline=False)], TODAY)
        self.assertEqual(checks(findings), ["missing-timeline"])

    def test_no_actions(self):
        findings = pmc.check([pm(actions=[])], TODAY)
        self.assertEqual(checks(findings), ["no-actions"])

    def test_not_published(self):
        findings = pmc.check([pm(published=None)], TODAY)
        self.assertEqual(checks(findings), ["not-published"])

    def test_missing_incident_date(self):
        findings = pmc.check([pm(incident=None)], TODAY)
        self.assertEqual(checks(findings), ["missing-incident-date"])

    def test_unreadable_incident_date(self):
        findings = pmc.check([pm(incident="last week")], TODAY)
        self.assertEqual(checks(findings), ["missing-incident-date"])


class Timing(unittest.TestCase):
    def test_published_late(self):
        findings = pmc.check([pm(incident="2026-12-01", published="2026-12-20")], TODAY)
        self.assertEqual(checks(findings), ["published-late"])
        self.assertEqual(findings[0]["severity"], "low")

    def test_published_within_target(self):
        findings = pmc.check([pm(incident="2026-12-20", published="2026-12-24")], TODAY)
        self.assertEqual(findings, [])

    def test_publish_days_argument(self):
        findings = pmc.check([pm(incident="2026-12-20", published="2026-12-24")], TODAY, publish_days=2)
        self.assertEqual(checks(findings), ["published-late"])

    def test_published_before_incident(self):
        findings = pmc.check([pm(incident="2026-12-20", published="2026-12-19")], TODAY)
        self.assertEqual(checks(findings), ["published-before-incident"])


class Actions(unittest.TestCase):
    def test_action_without_owner(self):
        findings = pmc.check([pm(actions=[action(owner="")])], TODAY)
        self.assertEqual(checks(findings), ["action-without-owner"])

    def test_action_without_due_date(self):
        findings = pmc.check([pm(actions=[action(due=None)])], TODAY)
        self.assertEqual(checks(findings), ["action-without-due-date"])

    def test_overdue_open_action(self):
        findings = pmc.check([pm(actions=[action(due="2026-12-01")])], TODAY)
        self.assertEqual(checks(findings), ["action-overdue"])
        self.assertEqual(findings[0]["severity"], "high")

    def test_done_action_past_due_is_not_overdue(self):
        findings = pmc.check([pm(actions=[action(due="2026-12-01", status="done")])], TODAY)
        self.assertEqual(findings, [])

    def test_in_progress_counts_as_open(self):
        findings = pmc.check([pm(actions=[action(due="2026-12-01", status="in progress")])], TODAY)
        self.assertEqual(checks(findings), ["action-overdue"])

    def test_unknown_action_status(self):
        findings = pmc.check([pm(actions=[action(status="waiting")])], TODAY)
        self.assertEqual(checks(findings), ["unknown-action-status"])

    def test_due_today_is_not_overdue(self):
        findings = pmc.check([pm(actions=[action(due="2026-12-26")])], TODAY)
        self.assertEqual(findings, [])

    def test_action_label_defaults_to_index(self):
        findings = pmc.check([pm(actions=[{"owner": "sara", "due": "2027-01-01", "status": "open", "id": ""}])], TODAY)
        self.assertEqual(findings, [])

    def test_actions_not_a_list(self):
        findings = pmc.check([pm(actions="none")], TODAY)
        self.assertEqual(checks(findings), ["no-actions"])


class Ordering(unittest.TestCase):
    def test_high_before_low(self):
        findings = pmc.check(
            [pm(root_cause="", actions=[action(status="waiting")])],
            TODAY,
        )
        self.assertEqual(findings[0]["severity"], "high")
        self.assertEqual(findings[-1]["severity"], "low")

    def test_duplicate_id(self):
        findings = pmc.check([pm(), pm()], TODAY)
        self.assertEqual(checks(findings), ["duplicate-id"])

    def test_summary_counts(self):
        findings = pmc.check([pm(root_cause="")], TODAY)
        self.assertEqual(pmc.summarize(findings)["high"], 1)


class Loading(unittest.TestCase):
    def write(self, payload):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write(json.dumps(payload))
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_loads(self):
        path = self.write({"postmortems": []})
        self.assertEqual(pmc.load_input(path), [])

    def test_missing_key(self):
        path = self.write({"incidents": []})
        with self.assertRaises(ValueError):
            pmc.load_input(path)

    def test_non_object(self):
        path = self.write([1])
        with self.assertRaises(ValueError):
            pmc.load_input(path)


class CommandLine(unittest.TestCase):
    def setUp(self):
        payload = {"postmortems": [pm(), pm(pid="PM-2", root_cause="")]}
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        handle.write(json.dumps(payload))
        handle.close()
        self.path = handle.name
        self.addCleanup(os.unlink, self.path)

    def test_exit_one_on_missing_root_cause(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(pmc.main([self.path, "--as-of", "2026-12-26"]), 1)

    def test_fail_on_never(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(pmc.main([self.path, "--as-of", "2026-12-26", "--fail-on", "never"]), 0)

    def test_json_output(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            pmc.main([self.path, "--as-of", "2026-12-26", "--json", "--fail-on", "never"])
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["postmortems"], 2)
        self.assertEqual(payload["findings"][0]["check"], "missing-root-cause")

    def test_bad_date_exits_two(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(pmc.main([self.path, "--as-of", "26-12-2026"]), 2)

    def test_missing_file_exits_two(self):
        self.assertEqual(pmc.main(["/nonexistent/postmortems.json"]), 2)


if __name__ == "__main__":
    unittest.main()
