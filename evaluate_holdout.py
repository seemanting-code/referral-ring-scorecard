import argparse
import csv
import hashlib
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, Mapping, Optional, Set, Tuple

import build_scorecard


ROOT = Path(__file__).resolve().parent
ANSWER_KEY_HEADERS = {"account_id", "scenario", "group_id", "role"}
SCENARIOS = {
    "planted_ring",
    "benign_event",
    "benign_shared_device",
    "background",
}
SCENARIO_ORDER = (
    "planted_ring",
    "benign_event",
    "benign_shared_device",
    "background",
)
SCENARIO_LABELS = {
    "planted_ring": "Planted ring",
    "benign_event": "Benign event",
    "benign_shared_device": "Benign shared-device",
    "background": "Background",
}
EXPECTED_HOLDOUT_GROUPS = 71
EXPECTED_DEVELOPMENT_GROUPS = 415
APPROVAL_TEXT = "RUN HOLDOUT ONCE"

Destination = Tuple[str, str]


@dataclass(frozen=True)
class GroupEvidence:
    referrer_id: str
    account_ids: FrozenSet[str]
    request_count: int
    request_destinations: Mapping[Destination, FrozenSet[str]]
    completed_destinations: Mapping[Destination, FrozenSet[str]]


@dataclass(frozen=True)
class AnswerKeyRow:
    scenario: str
    group_id: str


@dataclass(frozen=True)
class ScoredGroup:
    score: Optional[int]
    evidence: GroupEvidence
    scenario: str


def _load_accounts(accounts_path):
    accounts = {}
    with build_scorecard.csv_rows(
        accounts_path, build_scorecard.REQUIRED_HEADERS["accounts.csv"]
    ) as rows:
        for line_number, row in rows:
            account_id = build_scorecard.required_text(
                row, "account_id", "accounts.csv", line_number
            )
            if account_id in accounts:
                raise ValueError(
                    f"accounts.csv, line {line_number}: duplicate account_id"
                )
            accounts[account_id] = build_scorecard.parse_utc(
                row["created_at_utc"],
                "accounts.csv",
                line_number,
                "created_at_utc",
            )

    eligible_accounts = {
        account_id
        for account_id, created_at in accounts.items()
        if created_at < build_scorecard.CUTOFF
    }

    return accounts, eligible_accounts


def _load_referral_groups(referrals_path, accounts, eligible_accounts):
    referees_by_referrer = {}
    all_referral_ids = set()
    with build_scorecard.csv_rows(
        referrals_path, build_scorecard.REQUIRED_HEADERS["referrals.csv"]
    ) as rows:
        for line_number, row in rows:
            referral_id = build_scorecard.required_text(
                row, "referral_id", "referrals.csv", line_number
            )
            if referral_id in all_referral_ids:
                raise ValueError(
                    f"referrals.csv, line {line_number}: duplicate referral_id"
                )
            all_referral_ids.add(referral_id)

            referrer_id = build_scorecard.required_text(
                row, "referrer_account_id", "referrals.csv", line_number
            )
            referee_id = build_scorecard.required_text(
                row, "referee_account_id", "referrals.csv", line_number
            )
            if referrer_id not in accounts or referee_id not in accounts:
                raise ValueError(
                    f"referrals.csv, line {line_number}: account reference not found"
                )

            sent_at = build_scorecard.parse_utc(
                row["referral_sent_at_utc"],
                "referrals.csv",
                line_number,
                "referral_sent_at_utc",
            )
            signup_at = build_scorecard.parse_utc(
                row["referee_signup_at_utc"],
                "referrals.csv",
                line_number,
                "referee_signup_at_utc",
            )
            if signup_at < sent_at:
                raise ValueError(
                    f"referrals.csv, line {line_number}: signup precedes invite"
                )

            if (
                signup_at >= build_scorecard.CUTOFF
                or referrer_id not in eligible_accounts
                or referee_id not in eligible_accounts
            ):
                continue

            referees_by_referrer.setdefault(referrer_id, set()).add(referee_id)

    groups_by_account = defaultdict(set)
    for referrer_id, referee_ids in referees_by_referrer.items():
        groups_by_account[referrer_id].add(referrer_id)
        for referee_id in referee_ids:
            groups_by_account[referee_id].add(referrer_id)

    return referees_by_referrer, groups_by_account


def _load_payout_evidence(payouts_path, accounts, groups_by_account):
    payout_requests = Counter()
    request_destinations = defaultdict(lambda: defaultdict(set))
    completed_destinations = defaultdict(lambda: defaultdict(set))
    seen_payout_ids = set()

    with build_scorecard.csv_rows(
        payouts_path, build_scorecard.REQUIRED_HEADERS["payouts.csv"]
    ) as rows:
        for line_number, row in rows:
            payout_id = build_scorecard.required_text(
                row, "payout_id", "payouts.csv", line_number
            )
            if payout_id in seen_payout_ids:
                raise ValueError(
                    f"payouts.csv, line {line_number}: duplicate payout_id"
                )
            seen_payout_ids.add(payout_id)

            account_id = build_scorecard.required_text(
                row, "account_id", "payouts.csv", line_number
            )
            if account_id not in accounts:
                raise ValueError(
                    f"payouts.csv, line {line_number}: account reference not found"
                )

            requested_at = build_scorecard.parse_utc(
                row["requested_at_utc"],
                "payouts.csv",
                line_number,
                "requested_at_utc",
            )
            resolved_at = build_scorecard.parse_utc(
                row["resolved_at_utc"],
                "payouts.csv",
                line_number,
                "resolved_at_utc",
                optional=True,
            )
            if requested_at >= build_scorecard.CUTOFF:
                continue

            referrer_ids = groups_by_account.get(account_id, ())
            if not referrer_ids:
                continue

            if resolved_at is not None and resolved_at < build_scorecard.CUTOFF:
                status = build_scorecard.required_text(
                    row, "status", "payouts.csv", line_number
                )
                if status not in {"completed", "failed"}:
                    raise ValueError(
                        f"payouts.csv, line {line_number}: resolved payout status "
                        "must be completed or failed"
                    )
            else:
                status = "pending"

            destination_type = row["destination_type"].strip()
            destination_id = row["destination_id"].strip()
            destination = (
                (destination_type, destination_id)
                if destination_type and destination_id
                else None
            )

            for referrer_id in referrer_ids:
                payout_requests[referrer_id] += 1
                if destination is not None:
                    request_destinations[referrer_id][destination].add(account_id)

                if status == "completed" and destination is not None:
                    completed_destinations[referrer_id][destination].add(account_id)

    return payout_requests, request_destinations, completed_destinations


def _build_group_evidence(
    referees_by_referrer,
    payout_requests,
    request_destinations,
    completed_destinations,
):
    groups = {}
    for referrer_id, referee_ids in referees_by_referrer.items():
        groups[referrer_id] = GroupEvidence(
            referrer_id=referrer_id,
            account_ids=frozenset(referee_ids | {referrer_id}),
            request_count=payout_requests[referrer_id],
            request_destinations={
                destination: frozenset(account_ids)
                for destination, account_ids in request_destinations.get(
                    referrer_id, {}
                ).items()
            },
            completed_destinations={
                destination: frozenset(account_ids)
                for destination, account_ids in completed_destinations.get(
                    referrer_id, {}
                ).items()
            },
        )

    return groups


def load_group_evidence(data_dir: Path) -> Tuple[Dict[str, GroupEvidence], Set[str]]:
    paths = {
        name: data_dir / name
        for name in ("accounts.csv", "referrals.csv", "payouts.csv")
    }
    for path in paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"required CSV not found: {path}")

    accounts, eligible_accounts = _load_accounts(paths["accounts.csv"])
    referees_by_referrer, groups_by_account = _load_referral_groups(
        paths["referrals.csv"], accounts, eligible_accounts
    )
    (
        payout_requests,
        request_destinations,
        completed_destinations,
    ) = _load_payout_evidence(paths["payouts.csv"], accounts, groups_by_account)
    groups = _build_group_evidence(
        referees_by_referrer,
        payout_requests,
        request_destinations,
        completed_destinations,
    )

    return groups, set(accounts)


def load_answer_key(
    answer_key_path: Path, account_ids: Set[str]
) -> Dict[str, AnswerKeyRow]:
    answer_key = {}
    with build_scorecard.csv_rows(
        answer_key_path, ANSWER_KEY_HEADERS
    ) as rows:
        for line_number, row in rows:
            account_id = build_scorecard.required_text(
                row, "account_id", answer_key_path.name, line_number
            )
            if account_id in answer_key:
                raise ValueError(
                    f"{answer_key_path.name}, line {line_number}: "
                    "duplicate account_id"
                )
            if account_id not in account_ids:
                raise ValueError(
                    f"{answer_key_path.name}, line {line_number}: "
                    "account reference not found"
                )

            scenario = build_scorecard.required_text(
                row, "scenario", answer_key_path.name, line_number
            )
            if scenario not in SCENARIOS:
                raise ValueError(
                    f"{answer_key_path.name}, line {line_number}: "
                    "unknown scenario"
                )
            answer_key[account_id] = AnswerKeyRow(
                scenario=scenario,
                group_id=row["group_id"].strip(),
            )

    if set(answer_key) != account_ids:
        missing_count = len(account_ids - set(answer_key))
        raise ValueError(
            f"{answer_key_path.name}: missing labels for {missing_count} accounts"
        )

    return answer_key


class UnionFind:
    def __init__(self, values):
        self.parent = {value: value for value in values}
        self.rank = {value: 0 for value in values}

    def find(self, value):
        root = value
        while self.parent[root] != root:
            root = self.parent[root]

        while self.parent[value] != value:
            next_value = self.parent[value]
            self.parent[value] = root
            value = next_value
        return root

    def union(self, left, right):
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return

        if self.rank[left_root] < self.rank[right_root]:
            left_root, right_root = right_root, left_root
        self.parent[right_root] = left_root
        if self.rank[left_root] == self.rank[right_root]:
            self.rank[left_root] += 1


def assign_split(
    account_ids: Set[str],
    groups: Mapping[str, GroupEvidence],
    answer_key: Mapping[str, AnswerKeyRow],
) -> Tuple[list, list]:
    components = UnionFind(account_ids)
    accounts_by_group_id = defaultdict(list)

    for account_id, label in answer_key.items():
        if label.group_id:
            accounts_by_group_id[label.group_id].append(account_id)

    for members in accounts_by_group_id.values():
        first_member = members[0]
        for account_id in members[1:]:
            components.union(first_member, account_id)

    for evidence in groups.values():
        for account_id in evidence.account_ids:
            components.union(evidence.referrer_id, account_id)

    minimum_account_by_root = {}
    for account_id in account_ids:
        root = components.find(account_id)
        current_minimum = minimum_account_by_root.get(root)
        if current_minimum is None or account_id < current_minimum:
            minimum_account_by_root[root] = account_id

    holdout_by_root = {}
    for root, minimum_account_id in minimum_account_by_root.items():
        digest = hashlib.sha256(
            f"payout-scorecard-v1:{minimum_account_id}".encode("utf-8")
        ).digest()
        component_number = int.from_bytes(digest[:8], "big", signed=False)
        holdout_by_root[root] = component_number % 5 == 0

    holdout_referrers = []
    development_referrers = []
    for referrer_id in groups:
        root = components.find(referrer_id)
        if holdout_by_root[root]:
            holdout_referrers.append(referrer_id)
        else:
            development_referrers.append(referrer_id)

    return holdout_referrers, development_referrers


def maximum_destination_accounts(
    destinations: Mapping[Destination, FrozenSet[str]],
) -> int:
    return max((len(account_ids) for account_ids in destinations.values()), default=0)


def score_group(evidence: GroupEvidence) -> Optional[int]:
    if evidence.request_count == 0 or not (
        evidence.request_destinations or evidence.completed_destinations
    ):
        return None

    max_requested = maximum_destination_accounts(evidence.request_destinations)
    max_completed = maximum_destination_accounts(evidence.completed_destinations)
    group_size = len(evidence.account_ids)

    if max_completed >= 3 and max_completed * 100 >= group_size * 40:
        return 4
    if max_completed >= 3 and max_completed * 100 >= group_size * 25:
        return 3
    if max_completed >= 2:
        return 2
    if max_requested >= 2:
        return 1
    return 0


def score_groups(
    referrers: list, groups: Mapping[str, GroupEvidence]
) -> Dict[str, Optional[int]]:
    return {
        referrer_id: score_group(groups[referrer_id])
        for referrer_id in referrers
    }


def attach_reporting_labels(
    scores: Mapping[str, Optional[int]],
    groups: Mapping[str, GroupEvidence],
    answer_key: Mapping[str, AnswerKeyRow],
) -> list:
    return [
        ScoredGroup(
            score=score,
            evidence=groups[referrer_id],
            scenario=answer_key[referrer_id].scenario,
        )
        for referrer_id, score in scores.items()
    ]


def print_split_check(holdout_count: int, development_count: int) -> bool:
    print(
        "Split check: "
        f"holdout {holdout_count}/{EXPECTED_HOLDOUT_GROUPS}; "
        f"development {development_count}/{EXPECTED_DEVELOPMENT_GROUPS}"
    )
    if (
        holdout_count != EXPECTED_HOLDOUT_GROUPS
        or development_count != EXPECTED_DEVELOPMENT_GROUPS
    ):
        print(
            "STOP: split counts do not match the expected 71 holdout / "
            "415 development scoreboard groups."
        )
        return False

    print("PASS: split counts match.")
    return True


def development_parity_failures(scored_groups: list) -> list:
    planted = [
        group for group in scored_groups if group.scenario == "planted_ring"
    ]
    non_ring = [
        group for group in scored_groups if group.scenario != "planted_ring"
    ]

    actual = {
        "planted_ring": (
            len(planted),
            sum(group.score in {3, 4} for group in planted),
            sum(group.score == 4 for group in planted),
        ),
        "non_ring": (
            len(non_ring),
            sum(group.score in {3, 4} for group in non_ring),
            sum(group.score == 4 for group in non_ring),
        ),
    }
    expected = {
        "planted_ring": (125, 49, 27),
        "non_ring": (290, 3, 0),
    }
    descriptions = ("groups", "score >= 3", "score = 4")
    failures = []

    print("Development calibration check:")
    for category in ("planted_ring", "non_ring"):
        print(
            f"  {category}: "
            f"{actual[category][0]} groups (expected {expected[category][0]}), "
            f"{actual[category][1]} at 3+ "
            f"(expected {expected[category][1]}), "
            f"{actual[category][2]} at 4 "
            f"(expected {expected[category][2]})"
        )
        for index, description in enumerate(descriptions):
            if actual[category][index] != expected[category][index]:
                failures.append(
                    f"{category} {description}: expected "
                    f"{expected[category][index]}, got {actual[category][index]}"
                )

    if failures:
        for failure in failures:
            print(f"STOP: calibration mismatch: {failure}")
    else:
        print("PASS: development calibration matches.")
    return failures


def count_share(count: int, denominator: int) -> str:
    if denominator == 0:
        return "0/0 (n/a)"
    return f"{count}/{denominator} ({count * 100 / denominator:.1f}%)"


def format_group_share(group: ScoredGroup) -> str:
    group_size = len(group.evidence.account_ids)
    completed_accounts = maximum_destination_accounts(
        group.evidence.completed_destinations
    )
    return (
        f"{completed_accounts}/{group_size} "
        f"({completed_accounts * 100 / group_size:.1f}%)"
    )


def print_holdout_report(scored_groups: list) -> None:
    categories = {
        scenario: [
            group for group in scored_groups if group.scenario == scenario
        ]
        for scenario in SCENARIO_ORDER
    }
    non_ring = [
        group for group in scored_groups if group.scenario != "planted_ring"
    ]
    categories["non_ring"] = non_ring

    tier_rows = (
        ("No payout evidence", None),
        ("0/4", 0),
        ("1/4", 1),
        ("2/4", 2),
        ("3/4", 3),
        ("4/4", 4),
    )
    category_columns = SCENARIO_ORDER + ("non_ring",)
    category_headers = [
        "Non-ring total" if category == "non_ring"
        else SCENARIO_LABELS[category]
        for category in category_columns
    ]

    print()
    print(f"Holdout report: {len(scored_groups)} scoreboard groups")
    print(
        "| Tier | "
        + " | ".join(category_headers)
        + " |"
    )
    print("| --- | " + " | ".join("---:" for _ in category_headers) + " |")
    for tier_label, tier_score in tier_rows:
        cells = []
        for category in category_columns:
            category_groups = categories[category]
            count = sum(group.score == tier_score for group in category_groups)
            cells.append(count_share(count, len(category_groups)))
        print(f"| {tier_label} | " + " | ".join(cells) + " |")

    planted = categories["planted_ring"]
    planted_at_3_or_more = sum(group.score in {3, 4} for group in planted)
    planted_at_4 = sum(group.score == 4 for group in planted)
    non_ring_at_3_or_more = sum(group.score in {3, 4} for group in non_ring)
    non_ring_at_4 = sum(group.score == 4 for group in non_ring)
    print()
    print(
        "Planted groups reaching 3/4 or higher: "
        f"{count_share(planted_at_3_or_more, len(planted))}"
    )
    print(f"Planted groups reaching 4/4: {count_share(planted_at_4, len(planted))}")
    print(
        "Non-ring groups entering the 3/4+ review queue: "
        f"{count_share(non_ring_at_3_or_more, len(non_ring))}"
    )
    print(f"Non-ring groups at 4/4: {count_share(non_ring_at_4, len(non_ring))}")

    missed = [
        group
        for group in planted
        if group.score is None or group.score < 3
    ]
    missed.sort(
        key=lambda group: (
            len(group.evidence.account_ids),
            maximum_destination_accounts(group.evidence.completed_destinations),
            format_group_share(group),
        )
    )
    print(
        f"\nMissed planted groups (below 3/4 or no payout evidence): "
        f"{len(missed)}/{len(planted)}"
    )
    if not missed:
        print("  None.")
    else:
        for index, group in enumerate(missed, start=1):
            completed_accounts = maximum_destination_accounts(
                group.evidence.completed_destinations
            )
            group_size = len(group.evidence.account_ids)
            print(
                f"  Miss {index}: group size {group_size}; "
                f"distinct completed accounts on one destination "
                f"{completed_accounts}; group share {format_group_share(group)}"
            )


def confirm_holdout() -> bool:
    print(
        "\nBoth guardrails passed. Holdout scores have not been calculated."
    )
    try:
        confirmation = input(
            f'Type "{APPROVAL_TEXT}" to score the holdout once: '
        )
    except EOFError:
        print("No confirmation received; holdout scores were not calculated.")
        return False

    if confirmation != APPROVAL_TEXT:
        print("Confirmation did not match; holdout scores were not calculated.")
        return False
    return True


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Check the frozen payout-scorecard split and development parity; "
            "score holdout groups only with --holdout and typed confirmation."
        )
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "data",
        help="folder containing accounts.csv, referrals.csv, and payouts.csv",
    )
    parser.add_argument(
        "--answer-key",
        type=Path,
        default=ROOT / "answer_key.csv",
        help="answer-key CSV used only for component splitting and reporting",
    )
    parser.add_argument(
        "--holdout",
        action="store_true",
        help="rerun guardrails and request confirmation before holdout scoring",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        groups, account_ids = load_group_evidence(args.data_dir)
        answer_key = load_answer_key(args.answer_key, account_ids)
        holdout_referrers, development_referrers = assign_split(
            account_ids, groups, answer_key
        )

        if not print_split_check(
            len(holdout_referrers), len(development_referrers)
        ):
            return 1

        development_scores = score_groups(development_referrers, groups)
        development_rows = attach_reporting_labels(
            development_scores, groups, answer_key
        )
        if development_parity_failures(development_rows):
            return 1

        if not args.holdout:
            print(
                "Guardrails passed. Default mode did not calculate holdout scores."
            )
            return 0

        if not confirm_holdout():
            return 0

        holdout_scores = score_groups(holdout_referrers, groups)
        holdout_rows = attach_reporting_labels(holdout_scores, groups, answer_key)
        print_holdout_report(holdout_rows)
        return 0
    except (OSError, csv.Error, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
