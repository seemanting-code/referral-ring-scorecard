from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

CUTOFF = datetime(2026, 11, 1, tzinfo=timezone.utc)
PRE_CUTOFF = datetime(2026, 10, 31, 23, 59, tzinfo=timezone.utc)
AT_CUTOFF = CUTOFF
DESTINATION_TYPE = "synthetic-bank"

Destination = tuple[str, str]


@dataclass(frozen=True)
class GroupEvidence:
    group_id: str
    referrer_id: str
    account_ids: frozenset[str]
    request_count: int
    request_destinations: Mapping[Destination, frozenset[str]]
    completed_destinations: Mapping[Destination, frozenset[str]]


@dataclass(frozen=True)
class Login:
    account_id: str
    login_at: datetime
    successful: bool
    device_id: str


def member_id(group_id: str, code: str) -> str:
    return f"{group_id}-{code}"


def make_evidence(
    group_id: str,
    invitee_count: int,
    request_count: int = 0,
    requested_codes: tuple[str, ...] = (),
    completed_codes: tuple[str, ...] = (),
) -> GroupEvidence:
    referrer_id = member_id(group_id, "R")
    invitee_ids = {
        member_id(group_id, f"I{index:02d}")
        for index in range(1, invitee_count + 1)
    }
    account_ids = frozenset(invitee_ids | {referrer_id})
    destination = (DESTINATION_TYPE, f"DEST-{group_id}")

    requested_ids = frozenset(member_id(group_id, code) for code in requested_codes)
    completed_ids = frozenset(member_id(group_id, code) for code in completed_codes)
    if not requested_ids <= account_ids or not completed_ids <= account_ids:
        raise ValueError(f"{group_id}: payout account is not a group member")

    return GroupEvidence(
        group_id=group_id,
        referrer_id=referrer_id,
        account_ids=account_ids,
        request_count=request_count,
        request_destinations=(
            {destination: requested_ids} if requested_ids else {}
        ),
        completed_destinations=(
            {destination: completed_ids} if completed_ids else {}
        ),
    )


def make_login(
    group_id: str,
    code: str,
    device_id: str,
    login_at: datetime = PRE_CUTOFF,
    successful: bool = True,
) -> Login:
    return Login(
        account_id=member_id(group_id, code),
        login_at=login_at,
        successful=successful,
        device_id=device_id,
    )


def maximum_destination_accounts(
    destinations: Mapping[Destination, frozenset[str]],
) -> int:
    return max((len(accounts) for accounts in destinations.values()), default=0)


def score_group(group: GroupEvidence) -> int | None:
    if group.request_count == 0 or not (
        group.request_destinations or group.completed_destinations
    ):
        return None

    max_requested = maximum_destination_accounts(group.request_destinations)
    max_completed = maximum_destination_accounts(group.completed_destinations)
    group_size = len(group.account_ids)

    if max_completed >= 3 and max_completed * 100 >= group_size * 40:
        return 4
    if max_completed >= 3 and max_completed * 100 >= group_size * 25:
        return 3
    if max_completed >= 2:
        return 2
    if max_requested >= 2:
        return 1
    return 0


def device_flags(
    group: GroupEvidence, logins: tuple[Login, ...]
) -> tuple[bool, bool]:
    accounts_by_device: dict[str, set[str]] = defaultdict(set)

    for login in logins:
        if login.account_id not in group.account_ids:
            raise ValueError(f"{group.group_id}: login account is not a group member")
        if not login.successful or login.login_at >= CUTOFF:
            continue

        device_id = login.device_id.strip()
        if device_id:
            accounts_by_device[device_id].add(login.account_id)

    invitee_ids = group.account_ids - {group.referrer_id}
    max_without_referrer = max(
        (
            len(account_ids & invitee_ids)
            for device_id, account_ids in accounts_by_device.items()
            if group.referrer_id not in account_ids
        ),
        default=0,
    )
    max_with_referrer = max(
        (
            len(account_ids & invitee_ids)
            for account_ids in accounts_by_device.values()
            if group.referrer_id in account_ids
        ),
        default=0,
    )

    invitee_count = len(invitee_ids)
    flag_a = (
        max_without_referrer >= 2
        and invitee_count > 0
        and max_without_referrer * 2 >= invitee_count
    )
    flag_b = (
        max_with_referrer >= 2
        and invitee_count > 0
        and max_with_referrer * 2 >= invitee_count
    )
    return flag_a, flag_b


def check_payout_boundaries() -> None:
    cases = (
        (
            "3/12 completed, exact 25%: tier 3",
            make_evidence("CHK-P-3OF12", 11, 3, ("R", "I01", "I02"),
                          ("R", "I01", "I02")),
            3,
        ),
        (
            "3/8 completed: tier 3",
            make_evidence("CHK-P-3OF8", 7, 3, ("R", "I01", "I02"),
                          ("R", "I01", "I02")),
            3,
        ),
        (
            "4/10 completed, exact 40%: tier 4",
            make_evidence("CHK-P-4OF10", 9, 4,
                          ("R", "I01", "I02", "I03"),
                          ("R", "I01", "I02", "I03")),
            4,
        ),
        (
            "2/4 completed: tier 2",
            make_evidence("CHK-P-2OF4", 3, 2, ("I01", "I02"),
                          ("I01", "I02")),
            2,
        ),
        (
            "3/13 completed, below 25%: tier 2",
            make_evidence("CHK-P-3OF13", 12, 3, ("R", "I01", "I02"),
                          ("R", "I01", "I02")),
            2,
        ),
        (
            "request-only sharing: tier 1",
            make_evidence("CHK-P-REQUEST", 11, 4, ("R", "I01", "I02")),
            1,
        ),
        (
            "no payout evidence: no score",
            make_evidence("CHK-P-NONE", 3),
            None,
        ),
    )

    for name, group, expected in cases:
        actual = score_group(group)
        if actual != expected:
            raise AssertionError(f"{name}: expected {expected}, got {actual}")
        print(f"PASS payout boundary: {name} -> {actual}")


def check_device_boundaries() -> None:
    cases = (
        (
            "exact half, A only",
            make_evidence("CHK-D-A-HALF", 4),
            (
                make_login("CHK-D-A-HALF", "I01", "tablet-a"),
                make_login("CHK-D-A-HALF", "I02", "tablet-a"),
            ),
            (True, False),
        ),
        (
            "exact half, B only",
            make_evidence("CHK-D-B-HALF", 4),
            (
                make_login("CHK-D-B-HALF", "R", "tablet-b"),
                make_login("CHK-D-B-HALF", "I01", "tablet-b"),
                make_login("CHK-D-B-HALF", "I02", "tablet-b"),
            ),
            (False, True),
        ),
        (
            "A and B on separate devices",
            make_evidence("CHK-D-BOTH", 4),
            (
                make_login("CHK-D-BOTH", "I01", "invitees-only"),
                make_login("CHK-D-BOTH", "I02", "invitees-only"),
                make_login("CHK-D-BOTH", "R", "referrer-and-invitees"),
                make_login("CHK-D-BOTH", "I03", "referrer-and-invitees"),
                make_login("CHK-D-BOTH", "I04", "referrer-and-invitees"),
            ),
            (True, True),
        ),
        (
            "odd group, 2/5 is below half",
            make_evidence("CHK-D-ODD", 5),
            (
                make_login("CHK-D-ODD", "I01", "tablet-odd"),
                make_login("CHK-D-ODD", "I02", "tablet-odd"),
            ),
            (False, False),
        ),
        (
            "two invitees split across devices",
            make_evidence("CHK-D-SPLIT", 4),
            (
                make_login("CHK-D-SPLIT", "I01", "device-one"),
                make_login("CHK-D-SPLIT", "I02", "device-two"),
            ),
            (False, False),
        ),
        (
            "repeated logins by one invitee count once",
            make_evidence("CHK-D-REPEAT", 4),
            (
                make_login("CHK-D-REPEAT", "I01", "one-account-device"),
                make_login("CHK-D-REPEAT", "I01", "one-account-device"),
            ),
            (False, False),
        ),
        (
            "successful logins with only missing device IDs",
            make_evidence("CHK-D-MISSING", 4),
            (
                make_login("CHK-D-MISSING", "I01", " "),
                make_login("CHK-D-MISSING", "I02", ""),
            ),
            (False, False),
        ),
        (
            "no successful login evidence",
            make_evidence("CHK-D-NO-LOGIN", 4),
            (),
            (False, False),
        ),
        (
            "partial missing evidence does not shrink 2/5 denominator",
            make_evidence("CHK-D-PARTIAL", 5),
            (
                make_login("CHK-D-PARTIAL", "I01", "partial-tablet"),
                make_login("CHK-D-PARTIAL", "I02", "partial-tablet"),
                make_login("CHK-D-PARTIAL", "I03", ""),
            ),
            (False, False),
        ),
        (
            "failed referrer login cannot turn A into B",
            make_evidence("CHK-D-FAILED-REF", 4),
            (
                make_login("CHK-D-FAILED-REF", "I01", "shared",),
                make_login("CHK-D-FAILED-REF", "I02", "shared"),
                make_login("CHK-D-FAILED-REF", "R", "shared", successful=False),
            ),
            (True, False),
        ),
        (
            "cutoff-time referrer login cannot turn A into B",
            make_evidence("CHK-D-CUTOFF-REF", 4),
            (
                make_login("CHK-D-CUTOFF-REF", "I01", "shared"),
                make_login("CHK-D-CUTOFF-REF", "I02", "shared"),
                make_login("CHK-D-CUTOFF-REF", "R", "shared",
                           login_at=AT_CUTOFF),
            ),
            (True, False),
        ),
    )

    for name, group, logins, expected in cases:
        actual = device_flags(group, logins)
        if actual != expected:
            raise AssertionError(f"{name}: expected A/B {expected}, got {actual}")
        print(f"PASS device boundary: {name} -> A={actual[0]}, B={actual[1]}")


def build_cohort() -> tuple[
    dict[str, GroupEvidence], dict[str, str], dict[str, tuple[Login, ...]]
]:
    specs = (
        ("SYN-P01", "planted_ring", 4, 3, ("R", "I01", "I02"),
         ("R", "I01", "I02"), ()),
        ("SYN-P02", "planted_ring", 7, 3, ("R", "I01", "I02"),
         ("R", "I01", "I02"),
         (("I01", "tablet-p02"), ("I02", "tablet-p02"),
          ("I03", "tablet-p02"), ("I04", "tablet-p02"))),
        ("SYN-P03", "planted_ring", 3, 2, ("I01", "I02"),
         ("I01", "I02"),
         (("I01", "tablet-p03"), ("I02", "tablet-p03"))),
        ("SYN-P04", "planted_ring", 4, 0, (), (), ()),
        ("SYN-H01", "benign_shared_device", 4, 0, (), (),
         (("I01", "household-h01"), ("I02", "household-h01"))),
        ("SYN-H02", "benign_shared_device", 4, 0, (), (),
         (("R", "household-h02"), ("I01", "household-h02"),
          ("I02", "household-h02"))),
        ("SYN-H03", "benign_shared_device", 7, 0, (), (),
         (("I01", "household-h03"), ("I02", "household-h03"))),
        ("SYN-H04", "benign_shared_device", 7, 3, ("R", "I01", "I02"),
         ("R", "I01", "I02"),
         (("I01", "household-h04"), ("I02", "household-h04"),
          ("I03", "household-h04"), ("I04", "household-h04"))),
        ("SYN-O01", "ordinary_benign", 7, 3, ("R", "I01", "I02"),
         ("R", "I01", "I02"), ()),
        ("SYN-O02", "ordinary_benign", 3, 2, ("I01", "I02"), (), ()),
        ("SYN-O03", "ordinary_benign", 3, 1, ("R",), (), ()),
        ("SYN-O04", "ordinary_benign", 4, 0, (), (), ()),
    )

    evidence: dict[str, GroupEvidence] = {}
    labels: dict[str, str] = {}
    logins_by_group: dict[str, tuple[Login, ...]] = {}

    for (
        group_id,
        scenario,
        invitee_count,
        request_count,
        requested_codes,
        completed_codes,
        login_specs,
    ) in specs:
        evidence[group_id] = make_evidence(
            group_id,
            invitee_count,
            request_count,
            requested_codes,
            completed_codes,
        )
        labels[group_id] = scenario
        logins_by_group[group_id] = tuple(
            make_login(group_id, code, device_id)
            for code, device_id in login_specs
        )

    return evidence, labels, logins_by_group


def count_share(count: int, denominator: int) -> str:
    if denominator == 0:
        return f"{count}/0 (n/a)"
    return f"{count}/{denominator} ({count * 100 / denominator:.1f}%)"


def report_queues(
    evidence: Mapping[str, GroupEvidence],
    labels: Mapping[str, str],
    payout_queue: set[str],
    device_queue: set[str],
) -> None:
    planted = {group_id for group_id, label in labels.items()
               if label == "planted_ring"}
    shared_benign = {
        group_id for group_id, label in labels.items()
        if label == "benign_shared_device"
    }
    ordinary_benign = {
        group_id for group_id, label in labels.items()
        if label == "ordinary_benign"
    }
    benign = shared_benign | ordinary_benign
    combined_queue = payout_queue | device_queue

    print("\nQueue comparison:")
    print(
        "| Queue | Planted rings | Benign groups | Shared-device benign | "
        "Ordinary benign | Total review volume |"
    )
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for name, queue in (
        ("P", payout_queue),
        ("P OR D", combined_queue),
    ):
        print(
            f"| {name} | "
            f"{count_share(len(queue & planted), len(planted))} | "
            f"{count_share(len(queue & benign), len(benign))} | "
            f"{count_share(len(queue & shared_benign), len(shared_benign))} | "
            f"{count_share(len(queue & ordinary_benign), len(ordinary_benign))} | "
            f"{count_share(len(queue), len(evidence))} |"
        )

    added = device_queue - payout_queue
    missed_planted = planted - payout_queue
    unqueued_benign = benign - payout_queue
    added_planted = added & planted
    added_shared = added & shared_benign
    added_ordinary = added & ordinary_benign
    added_benign = added_shared | added_ordinary

    print("\nD outside P (new reviews):")
    print("| Measure | Count / denominator |")
    print("| --- | ---: |")
    print(f"| Total added reviews | {count_share(len(added), len(evidence))} |")
    print(f"| Added planted rings | {count_share(len(added_planted), len(planted))} |")
    print(f"| Added benign groups | {count_share(len(added_benign), len(benign))} |")
    print(
        "| Previously missed planted rings recovered | "
        f"{count_share(len(added_planted), len(missed_planted))} |"
    )
    print(
        "| Previously unqueued benign groups added | "
        f"{count_share(len(added_benign), len(unqueued_benign))} |"
    )
    print(
        "| Previously unqueued shared-device benign added | "
        f"{count_share(len(added_shared), len(shared_benign - payout_queue))} |"
    )
    print(
        "| Previously unqueued ordinary benign added | "
        f"{count_share(len(added_ordinary), len(ordinary_benign - payout_queue))} |"
    )
    print(
        "| Planted rings / all added reviews | "
        f"{count_share(len(added_planted), len(added))} |"
    )


def main() -> None:
    check_payout_boundaries()
    check_device_boundaries()

    evidence, labels, logins_by_group = build_cohort()

    scores = {
        group_id: score_group(group)
        for group_id, group in evidence.items()
    }
    payout_queue = {
        group_id
        for group_id, score in scores.items()
        if score is not None and score >= 3
    }

    flags = {
        group_id: device_flags(evidence[group_id], logins_by_group[group_id])
        for group_id in evidence
    }
    device_queue = {
        group_id
        for group_id, (flag_a, flag_b) in flags.items()
        if flag_a or flag_b
    }

    report_queues(evidence, labels, payout_queue, device_queue)


if __name__ == "__main__":
    main()
