from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


CUTOFF = datetime(2026, 3, 2, 0, 0, tzinfo=timezone.utc)
BEFORE_CUTOFF = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
AT_CUTOFF = CUTOFF


@dataclass(frozen=True)
class Login:
    account_id: str
    device_id: str | None
    timestamp: datetime
    successful: bool


@dataclass(frozen=True)
class Fixture:
    key: str
    reason: str
    referrer_id: str
    invitee_ids: tuple[str, ...]
    logins: tuple[Login, ...]
    expected_a: bool
    expected_b: bool
    in_payout_queue: bool


def account_id(key: str, member: str) -> str:
    return f"{key}:{member}"


def login(
    key: str,
    member: str,
    device_id: str | None,
    timestamp: datetime = BEFORE_CUTOFF,
    successful: bool = True,
) -> Login:
    return Login(
        account_id=account_id(key, member),
        device_id=device_id,
        timestamp=timestamp,
        successful=successful,
    )


def fixture(
    key: str,
    invitee_count: int,
    reason: str,
    logins: tuple[Login, ...],
    expected_a: bool,
    expected_b: bool,
    in_payout_queue: bool,
) -> Fixture:
    return Fixture(
        key=key,
        reason=reason,
        referrer_id=account_id(key, "R"),
        invitee_ids=tuple(
            account_id(key, f"I{number}")
            for number in range(1, invitee_count + 1)
        ),
        logins=logins,
        expected_a=expected_a,
        expected_b=expected_b,
        in_payout_queue=in_payout_queue,
    )


BALANCED_FIXTURES = (
    fixture(
        "A1", 4, "Family tablet: two invitees, exactly half; no referrer login.",
        (login("A1", "I1", "family-tablet"), login("A1", "I2", "family-tablet")),
        True, False, True,
    ),
    fixture(
        "A2", 4, "Event tablet: three invitees; no referrer login.",
        (
            login("A2", "I1", "event-tablet"),
            login("A2", "I2", "event-tablet"),
            login("A2", "I3", "event-tablet"),
        ),
        True, False, False,
    ),
    fixture(
        "A3", 4, "Family tablet: failed referrer login cannot make B true.",
        (
            login("A3", "I1", "family-tablet"),
            login("A3", "I2", "family-tablet"),
            login("A3", "R", "family-tablet", successful=False),
        ),
        True, False, False,
    ),
    fixture(
        "A4", 4, "Library tablet: referrer login exactly at cutoff is excluded.",
        (
            login("A4", "I1", "library-tablet"),
            login("A4", "I2", "library-tablet"),
            login("A4", "R", "library-tablet", timestamp=AT_CUTOFF),
        ),
        True, False, True,
    ),
    fixture(
        "A5", 4, "Household tablet: three invitees; no referrer login.",
        (
            login("A5", "I1", "household-tablet"),
            login("A5", "I2", "household-tablet"),
            login("A5", "I3", "household-tablet"),
        ),
        True, False, False,
    ),
    fixture(
        "A6", 4, "Neighbors share a borrowed tablet; no referrer login.",
        (login("A6", "I1", "borrowed-tablet"), login("A6", "I2", "borrowed-tablet")),
        True, False, True,
    ),
    fixture(
        "B1", 4, "Family tablet: referrer and two invitees, exactly half.",
        (
            login("B1", "R", "family-tablet"),
            login("B1", "I1", "family-tablet"),
            login("B1", "I2", "family-tablet"),
        ),
        False, True, False,
    ),
    fixture(
        "B2", 4, "Club tablet: referrer and three invitees.",
        (
            login("B2", "R", "club-tablet"),
            login("B2", "I1", "club-tablet"),
            login("B2", "I2", "club-tablet"),
            login("B2", "I3", "club-tablet"),
        ),
        False, True, True,
    ),
    fixture(
        "B3", 4, "Home tablet: referrer and two invitees, exactly half.",
        (
            login("B3", "R", "home-tablet"),
            login("B3", "I1", "home-tablet"),
            login("B3", "I2", "home-tablet"),
        ),
        False, True, False,
    ),
    fixture(
        "B4", 5, "Family tablet: referrer and three of five invitees.",
        (
            login("B4", "R", "family-tablet"),
            login("B4", "I1", "family-tablet"),
            login("B4", "I2", "family-tablet"),
            login("B4", "I3", "family-tablet"),
        ),
        False, True, True,
    ),
    fixture(
        "B5", 4, "Shared household device: referrer and two invitees.",
        (
            login("B5", "R", "shared-device"),
            login("B5", "I1", "shared-device"),
            login("B5", "I2", "shared-device"),
        ),
        False, True, False,
    ),
    fixture(
        "B6", 4, "Borrowed tablet: referrer and two neighbors.",
        (
            login("B6", "R", "borrowed-tablet"),
            login("B6", "I1", "borrowed-tablet"),
            login("B6", "I2", "borrowed-tablet"),
        ),
        False, True, False,
    ),
    fixture(
        "C1", 4, "Two invitees use one device; referrer and two others use another.",
        (
            login("C1", "I1", "device-a"),
            login("C1", "I2", "device-a"),
            login("C1", "R", "device-b"),
            login("C1", "I3", "device-b"),
            login("C1", "I4", "device-b"),
        ),
        True, True, True,
    ),
    fixture(
        "C2", 4, "Separate devices qualify for A and B; a repeat login is deduplicated.",
        (
            login("C2", "I1", "device-a"),
            login("C2", "I1", "device-a"),
            login("C2", "I2", "device-a"),
            login("C2", "R", "device-b"),
            login("C2", "I3", "device-b"),
            login("C2", "I4", "device-b"),
        ),
        True, True, False,
    ),
    fixture(
        "C3", 6, "Six invitees split 3/3; referrer uses the second device.",
        (
            login("C3", "I1", "device-a"),
            login("C3", "I2", "device-a"),
            login("C3", "I3", "device-a"),
            login("C3", "R", "device-b"),
            login("C3", "I4", "device-b"),
            login("C3", "I5", "device-b"),
            login("C3", "I6", "device-b"),
        ),
        True, True, True,
    ),
    fixture(
        "C4", 6, "Separate 3/3 devices qualify for A and B at exactly half.",
        (
            login("C4", "I1", "device-a"),
            login("C4", "I2", "device-a"),
            login("C4", "I3", "device-a"),
            login("C4", "R", "device-b"),
            login("C4", "I4", "device-b"),
            login("C4", "I5", "device-b"),
            login("C4", "I6", "device-b"),
        ),
        True, True, False,
    ),
    fixture(
        "C5", 4, "Four invitees split 2/2; referrer uses the second device.",
        (
            login("C5", "I1", "device-a"),
            login("C5", "I2", "device-a"),
            login("C5", "R", "device-b"),
            login("C5", "I3", "device-b"),
            login("C5", "I4", "device-b"),
        ),
        True, True, True,
    ),
    fixture(
        "C6", 4, "Family tablet and second household device qualify separately.",
        (
            login("C6", "I1", "family-tablet"),
            login("C6", "I2", "family-tablet"),
            login("C6", "R", "second-device"),
            login("C6", "I3", "second-device"),
            login("C6", "I4", "second-device"),
        ),
        True, True, True,
    ),
    fixture(
        "N1", 5, "Two of five invitees share; 2*2 < 5, just below half.",
        (
            login("N1", "I1", "shared-tablet"),
            login("N1", "I2", "shared-tablet"),
        ),
        False, False, False,
    ),
    fixture(
        "N2", 6, "Two devices have two invitees each; pooling would be required.",
        (
            login("N2", "I1", "device-a"),
            login("N2", "I2", "device-a"),
            login("N2", "I3", "device-b"),
            login("N2", "I4", "device-b"),
        ),
        False, False, True,
    ),
    fixture(
        "N3", 2, "One invitee repeats logins; only one distinct invitee qualifies.",
        (
            login("N3", "I1", "single-user-device"),
            login("N3", "I1", "single-user-device"),
            login("N3", "I1", "single-user-device"),
        ),
        False, False, False,
    ),
    fixture(
        "N4", 4, "Successful logins have only missing device IDs.",
        (
            login("N4", "I1", None),
            login("N4", "I2", ""),
        ),
        False, False, False,
    ),
    fixture(
        "N5", 4, "No successful logins; failed attempts provide no usable evidence.",
        (
            login("N5", "I1", "failed-device", successful=False),
            login("N5", "I2", "failed-device", successful=False),
        ),
        False, False, True,
    ),
    fixture(
        "N6", 5, "Partial missing evidence does not shrink the five-invitee denominator.",
        (
            login("N6", "I1", "known-device"),
            login("N6", "I2", "known-device"),
            login("N6", "I3", None),
            login("N6", "I4", "failed-device", successful=False),
        ),
        False, False, True,
    ),
)


def device_flags(case: Fixture) -> tuple[bool, bool]:
    group_accounts = {case.referrer_id, *case.invitee_ids}
    accounts_by_device: dict[str, set[str]] = {}

    for event in case.logins:
        if not event.successful or event.timestamp >= CUTOFF:
            continue
        if event.account_id not in group_accounts:
            continue
        if event.device_id is None:
            continue

        device_id = event.device_id.strip()
        if not device_id:
            continue

        accounts_by_device.setdefault(device_id, set()).add(event.account_id)

    flag_a = False
    flag_b = False
    total_invitees = len(case.invitee_ids)

    for accounts in accounts_by_device.values():
        invitees_on_device = len(accounts.intersection(case.invitee_ids))
        if invitees_on_device < 2:
            continue
        if 2 * invitees_on_device < total_invitees:
            continue

        if case.referrer_id in accounts:
            flag_b = True
        else:
            flag_a = True

    return flag_a, flag_b


def count_share(count: int, denominator: int) -> str:
    if denominator == 0:
        return f"{count}/{denominator} (n/a)"
    return f"{count}/{denominator} ({100 * count / denominator:.1f}%)"


def validate_fixtures() -> dict[str, tuple[bool, bool]]:
    keys = [case.key for case in BALANCED_FIXTURES]
    assert len(keys) == len(set(keys)), "fixture keys must be unique"

    all_accounts = [
        account
        for case in BALANCED_FIXTURES
        for account in (case.referrer_id, *case.invitee_ids)
    ]
    assert len(all_accounts) == len(set(all_accounts)), (
        "account IDs must be unique across groups"
    )

    actual_by_key = {}
    for case in BALANCED_FIXTURES:
        actual = device_flags(case)
        expected = (case.expected_a, case.expected_b)
        assert actual == expected, (
            f"{case.key}: expected A/B={expected}, got {actual}"
        )
        actual_by_key[case.key] = actual
        print(
            f"{case.key}: expected and actual A/B="
            f"{int(actual[0])}/{int(actual[1])}; "
            f"P={int(case.in_payout_queue)}; {case.reason}"
        )

    assert len(BALANCED_FIXTURES) == 24
    assert sum(case.expected_a and not case.expected_b for case in BALANCED_FIXTURES) == 6
    assert sum(case.expected_b and not case.expected_a for case in BALANCED_FIXTURES) == 6
    assert sum(case.expected_a and case.expected_b for case in BALANCED_FIXTURES) == 6
    assert sum(not case.expected_a and not case.expected_b for case in BALANCED_FIXTURES) == 6

    return actual_by_key


def report_balanced_results(
    actual_by_key: dict[str, tuple[bool, bool]],
) -> None:
    total = len(BALANCED_FIXTURES)
    result_by_key = {case.key: case for case in BALANCED_FIXTURES}

    categories = {
        "A only": {
            key for key, (flag_a, flag_b) in actual_by_key.items()
            if flag_a and not flag_b
        },
        "B only": {
            key for key, (flag_a, flag_b) in actual_by_key.items()
            if flag_b and not flag_a
        },
        "Both": {
            key for key, (flag_a, flag_b) in actual_by_key.items()
            if flag_a and flag_b
        },
        "Neither": {
            key for key, (flag_a, flag_b) in actual_by_key.items()
            if not flag_a and not flag_b
        },
        "A OR B (D)": {
            key for key, (flag_a, flag_b) in actual_by_key.items()
            if flag_a or flag_b
        },
    }

    print("\nBalanced benign fixture outcomes:")
    for label, keys in categories.items():
        print(f"{label}: {count_share(len(keys), total)}")

    all_keys = set(result_by_key)
    payout_queue = {
        case.key for case in BALANCED_FIXTURES if case.in_payout_queue
    }
    device_queue = categories["A OR B (D)"]
    outside_payout = all_keys - payout_queue

    print("\nIllustrative hand-assigned P comparison (not payout scoring):")
    print(f"P: {count_share(len(payout_queue), total)}")
    print(f"D = A OR B: {count_share(len(device_queue), total)}")
    print(
        "D outside P: "
        f"{count_share(len(device_queue - payout_queue), len(outside_payout))} "
        "(denominator is groups outside P)"
    )
    print(f"P OR D: {count_share(len(payout_queue | device_queue), total)}")
    print(
        "\nThese are scenario stress-test shares from hand-authored fixtures, "
        "not estimated real-world false-positive rates or measured payout "
        "performance. They do not recommend a scoring change."
    )


def main() -> None:
    actual_by_key = validate_fixtures()
    report_balanced_results(actual_by_key)


if __name__ == "__main__":
    main()
