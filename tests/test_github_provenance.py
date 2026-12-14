"""Tests use synthetic API replies; hosted evidence is replayed separately."""
from copy import deepcopy
import unittest

from tools.review.github_provenance import Expectation, verify_source


class GithubProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.e = Expectation("test-owner/test-repo", 11, 22, 33, ".github/workflows/gate.yml",
                             "a" * 40, "b" * 40, "c" * 40, "gh-readonly-queue/pilot/test/pr-1-base",
                             "canary", 44)
        self.run = dict(id=22, workflow_id=33, path=self.e.workflow_path,
                        repository={"id": 11}, head_repository={"id": 11},
                        head_sha=self.e.commit, head_branch=self.e.queue_branch, event="merge_group",
                        run_attempt=1, status="completed", check_suite_id=55, conclusion="success")
        self.job = dict(id=66, run_id=22, run_attempt=1, name="canary",
                        head_sha=self.e.commit, head_branch=self.e.queue_branch, status="completed",
                        conclusion="success", html_url="https://github.com/test-owner/test-repo/actions/runs/22/job/66",
                        check_run_url="https://api.github.com/repos/test-owner/test-repo/check-runs/77")
        self.check = dict(id=77, name="canary", app={"id": 44}, check_suite={"id": 55},
                          status="completed", conclusion="success", head_sha=self.e.commit,
                          details_url=self.job["html_url"])
        self.second = None
        self.objects = (self.e.tree, self.e.workflow_blob)
        self.calls = []
        self.jobs = [self.job]

    def get(self, path):
        self.calls.append(path)
        if path == "/actions/runs/22":
            result = self.second if self.calls.count(path) == 2 and self.second is not None else self.run
        elif path == "/actions/runs/22/attempts/1/jobs":
            result = dict(total_count=len(self.jobs), jobs=self.jobs)
        elif path == "/check-runs/77":
            result = self.check
        else:
            raise AssertionError(path)
        return deepcopy(result)

    def verify(self):
        return verify_source(self.e, self.get, lambda _commit, _path: self.objects)

    def test_exact_provider_bundle_is_only_a_fact(self):
        receipt = self.verify()
        self.assertEqual((receipt["status"], receipt["authority"], receipt["conclusion"]),
                         ("source_matched", "none", "success"))
        self.assertEqual((receipt["run_attempt"], receipt["check_run_id"]), (1, 77))
        self.assertEqual(len(self.calls), 4)

    def test_bound_negative_remains_negative(self):
        for x in (self.run, self.job, self.check):
            x["conclusion"] = "failure"
        receipt = self.verify()
        self.assertEqual((receipt["status"], receipt["conclusion"], receipt["authority"]),
                         ("source_matched", "failure", "none"))

    def test_reject_different_workflow_blob_or_tree(self):
        for objects in [(self.e.tree, "e" * 40), ("f" * 40, self.e.workflow_blob)]:
            with self.subTest(objects=objects):
                self.objects = objects
                self.assertEqual(self.verify()["status"], "unverified")

    def test_reject_same_name_from_different_app_or_suite(self):
        for field, bad in (("app", {"id": 3}), ("check_suite", {"id": 56})):
            with self.subTest(field=field):
                old = self.check[field]
                self.check[field] = bad
                self.assertEqual(self.verify()["status"], "unverified")
                self.check[field] = old

    def test_reject_rerun_during_collection(self):
        self.second = dict(self.run, run_attempt=2)
        self.assertEqual(self.verify()["status"], "unverified")

    def test_never_follow_job_supplied_external_url(self):
        self.job["check_run_url"] = "https://invalid.example/check-runs/77"
        self.assertEqual(self.verify()["status"], "unverified")
        self.assertEqual(len(self.calls), 2)

    def test_reject_non_queue_stale_or_incomplete_source(self):
        for row, field, bad in (
            (self.run, "event", "pull_request"), (self.run, "head_sha", "e" * 40),
            (self.run, "head_branch", self.e.queue_branch + "-other"),
            (self.job, "run_attempt", 2), (self.check, "status", "in_progress"),
            (self.check, "head_sha", "e" * 40),
        ):
            with self.subTest(field=field):
                self.calls.clear()
                good = row[field]
                row[field] = bad
                self.assertEqual(self.verify()["status"], "unverified")
                row[field] = good

    def test_reject_ambiguous_job_list(self):
        self.jobs.append(dict(self.job, id=67))
        self.assertEqual(self.verify()["status"], "unverified")
