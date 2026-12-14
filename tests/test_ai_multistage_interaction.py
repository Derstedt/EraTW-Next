from dataclasses import replace
import unittest

from tools.ai.multistage_interaction import (
    Confirmation, Opportunity, Settlement, Wait, assess,
)


class MultiStageTests(unittest.TestCase):
    def setUp(self):
        self.offer = Wait("session-original", "branch-a", 12, "decision-one")
        self.prompt = Wait("session-original", "branch-a", 14, "decision-confirm")
        self.following = Wait("session-original", "branch-a", 17, "decision-after")
        self.opportunity = Opportunity(self.offer, self.prompt, "event-01", "gardener", ("invite", "walk"))
        self.yes = Confirmation(self.prompt, "event-01", "gardener", "accept", self.following, "invite")
        self.settled = Settlement(self.following, self.prompt, "event-01", "gardener", "recorded", "invite")

    def assess(self, intent="invite", confirmation=None, settlement=None, opportunity=None, current=None):
        return assess(opportunity or self.opportunity, intent, confirmation, settlement,
                      current=self.following if current is None else current)

    def test_only_final_same_native_evidence_is_recordable(self):
        self.assertEqual(self.assess().status, "awaiting-confirmation")
        self.assertEqual(self.assess(confirmation=self.yes).status, "awaiting-native-fact")
        queued = replace(self.settled, outcome="queued")
        self.assertFalse(self.assess(confirmation=self.yes, settlement=queued).recordable)
        self.assertTrue(self.assess(confirmation=self.yes, settlement=self.settled).recordable)
        self.assertFalse(self.assess(settlement=self.settled).recordable)

    def test_refusal_and_wrong_participant_do_not_become_an_agreement(self):
        no = replace(self.yes, selection="refuse")
        self.assertEqual(self.assess(confirmation=no, settlement=self.settled).status, "refused")
        stranger = replace(self.settled, participant="visitor")
        self.assertFalse(self.assess(confirmation=self.yes, settlement=stranger).recordable)
        self.assertEqual(self.assess(intent="outside").status, "not-advertised")

    def test_cannot_reuse_other_branch_or_same_wait_for_two_phases(self):
        old = replace(self.prompt, branch="yesterday")
        self.assertFalse(self.assess(confirmation=replace(self.yes, wait=old), settlement=self.settled).recordable)
        self.assertFalse(self.assess(opportunity=replace(self.opportunity, confirm=self.offer),
                                     confirmation=self.yes, settlement=self.settled).recordable)
        later_unrelated = replace(self.following, request=18, decision="unrelated")
        self.assertFalse(self.assess(confirmation=self.yes,
                                     settlement=replace(self.settled, observed=later_unrelated)).recordable)

    def test_other_advertised_intent_or_active_epoch_cannot_use_prior_settlement(self):
        self.assertFalse(self.assess(intent="walk", confirmation=self.yes, settlement=self.settled).recordable)
        self.assertFalse(self.assess(confirmation=self.yes, settlement=replace(self.settled, intent="walk")).recordable)
        self.assertFalse(self.assess(confirmation=self.yes, settlement=self.settled,
                                     current=replace(self.following, branch="yesterday")).recordable)
        self.assertFalse(assess(self.opportunity, "invite", self.yes, self.settled).recordable)
