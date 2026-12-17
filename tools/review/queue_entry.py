"""Read-only evidence for one pinned GitHub merge queue entry.

Use protected expectations, including the original entry ID and an independent
merge_group candidate SHA (not the PR head or a value inferred from the queue).
Call verify_entry again immediately before any publication; a result is neither
reusable authorization nor an atomic guarantee against subsequent queue changes.
"""
from dataclasses import dataclass
from datetime import datetime
import re

from .observe import Invalid, number, require, sha

SCHEMA = "eratw.github_queue_entry.v1"
QUERY = """query QueueEntry($owner: String!, $name: String!, $branch: String!, $ref: String!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner databaseId
    ref(qualifiedName: $ref) { prefix name target { oid } }
    mergeQueue(branch: $branch) {
      id
      entries(first: 2) {
        totalCount pageInfo { hasNextPage hasPreviousPage }
        nodes {
          id position enqueuedAt state baseCommit { oid } headCommit { oid }
          pullRequest {
            number state isDraft repository { databaseId }
            baseRefName baseRefOid headRefOid headRef { target { oid } }
            mergeQueueEntry { id }
          }
        }
      }
    }
  }
}"""


@dataclass(frozen=True)
class Expectation:
    repository: str
    repository_id: int
    target_ref: str
    base_sha: str
    entry_id: str
    pr_number: int
    pr_head_sha: str
    group_sha: str


def _variables(expected):
    require(isinstance(expected, Expectation), "invalid_expectation")
    require(re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", expected.repository), "invalid_repository")
    owner, name = expected.repository.split("/")
    require(name not in {".", ".."}, "invalid_repository")
    number(expected.repository_id)
    number(expected.pr_number)
    require(re.fullmatch(r"[!-~]+", expected.entry_id), "invalid_entry_id")
    # Restrict the pilot to simple branch names, never a tag or an implicit default.
    ref = expected.target_ref
    require(isinstance(ref, str) and ref.startswith("refs/heads/"), "invalid_target_ref")
    branch = ref.removeprefix("refs/heads/")
    require(not branch.startswith("-") and ".." not in branch and all(
        re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", part) and not part.endswith((".", ".lock"))
        for part in branch.split("/")), "invalid_target_ref")
    commits = {sha(expected.base_sha), sha(expected.pr_head_sha), sha(expected.group_sha)}
    require(len(commits) == 3 and "0" * 40 not in commits, "invalid_candidate")
    return dict(owner=owner, name=name, branch=branch, ref=ref)


def _snapshot(reply, expected, branch):
    require(isinstance(reply, dict) and "errors" not in reply, "incomplete_graphql_response")
    repo = reply["data"]["repository"]
    require(repo["nameWithOwner"] == expected.repository
            and number(repo["databaseId"]) == expected.repository_id, "wrong_repository")
    ref = repo["ref"]
    require(ref["prefix"] == "refs/heads/" and ref["name"] == branch
            and ref["target"]["oid"] == expected.base_sha, "wrong_current_base")
    queue = repo["mergeQueue"]
    require(re.fullmatch(r"[!-~]+", queue["id"]), "invalid_queue_id")
    entries = queue["entries"]
    page = entries["pageInfo"]
    nodes = entries["nodes"]
    count = entries["totalCount"]
    require(type(count) is int and count == 1 and isinstance(nodes, list) and len(nodes) == 1
            and page["hasNextPage"] is False and page["hasPreviousPage"] is False, "not_single_entry")
    entry = nodes[0]
    require(entry["id"] == expected.entry_id, "wrong_entry")
    # The schema does not specify the position origin. Count and pagination
    # establish the singleton; compare the reported position across reads.
    position = entry["position"]
    require(type(position) is int and position in (0, 1), "invalid_position")
    require(entry["state"] in ("AWAITING_CHECKS", "MERGEABLE"), "entry_not_ready_for_observation")
    require(datetime.fromisoformat(entry["enqueuedAt"]).tzinfo is not None, "invalid_enqueue_time")
    pr = entry["pullRequest"]
    require(number(pr["repository"]["databaseId"]) == expected.repository_id
            and number(pr["number"]) == expected.pr_number and pr["mergeQueueEntry"]["id"] == expected.entry_id
            and pr["state"] == "OPEN" and pr["isDraft"] is False, "wrong_or_inactive_pr")
    require(pr["baseRefName"] == branch and pr["baseRefOid"] == expected.base_sha
            and pr["headRefOid"] == pr["headRef"]["target"]["oid"] == expected.pr_head_sha, "wrong_pr_refs")
    # GitHub describes headCommit only as the entry head. Never infer a group
    # from it: require equality with the separately pinned merge_group SHA.
    require(entry["baseCommit"]["oid"] == expected.base_sha
            and entry["headCommit"]["oid"] == expected.group_sha, "wrong_entry_commits")
    return dict(queue_id=queue["id"], position=position, enqueued_at=entry["enqueuedAt"],
                entry_state=entry["state"])


def verify_entry(expected, read):
    """read(query, variables) must fetch fresh GitHub data and return the full JSON envelope."""
    receipt = {"schema": SCHEMA, "authority": "none"}
    try:
        variables = _variables(expected)
        first = read(QUERY, variables.copy())
        snapshot = _snapshot(first, expected, variables["branch"])
        last = read(QUERY, variables.copy())
        require(last is not first, "reused_response")
        require(_snapshot(last, expected, variables["branch"]) == snapshot, "queue_changed")
        return {**receipt, **snapshot, "status": "entry_matched", "repository": expected.repository,
                "repository_id": expected.repository_id, "target_ref": expected.target_ref,
                "base_sha": expected.base_sha, "entry_id": expected.entry_id, "pr_number": expected.pr_number,
                "pr_head_sha": expected.pr_head_sha, "candidate_sha": expected.group_sha}
    except Invalid as exc:
        return {**receipt, "status": "unverified", "reason": str(exc)}
    except (KeyError, TypeError, ValueError, OSError, RecursionError):
        return {**receipt, "status": "unverified", "reason": "provider_facts_unavailable"}
