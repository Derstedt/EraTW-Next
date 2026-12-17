"""Synthetic GraphQL snapshots, not observations of a live merge group."""
from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import Mock, call, patch

from tools.review.queue_entry import QUERY, Expectation, verify_entry


class QueueEntryTests(unittest.TestCase):
    def setUp(self):
        self.e = Expectation("test-owner/test-repo", 11, "refs/heads/pilot/test", "a" * 40,
                             "entry-1", 22, "b" * 40, "c" * 40)
        self.pr = dict(number=22, state="OPEN", isDraft=False, repository={"databaseId": 11},
                       baseRefName="pilot/test", baseRefOid=self.e.base_sha,
                       headRefOid=self.e.pr_head_sha, headRef={"target": {"oid": self.e.pr_head_sha}},
                       mergeQueueEntry={"id": "entry-1"})
        self.entry = dict(id="entry-1", position=1, state="AWAITING_CHECKS", pullRequest=self.pr,
                          enqueuedAt="2026-12-14T00:00:00Z", baseCommit={"oid": self.e.base_sha},
                          headCommit={"oid": self.e.group_sha})
        self.page = dict(hasNextPage=False, hasPreviousPage=False)
        self.entries = dict(totalCount=1, pageInfo=self.page, nodes=[self.entry])
        self.queue = dict(id="queue-1", entries=self.entries)
        self.ref = dict(prefix="refs/heads/", name="pilot/test", target={"oid": self.e.base_sha})
        self.repo = dict(nameWithOwner=self.e.repository, databaseId=11, ref=self.ref,
                         mergeQueue=self.queue)
        self.reply = {"data": {"repository": self.repo}}
        self.first = deepcopy(self.reply)

    def reject(self, read):
        result = verify_entry(self.e, read)
        self.assertEqual((result["status"], result["authority"]), ("unverified", "none"))
        self.assertNotIn("candidate_sha", result)

    def test_reject_empty_multiple_or_incomplete_queue(self):
        for row, key, value in (
            (self.repo, "mergeQueue", None), (self.entries, "nodes", []),
            (self.entries, "nodes", [None]), (self.entries, "nodes", [self.entry] * 2),
            (self.entries, "totalCount", 2), (self.entries, "totalCount", True),
            (self.page, "hasNextPage", True), (self.page, "hasPreviousPage", 0),
            (self.reply, "errors", [{"message": "partial"}]),
        ):
            with self.subTest(key=key, value=value), patch.dict(row, {key: value}):
                read = Mock(side_effect=[self.reply, self.first])
                self.reject(read)
                self.assertEqual(read.call_count, 1)

    def test_reject_drift_on_last_read(self):
        for row, key, value in (
            (self.repo, "nameWithOwner", "other/test-repo"), (self.repo, "databaseId", 12),
            (self.ref, "prefix", "refs/tags/"), (self.ref, "name", "main"),
            (self.ref, "target", {"oid": "d" * 40}), (self.queue, "id", "queue-2"),
            (self.entry, "id", "entry-2"), (self.entry, "position", 0),
            (self.entry, "enqueuedAt", "2026-12-14T00:01:00Z"), (self.entry, "state", "MERGEABLE"),
            (self.entry, "state", "UNMERGEABLE"), (self.entry, "baseCommit", None),
            (self.entry, "baseCommit", {"oid": "d" * 40}), (self.entry, "headCommit", None),
            (self.entry, "headCommit", {"oid": self.e.pr_head_sha}),
            (self.entry, "headCommit", {"oid": "d" * 40}), (self.pr, "number", 23),
            (self.pr, "repository", {"databaseId": 12}), (self.pr, "state", "CLOSED"),
            (self.pr, "isDraft", True), (self.pr, "isDraft", 0), (self.pr, "baseRefName", "main"),
            (self.pr, "baseRefOid", "d" * 40), (self.pr, "headRefOid", "d" * 40),
            (self.pr, "headRef", None), (self.pr, "mergeQueueEntry", {"id": "entry-2"}),
        ):
            with self.subTest(key=key, value=value), patch.dict(row, {key: value}):
                self.reject(Mock(side_effect=[self.first, self.reply]))

    def test_reject_empty_queue_and_reentry_even_with_same_commits(self):
        self.entries.update(totalCount=0, nodes=[])
        result = verify_entry(self.e, Mock(return_value=self.reply))
        self.assertEqual(result["reason"], "not_single_entry")
        self.entries.update(totalCount=1, nodes=[self.entry])
        self.entry["id"] = "entry-2"
        self.pr["mergeQueueEntry"] = {"id": "entry-2"}
        self.reject(Mock(side_effect=[self.first, self.reply]))

    def test_reject_missing_fields_and_cached_reply(self):
        del self.page["hasNextPage"]
        self.reject(Mock(side_effect=[self.first, self.reply]))
        self.reject(Mock(return_value=self.first))
        self.reject(Mock(side_effect=[self.first, TimeoutError()]))

    def test_invalid_pins_do_not_query(self):
        for changes in (dict(repository="../bad"), dict(repository_id=True), dict(pr_number=0),
                        dict(target_ref="pilot/test"), dict(target_ref="refs/heads/../bad"),
                        dict(entry_id=" "), dict(base_sha="abc"), dict(pr_head_sha="0" * 40),
                        dict(group_sha=self.e.pr_head_sha), dict(group_sha=self.e.base_sha)):
            with self.subTest(changes=changes):
                read = Mock()
                result = verify_entry(replace(self.e, **changes), read)
                self.assertEqual(result["status"], "unverified")
                read.assert_not_called()

    def test_match_is_only_a_fact_and_each_attempt_reads_again(self):
        read = Mock(side_effect=[self.first, self.reply, {"data": None}])
        result = verify_entry(self.e, read)
        self.assertEqual((result["status"], result["authority"]), ("entry_matched", "none"))
        self.assertEqual((result["entry_id"], result["pr_head_sha"], result["candidate_sha"]),
                         (self.e.entry_id, self.e.pr_head_sha, self.e.group_sha))
        variables = dict(owner="test-owner", name="test-repo", branch="pilot/test", ref=self.e.target_ref)
        self.assertEqual(read.call_args_list, [call(QUERY, variables)] * 2)
        self.reject(read)
        self.assertEqual(read.call_count, 3)
