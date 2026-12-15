import argparse
import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, Mapping, Set, Tuple

import build_scorecard
import evaluate_holdout


ROOT = Path(__file__).resolve().parent
SMALL_DENOMINATOR = 10

SETTING_LABELS = {
    "minimums": "Minimums only",
    "half": "Minimums plus at least half of invitees",
}
CANDIDATE_LABELS = ("A", "B", "A OR B")


@dataclass(frozen=True)
class DeviceEvidence:
    invitee_ids: FrozenSet[str]
    successful_logins: int
    missing_device_id_logins: int
    known_device_logins: int
    accounts_by_device: Mapping[str, FrozenSet[str]]
    max_with_referrer: int
    max_without_referrer: int
    has_shared_device: bool
    flag_a: bool
    flag_b: bool
    flag_a_half: bool
    flag_b_half: bool


def load_development_device_evidence(
    data_dir: Path,
    account_ids: Set[str],
    groups: Mapping[str, evaluate_holdout.GroupEvidence],
    development_referrers: list,
) -> Dict[str, DeviceEvidence]:
    login_path = data_dir / "logins.csv"
    if not login_path.is_file():
        raise FileNotFoundError(f"required CSV not found: {login_path}")

    referrers_by_account = defaultdict(set)
    for referrer_id in development_referrers:
        for account_id in groups[referrer_id].account_ids:
            referrers_by_account[account_id].add(referrer_id)

    successful_logins = Counter()
    missing_device_id_logins = Counter()
    known_device_logins = Counter()
    accounts_by_device = defaultdict(lambda: defaultdict(set))

    with build_scorecard.csv_rows(
        login_path, build_scorecard.REQUIRED_HEADERS["logins.csv"]
    ) as rows:
        for line_number, row in rows:
            account_id = build_scorecard.required_text(
                row, "account_id", "logins.csv", line_number
            )
            if account_id not in account_ids:
                raise ValueError(
                    f"logins.csv, line {line_number}: account reference not found"
                )

            login_at = build_scorecard.parse_utc(
                row["login_at_utc"],
                "logins.csv",
                line_number,
                "login_at_utc",
            )
            if login_at >= build_scorecard.CUTOFF:
                continue

            login_success = build_scorecard.required_text(
                row, "login_success", "logins.csv", line_number
            )
            if login_success not in {"0", "1"}:
                raise ValueError(
                    f"logins.csv, line {line_number}: "
                    "login_success must be 0 or 1"
                )
            if login_success != "1":
                continue

            device_id = row["device_id"].strip()
            for referrer_id in referrers_by_account.get(account_id, ()):
                successful_logins[referrer_id] += 1
                if not device_id:
                    missing_device_id_logins[referrer_id] += 1
                    continue

                known_device_logins[referrer_id] += 1
                accounts_by_device[referrer_id][device_id].add(account_id)

    evidence_by_referrer = {}
    for referrer_id in development_referrers:
        group = groups[referrer_id]
        invitee_ids = frozenset(group.account_ids - {referrer_id})
        device_accounts = {
            device_id: frozenset(device_account_ids)
            for device_id, device_account_ids in accounts_by_device.get(
                referrer_id, {}
            ).items()
        }

        max_with_referrer = 0
        max_without_referrer = 0
        for device_account_ids in device_accounts.values():
            invitees_on_device = len(device_account_ids & invitee_ids)
            if referrer_id in device_account_ids:
                max_with_referrer = max(
                    max_with_referrer, invitees_on_device
                )
            else:
                max_without_referrer = max(
                    max_without_referrer, invitees_on_device
                )

        invitee_count = len(invitee_ids)
        flag_a = max_without_referrer >= 2
        flag_b = max_with_referrer >= 2
        has_shared_device = any(
            len(device_account_ids) >= 2
            for device_account_ids in device_accounts.values()
        )

        evidence_by_referrer[referrer_id] = DeviceEvidence(
            invitee_ids=invitee_ids,
            successful_logins=successful_logins[referrer_id],
            missing_device_id_logins=missing_device_id_logins[referrer_id],
            known_device_logins=known_device_logins[referrer_id],
            accounts_by_device=device_accounts,
            max_with_referrer=max_with_referrer,
            max_without_referrer=max_without_referrer,
            has_shared_device=has_shared_device,
            flag_a=flag_a,
            flag_b=flag_b,
            flag_a_half=(
                flag_a
                and invitee_count > 0
                and max_without_referrer * 2 >= invitee_count
            ),
            flag_b_half=(
                flag_b
                and invitee_count > 0
                and max_with_referrer * 2 >= invitee_count
            ),
        )

    return evidence_by_referrer


def format_count_share(count: int, denominator: int) -> str:
    if denominator == 0:
        return "0/0 (n/a; zero denominator)"

    small_note = (
        "; small denominator"
        if denominator < SMALL_DENOMINATOR
        else ""
    )
    return (
        f"{count}/{denominator} "
        f"({count * 100 / denominator:.1f}%{small_note})"
    )


def development_categories(scored_groups: list) -> Dict[str, Set[str]]:
    categories = {
        scenario: set()
        for scenario in evaluate_holdout.SCENARIO_ORDER
    }
    for group in scored_groups:
        categories[group.scenario].add(group.evidence.referrer_id)

    categories["non_ring"] = set().union(
        *(
            categories[scenario]
            for scenario in evaluate_holdout.SCENARIO_ORDER
            if scenario != "planted_ring"
        )
    )
    return categories


def print_data_gaps(
    categories: Mapping[str, Set[str]],
    evidence_by_referrer: Mapping[str, DeviceEvidence],
) -> None:
    category_order = evaluate_holdout.SCENARIO_ORDER + ("non_ring",)
    category_labels = {
        **evaluate_holdout.SCENARIO_LABELS,
        "non_ring": "All non-ring",
    }

    print("\nDevelopment device-data coverage (group counts/shares):")
    print(
        "| Category | Groups | No successful logins | "
        "Only missing device IDs | Observed, no qualifying device | "
        "Observed shared device | Partial missing IDs |"
    )
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")

    for category in category_order:
        referrers = categories[category]
        total = len(referrers)
        observations = [
            evidence_by_referrer[referrer_id]
            for referrer_id in referrers
        ]

        no_success = sum(
            observation.successful_logins == 0
            for observation in observations
        )
        only_missing = sum(
            observation.successful_logins > 0
            and observation.known_device_logins == 0
            for observation in observations
        )
        observed_no_shared = sum(
            observation.known_device_logins > 0
            and not observation.has_shared_device
            for observation in observations
        )
        observed_shared = sum(
            observation.known_device_logins > 0
            and observation.has_shared_device
            for observation in observations
        )
        partial_missing = sum(
            observation.missing_device_id_logins > 0
            and observation.known_device_logins > 0
            for observation in observations
        )

        values = (
            format_count_share(no_success, total),
            format_count_share(only_missing, total),
            format_count_share(observed_no_shared, total),
            format_count_share(observed_shared, total),
            format_count_share(partial_missing, total),
        )
        print(
            f"| {category_labels[category]} | {total} | "
            + " | ".join(values)
            + " |"
        )

    print(
        "Partial-missing counts can overlap the observed-device columns. "
        "Missing evidence does not set a device flag."
    )


def candidate_sets(
    referrers: Set[str],
    evidence_by_referrer: Mapping[str, DeviceEvidence],
    setting: str,
) -> Tuple[Dict[str, Set[str]], Set[str]]:
    if setting == "minimums":
        flag_a = {
            referrer_id
            for referrer_id in referrers
            if evidence_by_referrer[referrer_id].flag_a
        }
        flag_b = {
            referrer_id
            for referrer_id in referrers
            if evidence_by_referrer[referrer_id].flag_b
        }
    else:
        flag_a = {
            referrer_id
            for referrer_id in referrers
            if evidence_by_referrer[referrer_id].flag_a_half
        }
        flag_b = {
            referrer_id
            for referrer_id in referrers
            if evidence_by_referrer[referrer_id].flag_b_half
        }

    candidates = {
        "A": flag_a,
        "B": flag_b,
        "A OR B": flag_a | flag_b,
    }
    return candidates, flag_a & flag_b


def print_candidate_comparison(
    scored_groups: list,
    categories: Mapping[str, Set[str]],
    evidence_by_referrer: Mapping[str, DeviceEvidence],
) -> None:
    referrers = {
        group.evidence.referrer_id
        for group in scored_groups
    }
    payout_queue = {
        group.evidence.referrer_id
        for group in scored_groups
        if group.score is not None and group.score >= 3
    }
    category_order = evaluate_holdout.SCENARIO_ORDER + ("non_ring",)
    category_labels = {
        **evaluate_holdout.SCENARIO_LABELS,
        "non_ring": "All non-ring",
    }

    print("\nPayout queue vs. device-review candidates:")
    print(
        "| Setting | Candidate | Category | Groups | P | D | "
        "P intersect D | D outside P (of groups outside P) | P or D |"
    )
    print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")

    for setting in ("minimums", "half"):
        candidates, overlap = candidate_sets(
            referrers, evidence_by_referrer, setting
        )
        setting_label = SETTING_LABELS[setting]

        for candidate in CANDIDATE_LABELS:
            device_queue = candidates[candidate]
            for category in category_order:
                category_groups = categories[category]
                payout_groups = category_groups & payout_queue
                device_groups = category_groups & device_queue
                added_groups = device_groups - payout_groups
                combined_queue = payout_groups | device_groups

                print(
                    f"| {setting_label} | {candidate} | "
                    f"{category_labels[category]} | {len(category_groups)} | "
                    f"{format_count_share(len(payout_groups), len(category_groups))} | "
                    f"{format_count_share(len(device_groups), len(category_groups))} | "
                    f"{format_count_share(len(payout_groups & device_groups), len(category_groups))} | "
                    f"{format_count_share(len(added_groups), len(category_groups - payout_groups))} | "
                    f"{format_count_share(len(combined_queue), len(category_groups))} |"
                )

        print(f"\n{setting_label}: A AND B overlap (reported once):")
        print("| Category | Overlap groups |")
        print("| --- | ---: |")
        for category in category_order:
            category_overlap = categories[category] & overlap
            print(
                f"| {category_labels[category]} | "
                f"{format_count_share(len(category_overlap), len(categories[category]))} |"
            )

    print(
        "\nAdded coverage is planted-ring D outside P; additional benign review "
        "work is D outside P among benign event, benign shared-device, and "
        "background groups. These are development-only group comparisons, "
        "not device points or real-world performance claims."
    )


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Compare development-only Account links review flags with the "
            "frozen payout 3/4+ queue."
        )
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "data",
        help="folder containing accounts.csv, referrals.csv, logins.csv, and payouts.csv",
    )
    parser.add_argument(
        "--answer-key",
        type=Path,
        default=ROOT / "answer_key.csv",
        help="answer-key CSV used by the existing split and reporting helpers",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        groups, account_ids = evaluate_holdout.load_group_evidence(args.data_dir)
        answer_key = evaluate_holdout.load_answer_key(
            args.answer_key, account_ids
        )
        holdout_referrers, development_referrers = (
            evaluate_holdout.assign_split(
                account_ids, groups, answer_key
            )
        )

        if not evaluate_holdout.print_split_check(
            len(holdout_referrers), len(development_referrers)
        ):
            return 1

        development_scores = evaluate_holdout.score_groups(
            development_referrers, groups
        )
        development_rows = evaluate_holdout.attach_reporting_labels(
            development_scores, groups, answer_key
        )
        if evaluate_holdout.development_parity_failures(development_rows):
            return 1

        device_evidence = load_development_device_evidence(
            args.data_dir,
            account_ids,
            groups,
            development_referrers,
        )
        categories = development_categories(development_rows)

        print_data_gaps(categories, device_evidence)
        print_candidate_comparison(
            development_rows, categories, device_evidence
        )
        return 0
    except (OSError, csv.Error, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
