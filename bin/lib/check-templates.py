#!/usr/bin/env python3
"""Prove the templates in this repo are still valid before they get stamped into repos.

The caller stub and the dependabot fragments are TEMPLATES, so nothing else in CI parses
them: actionlint only reads `.github/workflows/`, and a fragment is not even a whole YAML
document on its own. This is the check that stops a broken template from being copied into
a dozen repos before anyone notices. Written 2026-09-11.

It also holds the two things that keep a stranger's pull request from merging anything: the
event the stubs run on, and the shared jobs acting only on pull requests Dependabot opened.

Run from the repo root:  python3 bin/lib/check-templates.py
"""
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
FAILURES: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        FAILURES.append(message)


def check_stub(path: pathlib.Path) -> None:
    """What the template and this repo's own stub must both get right."""
    name = path.name
    doc = yaml.safe_load(path.read_text())
    # PyYAML follows YAML 1.1, where a bare `on:` key is the boolean True. That is a quirk
    # of the parser, not of the file — GitHub reads it as the string "on".
    trigger = doc.get("on", doc.get(True))
    # Exactly this event with exactly these four types. `pull_request_target` never starts in
    # a public repo (GitHub, 2026-12-02), and without `synchronize` a rebased update would
    # keep the merge its earlier head queued.
    want = {"pull_request": {"types": ["opened", "synchronize", "reopened", "ready_for_review"]}}
    check(trigger == want, f"{name}: must run on {want} and nothing else, got {trigger}")
    perms = doc.get("permissions", {})
    for needed in ("contents", "pull-requests", "issues"):
        check(perms.get(needed) == "write", f"{name}: needs `{needed}: write`")
    # …and NOTHING beyond those three. The shared workflow declares no permissions of its own
    # (2026-09-22), so the stub's grant IS the job's token: an extra scope here is an extra
    # scope in every repo enrolled from this template. The failed-test watch's two reads
    # ship commented out, like the watch itself.
    extra = sorted(set(perms) - {"contents", "pull-requests", "issues"})
    check(not extra, f"{name}: grants more than the default workflow uses: {extra}")
    # One job, and it runs the shared rules as they stand on main, never a copy from the PR.
    # Only `uses` and `with`: a `permissions:` on the job would override the block above, and
    # an `if:` or `secrets:` would change who it runs for or what it carries.
    jobs = doc.get("jobs", {})
    check(list(jobs) == ["automerge"] and set(jobs.get("automerge", {})) <= {"uses", "with"},
          f"{name}: must hold the one `automerge` job, with nothing but `uses` and `with`")
    uses = jobs.get("automerge", {}).get("uses", "")
    check(uses == "khglynn/repo-standards/.github/workflows/dependabot-automerge.yml@main",
          f"{name}: no longer points at the shared workflow on main (got {uses!r})")
    print(f"{name}: checked")


def check_template_defaults() -> None:
    text = (ROOT / "templates" / "caller-stub.yml").read_text()
    check("with" not in yaml.safe_load(text)["jobs"]["automerge"],
          "caller-stub.yml: carries an exception (`with:`), which every new repo would inherit")
    for recipe in ("# checks: read", "# statuses: read", "watch-minutes:"):
        check(recipe in text, f"caller-stub.yml: lost the commented recipe line `{recipe}`")


def check_dependabot_only() -> None:
    """Every job in the shared workflow skips a pull request Dependabot didn't open.

    The PR's author, not `github.actor`: the actor is whoever pushed or reopened last, so it
    can read dependabot[bot] on somebody else's pull request. And plain clauses joined with
    `&&` only, so no other clause can let one through.
    """
    path = ROOT / ".github" / "workflows" / "dependabot-automerge.yml"
    jobs = yaml.safe_load(path.read_text())["jobs"]
    for job_id, job in jobs.items():
        cond = " ".join(str(job.get("if", "")).split())
        clauses = [c.strip() for c in cond.split("&&")]
        check("github.event.pull_request.user.login == 'dependabot[bot]'" in clauses
              and "||" not in cond and "(" not in cond,
              f"{path.name}: job `{job_id}` can run on a PR Dependabot didn't open (if: {cond!r})")
    print(f"{path.name}: checked that {len(jobs)} jobs act only on Dependabot's own pull requests")


def check_dependabot_fragments() -> None:
    frag_dir = ROOT / "templates" / "dependabot"
    header = (frag_dir / "_header.yml").read_text()
    fragments = sorted(p for p in frag_dir.glob("*.yml") if p.name != "_header.yml")
    check(bool(fragments), "templates/dependabot/: no fragments found at all")
    for frag in fragments:
        # A fragment is one list item. Splice it onto the header exactly the way bin/enroll
        # does, then parse the result — that is the only thing that proves it composes.
        spliced = header + "\n" + frag.read_text().replace("{{DIRECTORY}}", "/")
        try:
            doc = yaml.safe_load(spliced)
        except yaml.YAMLError as exc:
            FAILURES.append(f"{frag.name}: does not splice into valid YAML — {exc}")
            continue
        check(doc.get("version") == 2, f"{frag.name}: spliced file lost `version: 2`")
        updates = doc.get("updates") or []
        check(len(updates) == 1, f"{frag.name}: expected exactly one update entry, got {len(updates)}")
        if updates:
            entry = updates[0]
            check("package-ecosystem" in entry, f"{frag.name}: no package-ecosystem")
            check(entry.get("labels") == ["dependencies"],
                  f"{frag.name}: must carry the `dependencies` label — it is how a human "
                  f"skimming the PR list sees at a glance which ones are the bot's")
            check("cooldown" in entry, f"{frag.name}: lost its cooldown — that is the supply-chain soak")
        print(f"{frag.name}: ok")


def main() -> int:
    check_stub(ROOT / "templates" / "caller-stub.yml")
    check_stub(ROOT / ".github" / "workflows" / "dependabot-automerge-self.yml")
    check_template_defaults()
    check_dependabot_only()
    check_dependabot_fragments()
    if FAILURES:
        print("\nFAILED:", file=sys.stderr)
        for f in FAILURES:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print("\nall templates ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
