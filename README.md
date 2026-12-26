# postmortem-check

An offline check of incident postmortems for the parts that make them useful.

A postmortem that ends with "root cause: human error" and three action items with
no owner is a document, not a control. This tool reads a JSON set of postmortems
and reports the gaps: no root cause, no timeline, actions with no owner or due
date, actions past their due date, and postmortems published weeks after the
incident.

Educational prototype by Dahoba. Initial code is AI-assisted. It reads an export,
not a document store, and it has not been used on a real incident programme.

## What it reports

| Check | Severity | Meaning |
| --- | --- | --- |
| `missing-root-cause` | high | No root cause written |
| `no-actions` | high | No action items at all |
| `not-published` | high | No publication date, so it may still be a draft |
| `action-overdue` | high | Open action past its due date |
| `missing-timeline` | medium | No timeline recorded |
| `action-without-owner` | medium | Action has no owner |
| `action-without-due-date` | medium | Action has no due date |
| `missing-incident-date` | medium | No readable incident date |
| `published-before-incident` | medium | Published date precedes the incident |
| `published-late` | low | Published later than the target window |
| `unknown-action-status` | low | Status is not open or done |
| `duplicate-id` | low | Same postmortem ID appears twice |

Open statuses are `open`, `in_progress`, `todo` and `pending`. Done statuses are
`done`, `closed`, `complete`, `completed` and `fixed`.

## Input format

```json
{
  "postmortems": [
    {"id": "PM-2026-11", "incident_date": "2026-11-14", "published": "2026-11-16",
     "timeline": true, "root_cause": "config change removed the health check path",
     "actions": [{"id": "A-1", "owner": "sara.ops", "due": "2026-11-30", "status": "done"}]}
  ]
}
```

`sample-postmortems.json` has three: one complete, one with no root cause, no
timeline, an overdue action with no owner and an action with no due date, and one
still unpublished with no actions at all.

## Usage

```
python3 postmortem_check.py sample-postmortems.json --as-of 2026-12-26
```

Output on the sample file:

```
postmortem-check: 3 postmortem(s), 8 finding(s), as of 2026-12-26
  critical 0 | high 4 | medium 3 | low 1

HIGH     PM-2026-12        missing-root-cause  no root cause written
HIGH     PM-2026-12/A-3    action-overdue      action still open and was due 2026-12-20
HIGH     PM-2026-13        no-actions          no action items, so nothing changes after the incident
```

Options:

```
--as-of YYYY-MM-DD     review date for overdue actions (default: today)
--publish-days N       days allowed between incident and publication (default: 5)
--json                 findings as JSON
--fail-on {low,medium,high,critical,never}
                       exit 1 when a finding at or above this severity exists
                       (default: high)
```

Exit codes: `0` clean or below the threshold, `1` findings at or above the
threshold, `2` the input or the date could not be read.

## Where it fits

Run it over the quarter's postmortems before a review meeting. The overdue action
list is the useful output, because the review itself is rarely the step that gets
skipped; the follow-up is.

`[TO FILL: where your postmortems live and how you would export them]`

## Limits

- It checks structure, not quality. A root cause line that says "human error"
  passes, and a good postmortem with a short timeline passes too.
- It cannot see whether an action was actually completed or just marked done.
- It reads one JSON shape. Postmortems written in a document tool need to be
  exported into that shape first.
- A clean report means the paperwork is complete, not that incidents are
  understood.

## Tests

```
python3 -m unittest -v test_postmortem_check
```

CI runs the tests and the sample check on every push
(`.github/workflows/tests.yml`). `[VERIFY: test count and local run result]`
`[VERIFY: CI run status]`

## Related

- `change-record-check` checks change records for approvals and reviews.
- `control-evidence-map` tracks whether each control has current evidence.
- `log-source-coverage` checks that the logs an investigation needs are arriving.
