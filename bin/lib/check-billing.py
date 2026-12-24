#!/usr/bin/env python3
"""What GitHub bills and what it doesn't: actions-scan.py's own functions against the shapes
the API really returns. Run by check-audit.sh, which counts the "ok:" and "FAIL:" lines.

On 2026-12-24 the weekly message told Kevin 9,792 of the free 3,000 build minutes were gone.
Nearly all of those builds had run on his own computers, which GitHub doesn't bill: the rule
looked for the word "self-hosted" in a job's labels, and his are kevin-pc, gabby-pc and
gabby-box. The job records below are shaped like the ones his private repos returned that day.
"""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("scan", os.path.join(HERE, "actions-scan.py"))
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)


def check(what, got, want):
    if got == want:
        print("ok: " + what)
    else:
        print("FAIL: %s — got %r, wanted %r" % (what, got, want))


def job(label, group, runner, secs=61, conclusion="success"):
    return {"labels": [label] if label else [], "runner_group_name": group,
            "runner_name": runner, "conclusion": conclusion,
            "started_at": "2026-12-24T10:00:00Z",
            "completed_at": "2026-12-24T10:%02d:%02dZ" % divmod(secs, 60)}


def own(label):
    return job(label, "Default", label + "-gabby-cloud-1-5cd1a7")


def github(label):
    return job(label, "GitHub Actions", "GitHub Actions 1000026901")


# --- the machine one job ran on, and what a minute there counts for (None: not known)
for what, record, want in [
    ("kevin-pc is Kevin's own, and free", own("kevin-pc"), ("SELF", 0)),
    ("gabby-pc is Kevin's own, and free", own("gabby-pc"), ("SELF", 0)),
    ("gabby-box is Kevin's own, and free", own("gabby-box"), ("SELF", 0)),
    ("a computer added next year needs no change here", own("some-new-mac"), ("SELF", 0)),
    ("his own computer under GitHub's label is still his", own("ubuntu-latest"), ("SELF", 0)),
    ("ubuntu-latest is GitHub's, at the Linux price", github("ubuntu-latest"), ("UBUNTU", 1)),
    ("ubuntu-24.04 too", github("ubuntu-24.04"), ("UBUNTU", 1)),
    ("ubuntu-24.04-arm costs a little less", github("ubuntu-24.04-arm"), ("UBUNTU", 0.83)),
    ("ubuntu-slim costs a third", github("ubuntu-slim"), ("UBUNTU", 0.33)),
    ("windows-latest costs more", github("windows-latest"), ("WINDOWS", 1.67)),
    ("windows-11-arm too", github("windows-11-arm"), ("WINDOWS", 1.67)),
    ("macos-15-intel costs ten times as much", github("macos-15-intel"), ("MACOS", 10.33)),
    ("a skipped job never got a machine",
     job("kevin-pc", None, None, 0, "skipped"), ("NONE", 0)),
    ("nor did one cancelled while it waited for GitHub's",
     job("ubuntu-latest", None, None, 90, "cancelled"), ("NONE", 0)),
    ("GitHub's machine under a label with no known price is named",
     github("ubuntu-latest-8-core"), ("ubuntu-latest-8-core", None)),
    ("GitHub's machine with no label is named", github(""), ("no label", None)),
    ("a runner group nobody has seen is named",
     job("big-box", "Big machines", "big-box-1"), ("big-box, group Big machines", None)),
    ("a runner with no group is named",
     job("odd-box", None, "odd-box-1"), ("odd-box, group unnamed", None)),
]:
    family, weight = scan._machine_of(record)
    check(what, (family, weight if weight is None else round(weight, 2)), want)


class Fake:
    """Stands in for the HTTP client: answers a path from a table, and 404s the rest."""

    def __init__(self, part, answer):
        self.part, self.answer = part, answer

    def get(self, path):
        return (self.answer, None) if self.part in path else (None, None)


# --- one run: 61 seconds is two billed minutes, on GitHub's machines only
check("a run adds up only GitHub's jobs, and sets the unrecognised one aside",
      scan.run_minutes(Fake("/runs/7/jobs", {"jobs": [
          own("kevin-pc"), github("ubuntu-latest"), github("ubuntu-latest"),
          job("kevin-pc", None, None, 0, "skipped"), github("ubuntu-latest-8-core")]}), "o/r", 7),
      (4, ["SELF", "UBUNTU"], {"ubuntu-latest-8-core": 2}, None))
# The quick measurement sees no jobs, only which of GitHub's machines a run used, if any.
check("the quick measurement doesn't bill his own computers either",
      scan.wall_minutes(Fake("/timing", {"billable": {}, "run_duration_ms": 1117000}), "o/r", 7),
      (0, ["SELF"], {}, None))
check("…and still bills GitHub's",
      scan.wall_minutes(Fake("/timing", {"billable": {"UBUNTU": {"total_ms": 0, "jobs": 1}},
                                         "run_duration_ms": 120000}), "o/r", 7),
      (2, ["UBUNTU"], {}, None))


# --- which runs are timed at all
def run(number, path=".github/workflows/ci.yml", event="pull_request", conclusion="success"):
    return {"id": number, "path": path, "event": event, "status": "completed",
            "conclusion": conclusion}


RUNS = [run(1),
        # GitHub's own kinds, free on its machines: Dependabot opening updates, Pages builds
        run(2, "dynamic/dependabot/dependabot-updates", "dynamic"),
        run(3, "dynamic/pages/pages-build-deployment", "dynamic"),
        # another kind GitHub makes up, which is not on its list of free ones
        run(4, "dynamic/something-else", "dynamic"),
        run(5, conclusion="skipped"),
        # the repo's own tests on a Dependabot pull request are an ordinary, billed run
        run(6)]


def listed(total, cap):
    out = scan.scan_repo_phase1(Fake("/actions/runs?", {"total_count": total, "workflow_runs": RUNS}),
                                "r", "main", "o", "2026-12-01", cap)
    return out["run_ids"], out["free_runs"], out["skipped_runs"], out["capped"]


check("free and skipped runs are left out, the rest timed", listed(6, 300), ([1, 4, 6], 2, 1, False))
check("exactly the cap is a full reading", listed(6, 3), ([1, 4, 6], 2, 1, False))
check("one over the cap says so", listed(6, 2), ([1, 4], 2, 1, True))
check("a list GitHub cut off says so too", listed(2500, 300), ([1, 4, 6], 2, 1, True))
