import unittest

from build_scorecard import payout_tier


class PayoutTierTests(unittest.TestCase):
    def tier(
        self,
        completed_max_accounts,
        group_account_count,
        request_max_accounts=0,
        has_payout_requests=True,
        has_request_destinations=True,
        has_completed_destinations=True,
    ):
        return payout_tier(
            has_payout_requests,
            has_request_destinations,
            has_completed_destinations,
            completed_max_accounts,
            group_account_count,
            request_max_accounts,
        )

    def test_completed_share_boundaries(self):
        cases = (
            (4, 10, "4/4"),
            (3, 10, "3/4 — Elevated payout concentration"),
            (3, 12, "3/4 — Elevated payout concentration"),
            (3, 13, "2/4"),
        )
        for completed_max_accounts, group_account_count, expected in cases:
            with self.subTest(
                completed=completed_max_accounts, group=group_account_count
            ):
                self.assertEqual(
                    self.tier(completed_max_accounts, group_account_count),
                    expected,
                )

    def test_minimum_completed_account_boundary(self):
        self.assertEqual(self.tier(3, 5), "4/4")
        self.assertEqual(self.tier(2, 5), "2/4")

    def test_request_and_completed_count_boundaries(self):
        self.assertEqual(self.tier(2, 4), "2/4")
        self.assertEqual(self.tier(1, 4, request_max_accounts=2), "1/4")
        self.assertEqual(self.tier(1, 4, request_max_accounts=1), "0/4")

    def test_too_few_group_accounts_for_highest_tiers(self):
        self.assertEqual(self.tier(2, 2), "2/4")

    def test_missing_destinations_have_no_payout_evidence(self):
        self.assertEqual(
            self.tier(
                0,
                4,
                request_max_accounts=0,
                has_request_destinations=False,
                has_completed_destinations=False,
            ),
            "No payout evidence",
        )

    def test_empty_group_has_no_payout_evidence(self):
        self.assertEqual(
            self.tier(
                0,
                0,
                request_max_accounts=0,
                has_payout_requests=False,
                has_request_destinations=False,
                has_completed_destinations=False,
            ),
            "No payout evidence",
        )


if __name__ == "__main__":
    unittest.main()
