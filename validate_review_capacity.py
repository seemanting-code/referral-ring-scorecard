from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from random import Random
from typing import Mapping, Sequence

CUTOFF = datetime(2026, 11, 1, tzinfo=timezone.utc)
PRE_CUTOFF = datetime(2026, 10, 31, 23, 59, tzinfo=timezone.utc)
SLOTS = 4
SHUFFLE_SEED = 20261215
DESTINATION_TYPE = "synthetic-bank"

Destination = tuple[str, str]

GROUND_TRUTH = {
    "SYN-072": "planted_ring",
    "SYN-021": "benign_shared_device",
    "SYN-008": "ordinary_benign",
    "SYN-043": "benign_shared_device",
    "SYN-096": "planted_ring",
    "SYN-114": "benign_shared_device",
    "SYN-059": "planted_ring",
    "SYN-128": "planted_ring",
    "SYN-031": "benign_shared_device",
    "SYN-087": "ordinary_benign",
    "SYN-037": "ordinary_benign",
    "SYN-102": "ordinary_benign",
}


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


def make_group(
    group_id: str,
    invitee_count: int,
    request_count: int,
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


def make_login(group_id: str, code: str, device_id: str) -> Login:
    return Login(
        account_id=member_id(group_id, code),
        login_at=PRE_CUTOFF,
        successful=True,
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
            for account_ids in accounts_by_device.values()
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


def build_cohort() -> tuple[
    dict[str, GroupEvidence], dict[str, tuple[Login, ...]]
]:
    specs = (
        # group ID, invitees, requests, requested members, completed members, logins
        ("SYN-072", 4, 3, ("R", "I01", "I02"), ("R", "I01", "I02"), ()),
        (
            "SYN-021", 7, 4,
            ("R", "I01", "I02", "I03"),
            ("R", "I01", "I02", "I03"),
            tuple((f"I{i:02d}", "household-021") for i in range(1, 5)),
        ),
        ("SYN-008", 7, 3, ("R", "I01", "I02"), ("R", "I01", "I02"), ()),
        (
            "SYN-043", 7, 3, ("R", "I01", "I02"), ("R", "I01", "I02"),
            (("I01", "household-043"), ("I02", "household-043")),
        ),
        (
            "SYN-096", 7, 3, ("R", "I01", "I02"), ("R", "I01", "I02"),
            tuple((f"I{i:02d}", "tablet-096") for i in range(1, 5)),
        ),
        (
            "SYN-114", 7, 3, ("R", "I01", "I02"), ("R", "I01", "I02"),
            (("R", "household-114"),)
            + tuple((f"I{i:02d}", "household-114") for i in range(1, 5)),
        ),
        (
            "SYN-059", 3, 2, ("I01", "I02"), ("I01", "I02"),
            (("I01", "tablet-059"), ("I02", "tablet-059")),
        ),
        ("SYN-128", 3, 2, ("I01", "I02"), ("I01", "I02"), ()),
        (
            "SYN-031", 4, 0, (), (),
            (("R", "household-031"),
             ("I01", "household-031"), ("I02", "household-031")),
        ),
        ("SYN-087", 3, 2, ("I01", "I02"), ("I01", "I02"), ()),
        ("SYN-037", 3, 2, ("I01", "I02"), (), ()),
        ("SYN-102", 4, 0, (), (), ()),
    )

    evidence: dict[str, GroupEvidence] = {}
    logins_by_group: dict[str, tuple[Login, ...]] = {}

    for (
        group_id,
        invitee_count,
        request_count,
        requested_codes,
        completed_codes,
        login_specs,
    ) in specs:
        evidence[group_id] = make_group(
            group_id,
            invitee_count,
            request_count,
            requested_codes,
            completed_codes,
        )
        logins_by_group[group_id] = tuple(
            make_login(group_id, code, device_id)
            for code, device_id in login_specs
        )

    return evidence, logins_by_group


def eligible_groups(scores: Mapping[str, int | None]) -> set[str]:
    return {
        group_id
        for group_id, score in scores.items()
        if score is not None and score >= 3
    }


def rank_queue(
    group_ids: Sequence[str],
    scores: Mapping[str, int | None],
    flags: Mapping[str, tuple[bool, bool]],
    device_first_within_ties: bool,
) -> tuple[str, ...]:
    eligible = [
        group_id
        for group_id in group_ids
        if scores[group_id] is not None and scores[group_id] >= 3
    ]
    if len(eligible) < SLOTS:
        raise ValueError(f"need at least {SLOTS} payout-eligible groups")

    def rank_key(group_id: str) -> tuple[int, int, str]:
        score = scores[group_id]
        if score is None:
            raise ValueError(f"{group_id}: missing payout score in eligible set")
        device_priority = (
            int(any(flags[group_id])) if device_first_within_ties else 0
        )
        return -score, -device_priority, group_id

    return tuple(sorted(eligible, key=rank_key)[:SLOTS])


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def count_share(count: int, denominator: int) -> str:
    if denominator == 0:
        return f"{count}/0 (n/a)"
    return f"{count}/{denominator}"


def main() -> None:
    evidence, logins_by_group = build_cohort()
    scores = {
        group_id: score_group(group)
        for group_id, group in evidence.items()
    }
    flags = {
        group_id: device_flags(evidence[group_id], logins_by_group[group_id])
        for group_id in evidence
    }

    group_order = tuple(evidence)
    eligible = eligible_groups(scores)
    require(len(eligible) > SLOTS, "four slots must constrain the eligible cohort")

    queue_a = rank_queue(
        group_order, scores, flags, device_first_within_ties=False
    )
    queue_b = rank_queue(
        group_order, scores, flags, device_first_within_ties=True
    )

    for name, queue in (("A", queue_a), ("B", queue_b)):
        require(len(queue) == SLOTS, f"Queue {name} must contain exactly four groups")
        require(len(set(queue)) == SLOTS, f"Queue {name} contains duplicate groups")
        require(set(queue) <= eligible, f"Queue {name} contains an ineligible group")
        boundary_score = scores[queue[SLOTS - 1]]
        selected_at_boundary = sum(scores[group_id] == boundary_score for group_id in queue)
        unselected_at_boundary = sum(
            scores[group_id] == boundary_score and group_id not in queue
            for group_id in eligible
        )
        require(
            selected_at_boundary > 0 and unselected_at_boundary > 0,
            f"Queue {name} does not split a payout-score tie at slot {SLOTS}",
        )

    require(
        Counter(scores[group_id] for group_id in queue_a)
        == Counter(scores[group_id] for group_id in queue_b),
        "queues must select the same mix of payout scores",
    )

    out_a = set(queue_a) - set(queue_b)
    in_b = set(queue_b) - set(queue_a)
    require(
        Counter(scores[group_id] for group_id in out_a)
        == Counter(scores[group_id] for group_id in in_b),
        "groups may trade places only within payout-score ties",
    )

    reverse_order = tuple(reversed(group_order))
    shuffled_order = list(group_order)
    Random(SHUFFLE_SEED).shuffle(shuffled_order)
    for order_name, order in (
        ("reversed", reverse_order),
        ("fixed-seed shuffled", tuple(shuffled_order)),
    ):
        require(
            rank_queue(order, scores, flags, False) == queue_a,
            f"Queue A changed with {order_name} input order",
        )
        require(
            rank_queue(order, scores, flags, True) == queue_b,
            f"Queue B changed with {order_name} input order",
        )
    require(
        rank_queue(group_order, scores, flags, False) == queue_a
        and rank_queue(group_order, scores, flags, True) == queue_b,
        "group-ID fallback must be deterministic",
    )

    print("PASS: both queues contain exactly four unique payout-eligible groups")
    print("PASS: a payout-score tie crosses the fourth slot in both queues")
    print("PASS: both queues select the same mix of payout scores")
    print("PASS: swapped groups have matching payout scores")
    print("PASS: reversed and fixed-seed shuffled inputs preserve both ordered queues")
    print("PASS: group-ID fallback is deterministic")

    for name, queue in (
        ("A - payout score, then group ID", queue_a),
        ("B - payout score, device evidence within ties, then group ID", queue_b),
    ):
        print(f"\n{name}:")
        for group_id in queue:
            score = scores[group_id]
            has_device_evidence = any(flags[group_id])
            print(
                f"  {group_id}: payout {score}/4, "
                f"D={'yes' if has_device_evidence else 'no'}"
            )

    require(set(evidence) == set(GROUND_TRUTH), "fixture labels and IDs do not match")
    planted = {
        group_id for group_id, label in GROUND_TRUTH.items()
        if label == "planted_ring"
    }
    shared_benign = {
        group_id for group_id, label in GROUND_TRUTH.items()
        if label == "benign_shared_device"
    }
    ordinary_benign = {
        group_id for group_id, label in GROUND_TRUTH.items()
        if label == "ordinary_benign"
    }
    benign = shared_benign | ordinary_benign

    print("\nSelected group counts:")
    print(
        "| Queue | Planted rings | Benign shared-device | "
        "Benign ordinary | All benign | Total selected |"
    )
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for name, queue in (("A", set(queue_a)), ("B", set(queue_b))):
        print(
            f"| {name} | "
            f"{count_share(len(queue & planted), len(planted))} | "
            f"{count_share(len(queue & shared_benign), len(shared_benign))} | "
            f"{count_share(len(queue & ordinary_benign), len(ordinary_benign))} | "
            f"{count_share(len(queue & benign), len(benign))} | "
            f"{count_share(len(queue), SLOTS)} |"
        )

    print("\nSwapped at equal payout score:")
    print(f"  Out of A: {', '.join(sorted(out_a)) or 'none'}")
    print(f"  Into B:   {', '.join(sorted(in_b)) or 'none'}")


if __name__ == "__main__":
    main()
