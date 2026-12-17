"""Read-only provenance for a single, pinned merge-group Actions job.

Expectations must come from the operator or protected policy, not a PR or its
artifacts. A matched tuple describes the producing job; it is not an admission
decision, group membership proof, or authority to publish a required check.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .observe import Invalid, git_output, number, require, sha

SCHEMA = "eratw.github_job_source.v1"
API = "https://api.github.com/repos/"
MAX_RESPONSE = 2 * 1024 * 1024


@dataclass(frozen=True)
class Expectation:
    repository: str
    repository_id: int
    run_id: int
    workflow_id: int
    workflow_path: str
    commit: str
    tree: str
    workflow_blob: str
    queue_branch: str
    job_name: str
    app_id: int


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def public_getter(repository):
    # Public read-only access; don't send credentials or follow provider URLs.
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository), "invalid_repository")
    require(not set(repository.split("/")) & {".", ".."}, "invalid_repository")
    opener = build_opener(NoRedirect())

    def get(path):
        request = Request(API + repository + path, headers={
            "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "EraTW-Next-read-only-provenance",
        })
        with opener.open(request, timeout=15) as response:
            raw = response.read(MAX_RESPONSE + 1)
        require(len(raw) <= MAX_RESPONSE, "provider_response_too_large")
        return json.loads(raw)

    return get


def run_identity(run, expected):
    require(number(run["id"]) == expected.run_id and number(run["workflow_id"]) == expected.workflow_id
            and run["path"] == expected.workflow_path, "wrong_workflow_run")
    require(number(run["repository"]["id"]) == number(run["head_repository"]["id"])
            == expected.repository_id, "wrong_run_repository")
    require(run["event"] == "merge_group" and run["head_sha"] == expected.commit
            and run["head_branch"] == expected.queue_branch, "wrong_queue_candidate")
    require(run["status"] == "completed" and run["conclusion"] in {"success", "failure"},
            "run_not_final_success_or_failure")
    return number(run["run_attempt"]), number(run["check_suite_id"]), run["conclusion"]


def verify_source(expected, get, read_objects):
    """Return matched metadata or unverified; the caller's get() must contact GitHub."""
    receipt = {"schema": SCHEMA, "authority": "none"}
    try:
        require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", expected.repository)
                and not set(expected.repository.split("/")) & {".", ".."}, "invalid_repository")
        require(re.fullmatch(r"\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml", expected.workflow_path),
                "unsupported_workflow_path")
        require(expected.queue_branch.startswith("gh-readonly-queue/"), "not_queue_branch")
        require(all(map(number, (expected.repository_id, expected.run_id, expected.workflow_id,
                                 expected.app_id))), "invalid_expected_ids")
        require((sha(expected.tree), sha(expected.workflow_blob)) ==
                read_objects(sha(expected.commit), expected.workflow_path), "wrong_workflow_blob_or_tree")

        run_path = f"/actions/runs/{expected.run_id}"
        attempt, suite, conclusion = run_identity(get(run_path), expected)
        job_list = get(f"{run_path}/attempts/{attempt}/jobs")
        require(job_list["total_count"] == 1 and len(job_list["jobs"]) == 1, "ambiguous_attempt_jobs")
        job = job_list["jobs"][0]
        job_id = number(job["id"])
        require(number(job["run_id"]) == expected.run_id and number(job["run_attempt"]) == attempt
                and job["head_sha"] == expected.commit and job["head_branch"] == expected.queue_branch
                and job["name"] == expected.job_name and job["status"] == "completed"
                and job["conclusion"] == conclusion, "wrong_attempt_job")
        prefix = API + expected.repository + "/check-runs/"
        match = re.fullmatch(re.escape(prefix) + r"([1-9][0-9]*)", job["check_run_url"])
        require(match is not None, "wrong_check_run_url")
        check_id = int(match[1])
        check = get(f"/check-runs/{check_id}")
        require(number(check["id"]) == check_id and number(check["app"]["id"]) == expected.app_id
                and number(check["check_suite"]["id"]) == suite and check["name"] == expected.job_name
                and check["head_sha"] == expected.commit and check["status"] == "completed"
                and check["conclusion"] == conclusion and check["details_url"] == job["html_url"],
                "wrong_check_producer_or_result")
        require(run_identity(get(run_path), expected) == (attempt, suite, conclusion), "run_changed")
        return {**receipt, "status": "source_matched", "event": "merge_group", "conclusion": conclusion,
                "repository_id": expected.repository_id, "candidate_sha": expected.commit,
                "candidate_tree": expected.tree, "queue_branch": expected.queue_branch,
                "workflow_id": expected.workflow_id, "workflow_path": expected.workflow_path,
                "workflow_blob": expected.workflow_blob, "run_id": expected.run_id,
                "run_attempt": attempt, "job_id": job_id, "check_run_id": check_id,
                "check_suite_id": suite, "producer_app_id": expected.app_id}
    except Invalid as exc:
        return {**receipt, "status": "unverified", "reason": str(exc)}
    except (KeyError, TypeError, ValueError, OSError, RecursionError):
        return {**receipt, "status": "unverified", "reason": "provider_or_git_facts_unavailable"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True, help="local Git object store")
    for arg in Expectation.__annotations__:
        parser.add_argument("--" + arg.replace("_", "-"),
                            type=int if Expectation.__annotations__[arg] is int else str, required=True)
    args = parser.parse_args()
    expected = Expectation(**{k: getattr(args, k) for k in Expectation.__annotations__})

    def read_objects(commit, path):
        return (git_output(args.repo, "rev-parse", "--verify", commit + "^{tree}"),
                git_output(args.repo, "rev-parse", "--verify", commit + ":" + path))

    try:
        result = verify_source(expected, public_getter(expected.repository), read_objects)
    except (Invalid, URLError, ValueError):
        result = {"schema": SCHEMA, "authority": "none", "status": "unverified",
                  "reason": "provider_unavailable"}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "source_matched" else 2


if __name__ == "__main__":
    raise SystemExit(main())
