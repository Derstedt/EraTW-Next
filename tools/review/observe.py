"""Observe candidate identity. Output is never an approval or a signed receipt."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess

SHA = re.compile(r"[0-9a-f]{40}")
SCHEMA = "eratw.review_observation.v1"
EVENT_LIMIT = 4 * 1024 * 1024


class Invalid(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def sha(value):
    require(isinstance(value, str) and SHA.fullmatch(value), "invalid_sha")
    return value


def number(value):
    require(type(value) is int and value > 0, "invalid_id")
    return value


def git(repo, *args):
    # Ambient repository selectors and replace refs must not change what HEAD means.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    try:
        return subprocess.run(["git", "--no-replace-objects", *args], cwd=repo, env=env,
                              capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Invalid("git_unavailable") from exc


def git_output(repo, *args):
    result = git(repo, *args)
    require(result.returncode == 0, "git_object_unavailable")
    return result.stdout.strip()


def read_payload(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "invalid_event_json")
            result[key] = value
        return result

    def reject_constant(_):
        raise Invalid("invalid_event_json")

    with path.open("rb") as file:
        raw = file.read(EVENT_LIMIT + 1)
    require(len(raw) <= EVENT_LIMIT, "event_too_large")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)


def observe(repo, event, payload, candidate):
    require(event in {"pull_request", "merge_group"}, "unsupported_event")
    repo_id = number(payload["repository"]["id"])
    actual = sha(git_output(repo, "rev-parse", "--verify", "HEAD^{commit}"))
    require(actual == sha(candidate), "candidate_mismatch")
    tree = sha(git_output(repo, "rev-parse", "--verify", "HEAD^{tree}"))
    # Read raw parent headers rather than trusting the event or shallow rev-list.
    headers = git_output(repo, "cat-file", "commit", actual).partition("\n\n")[0]
    parents = [sha(line[7:]) for line in headers.splitlines() if line.startswith("parent ")]
    if event == "pull_request":
        pr = payload["pull_request"]
        require(pr["state"] == "open" and type(pr["draft"]) is bool, "pr_state_unusable")
        require(number(payload["number"]) == number(pr["number"]), "pr_number_mismatch")
        require(number(pr["base"]["repo"]["id"]) == repo_id, "base_repo_mismatch")
        base, head = sha(pr["base"]["sha"]), sha(pr["head"]["sha"])
        require(parents == [base, head], "pr_parent_mismatch")
        ref, subject = "refs/heads/" + pr["base"]["ref"], {
            "pr_number": pr["number"], "draft": pr["draft"], "pr_head_sha": head}
        status, reason = "observed", None
    else:
        require(payload["action"] == "checks_requested", "unsupported_group_action")
        group = payload["merge_group"]
        base, ref = sha(group["base_sha"]), group["base_ref"]
        require(actual == sha(group["head_sha"]), "group_head_mismatch")
        require(parents and (base == parents[0] or git(
            repo, "merge-base", "--is-ancestor", base, parents[0]).returncode == 0),
            "group_base_mismatch")
        # The group SHA and Git objects do not establish a trusted PR roster.
        subject = {"members": None}
        status, reason = "incomplete", "group_members_unverified"
    require(isinstance(ref, str) and ref.startswith("refs/heads/")
            and git(repo, "check-ref-format", ref).returncode == 0, "invalid_target_ref")
    return {"status": status, "reason": reason,
            "subject": {"repository_id": repo_id, "target_ref": ref, "event_base_sha": base,
                        "event_type": event, **subject},
            "checkout": {"commit": actual, "tree": tree, "parents": parents}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--event-name", required=True)
    parser.add_argument("--event-file", required=True, type=Path)
    parser.add_argument("--candidate", required=True, help="expected SHA, e.g. GITHUB_SHA")
    args = parser.parse_args()
    try:
        result = observe(args.repo, args.event_name, read_payload(args.event_file), args.candidate)
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        if isinstance(exc, Invalid):
            reason = str(exc)
        elif isinstance(exc, (json.JSONDecodeError, UnicodeError, RecursionError)):
            reason = "invalid_event_json"
        else:
            reason = "event_unavailable" if isinstance(exc, OSError) else "invalid_event_shape"
        result = {"status": "invalid", "reason": reason}
    print(json.dumps({"schema": SCHEMA, "authority": "none",
                      "producer_provenance": "unverified", **result}, sort_keys=True))
    return 2 if result["status"] == "invalid" else 0


if __name__ == "__main__":
    raise SystemExit(main())
