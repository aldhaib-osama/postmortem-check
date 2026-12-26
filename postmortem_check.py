#!/usr/bin/env python3
"""Check incident postmortems for the parts that make them useful, offline.

Input is a JSON file with a list of postmortems. Each one carries its incident
date, when it was published, whether it has a timeline and a root cause, and the
action items with owner, due date and status. The tool reports the gaps: no root
cause, actions without an owner or a due date, actions overdue, and postmortems
published long after the incident.

Standard library only. Educational prototype, not an incident management platform.
"""

import argparse
import datetime
import json
import sys

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
DEFAULT_PUBLISH_DAYS = 5
OPEN_ACTION_STATUSES = {"open", "in_progress", "in progress", "todo", "pending"}
DONE_ACTION_STATUSES = {"done", "closed", "complete", "completed", "fixed"}


def parse_date(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def load_input(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("input must be a JSON object")
    postmortems = data.get("postmortems")
    if not isinstance(postmortems, list):
        raise ValueError("input needs a 'postmortems' list")
    return postmortems


def normalise(value):
    return str(value or "").strip().lower()


def is_true(value):
    if isinstance(value, bool):
        return value
    return normalise(value) in ("yes", "true", "y", "1")


def check(postmortems, as_of, publish_days=DEFAULT_PUBLISH_DAYS):
    findings = []
    seen = set()
    for index, pm in enumerate(postmortems):
        if not isinstance(pm, dict):
            continue
        pid = str(pm.get("id") or "postmortem-%d" % (index + 1))
        if pid in seen:
            findings.append(
                {
                    "check": "duplicate-id",
                    "severity": "low",
                    "postmortem": pid,
                    "detail": "the same postmortem id appears more than once",
                }
            )
        seen.add(pid)

        incident = parse_date(pm.get("incident_date"))
        published = parse_date(pm.get("published"))

        if incident is None:
            findings.append(
                {
                    "check": "missing-incident-date",
                    "severity": "medium",
                    "postmortem": pid,
                    "detail": "no readable incident date, so timing cannot be checked",
                }
            )
        if published is None:
            findings.append(
                {
                    "check": "not-published",
                    "severity": "high",
                    "postmortem": pid,
                    "detail": "postmortem has no publication date, so it may still be a draft",
                }
            )
        elif incident is not None:
            delay = (published - incident).days
            if delay < 0:
                findings.append(
                    {
                        "check": "published-before-incident",
                        "severity": "medium",
                        "postmortem": pid,
                        "detail": "published %s, before the incident date %s" % (published, incident),
                    }
                )
            elif delay > publish_days:
                findings.append(
                    {
                        "check": "published-late",
                        "severity": "low",
                        "postmortem": pid,
                        "detail": "published %d days after the incident, target is %d" % (delay, publish_days),
                    }
                )

        if not is_true(pm.get("timeline")):
            findings.append(
                {
                    "check": "missing-timeline",
                    "severity": "medium",
                    "postmortem": pid,
                    "detail": "no timeline recorded, so the sequence of events cannot be reviewed",
                }
            )
        if not str(pm.get("root_cause") or "").strip():
            findings.append(
                {
                    "check": "missing-root-cause",
                    "severity": "high",
                    "postmortem": pid,
                    "detail": "no root cause written",
                }
            )

        actions = pm.get("actions") or []
        if not isinstance(actions, list):
            actions = []
        if not actions:
            findings.append(
                {
                    "check": "no-actions",
                    "severity": "high",
                    "postmortem": pid,
                    "detail": "no action items, so nothing changes after the incident",
                }
            )
        for action_index, action in enumerate(actions):
            if not isinstance(action, dict):
                continue
            label = str(action.get("id") or "%s-action-%d" % (pid, action_index + 1))
            status = normalise(action.get("status") or "open")
            due = parse_date(action.get("due"))
            if not str(action.get("owner") or "").strip():
                findings.append(
                    {
                        "check": "action-without-owner",
                        "severity": "medium",
                        "postmortem": pid,
                        "action": label,
                        "detail": "action item has no owner",
                    }
                )
            if due is None:
                findings.append(
                    {
                        "check": "action-without-due-date",
                        "severity": "medium",
                        "postmortem": pid,
                        "action": label,
                        "detail": "action item has no due date",
                    }
                )
            elif status in OPEN_ACTION_STATUSES and due < as_of:
                findings.append(
                    {
                        "check": "action-overdue",
                        "severity": "high",
                        "postmortem": pid,
                        "action": label,
                        "detail": "action still %s and was due %s" % (status or "open", due),
                    }
                )
            if status not in OPEN_ACTION_STATUSES and status not in DONE_ACTION_STATUSES:
                findings.append(
                    {
                        "check": "unknown-action-status",
                        "severity": "low",
                        "postmortem": pid,
                        "action": label,
                        "detail": "action status %r is not open or done" % status,
                    }
                )

    findings.sort(
        key=lambda f: (
            -SEVERITY_ORDER[f["severity"]],
            f["postmortem"],
            f.get("action") or "",
            f["check"],
        )
    )
    return findings


def summarize(findings):
    counts = {name: 0 for name in ("critical", "high", "medium", "low")}
    for finding in findings:
        counts[finding["severity"]] += 1
    return counts


def render_text(postmortems, findings, as_of):
    counts = summarize(findings)
    lines = [
        "postmortem-check: %d postmortem(s), %d finding(s), as of %s"
        % (len(postmortems), len(findings), as_of)
    ]
    lines.append(
        "  critical %d | high %d | medium %d | low %d"
        % (counts["critical"], counts["high"], counts["medium"], counts["low"])
    )
    if findings:
        lines.append("")
        for finding in findings:
            subject = finding["postmortem"] + ("/" + finding["action"] if finding.get("action") else "")
            lines.append(
                "%-8s %-24s %-28s %s"
                % (finding["severity"].upper(), subject, finding["check"], finding["detail"])
            )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check postmortems for root causes, owned actions and dates."
    )
    parser.add_argument("path", help="JSON file with a postmortems list")
    parser.add_argument("--as-of", default=None, help="review date, YYYY-MM-DD (default: today)")
    parser.add_argument(
        "--publish-days",
        type=int,
        default=DEFAULT_PUBLISH_DAYS,
        help="days allowed between incident and publication (default: 5)",
    )
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    parser.add_argument(
        "--fail-on",
        default="high",
        choices=["low", "medium", "high", "critical", "never"],
        help="exit 1 when a finding at or above this severity exists (default: high)",
    )
    args = parser.parse_args(argv)

    if args.as_of:
        as_of = parse_date(args.as_of)
        if as_of is None:
            print("error: --as-of must be YYYY-MM-DD", file=sys.stderr)
            return 2
    else:
        as_of = datetime.date.today()

    try:
        postmortems = load_input(args.path)
    except (OSError, ValueError) as error:
        print("error: %s" % error, file=sys.stderr)
        return 2

    findings = check(postmortems, as_of, args.publish_days)
    if args.json:
        print(
            json.dumps(
                {
                    "postmortems": len(postmortems),
                    "as_of": as_of.isoformat(),
                    "findings": findings,
                    "summary": summarize(findings),
                },
                indent=2,
            )
        )
    else:
        print(render_text(postmortems, findings, as_of))

    if args.fail_on == "never":
        return 0
    threshold = SEVERITY_ORDER[args.fail_on]
    if any(SEVERITY_ORDER[f["severity"]] >= threshold for f in findings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
