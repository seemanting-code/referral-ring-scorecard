import argparse
import csv
import html
import statistics
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

CUTOFF = datetime.fromisoformat("2026-11-01T00:00:00+00:00")

REQUIRED_HEADERS = {
    "accounts.csv": {"account_id", "created_at_utc"},
    "referrals.csv": {
        "referral_id",
        "referrer_account_id",
        "referee_account_id",
        "referral_sent_at_utc",
        "referee_signup_at_utc",
    },
    "logins.csv": {"account_id", "login_at_utc", "device_id", "login_success"},
    "rewards.csv": {
        "reward_id",
        "account_id",
        "referral_id",
        "qualified_at_utc",
        "claimed_at_utc",
    },
    "payouts.csv": {
        "payout_id",
        "account_id",
        "requested_at_utc",
        "destination_type",
        "destination_id",
        "resolved_at_utc",
        "status",
    },
}


@contextmanager
def csv_rows(path, required_headers):
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        headers = reader.fieldnames
        if not headers:
            raise ValueError(f"{path.name}: missing header row")
        if len(headers) != len(set(headers)):
            raise ValueError(f"{path.name}: duplicate header")
        missing = required_headers - set(headers)
        if missing:
            raise ValueError(
                f"{path.name}: missing required columns: {', '.join(sorted(missing))}"
            )

        def checked_rows():
            for line_number, row in enumerate(reader, start=2):
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(
                        f"{path.name}, line {line_number}: wrong number of columns"
                    )
                yield line_number, row

        yield checked_rows()


def required_text(row, column, filename, line_number):
    value = row.get(column, "").strip()
    if not value:
        raise ValueError(f"{filename}, line {line_number}: missing {column}")
    return value


def parse_utc(value, filename, line_number, column, optional=False):
    value = value.strip()
    if not value and optional:
        return None
    if not value:
        raise ValueError(f"{filename}, line {line_number}: missing {column}")

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(
            f"{filename}, line {line_number}: invalid timestamp in {column}"
        ) from None

    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(
            f"{filename}, line {line_number}: {column} must be a UTC timestamp"
        )
    return parsed


def shared_destination_count(destinations, referrer_id):
    return sum(
        len(account_ids) >= 2
        for account_ids in destinations.get(referrer_id, {}).values()
    )


def payout_tier(
    has_payout_requests,
    has_request_destinations,
    has_completed_destinations,
    completed_max_accounts,
    group_account_count,
    request_max_accounts,
):
    if not has_payout_requests or not (
        has_request_destinations or has_completed_destinations
    ):
        return "No payout evidence"
    if (
        completed_max_accounts >= 3
        and completed_max_accounts * 100 >= group_account_count * 40
    ):
        return "4/4"
    if (
        completed_max_accounts >= 3
        and completed_max_accounts * 100 >= group_account_count * 25
    ):
        return "3/4 — Elevated payout concentration"
    if completed_max_accounts >= 2:
        return "2/4"
    if request_max_accounts >= 2:
        return "1/4"
    return "0/4"


def _render_group_row(
    referrer_id,
    signup_text,
    links_text,
    reward_text,
    payout_text,
    payout_score_display,
    payout_score_class,
):
    values = [
        html.escape(referrer_id),
        signup_text,
        html.escape(links_text),
        html.escape(reward_text),
        html.escape(payout_text),
        "Not scored",
        "Not scored",
        "Not scored",
        payout_score_display,
        "Not scored",
    ]
    cells_html = "".join(
        f'<td class="{payout_score_class}">{value}</td>'
        if index == 8 and payout_score_class
        else f"<td>{value}</td>"
        for index, value in enumerate(values)
    )
    return "<tr>" + cells_html + "</tr>"


def _assemble_scorecard_page(rows_html):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Referral ring scorecard</title>
<style>
  body {{ margin: 2rem; color: #17212b; font: 15px/1.5 system-ui, sans-serif; }}
  h1 {{ margin-bottom: .25rem; }}
  .note {{ color: #465563; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; min-width: 1500px; width: 100%; }}
  caption {{ padding: .75rem 0; text-align: left; font-weight: 600; }}
  th, td {{ border: 1px solid #cbd3da; padding: .65rem; text-align: left; vertical-align: top; }}
  th {{ background: #edf2f6; }}
  tbody tr:nth-child(even) {{ background: #f8fafb; }}
  .payout-score-priority {{ background: #f8d7da; color: #58151c; font-weight: 600; }}
  .payout-score-elevated {{ background: #ffedc2; color: #5c4300; font-weight: 600; }}
</style>
</head>
<body>
<h1>Referral ring scorecard</h1>
<p class="note">Events are limited to times strictly before 2026-11-01T00:00:00Z.
Payout evidence points and highlights are manual-review signals, not fraud
verdicts; the other scores are intentionally not assigned. A displayed zero
is an observed zero;
“No data” means the required event detail was unavailable.</p>
<div class="table-wrap">
<table>
<caption>One row per referrer with at least one eligible direct referred signup</caption>
<thead>
<tr>
  <th scope="col">Referrer ID</th>
  <th scope="col">Referral activity</th>
  <th scope="col">Account links</th>
  <th scope="col">Reward activity</th>
  <th scope="col">Payout evidence</th>
  <th scope="col">Referral score / 4</th>
  <th scope="col">Account-links score / 4</th>
  <th scope="col">Reward score / 4</th>
  <th scope="col">Payout score / 4</th>
  <th scope="col">Total / 16</th>
</tr>
</thead>
<tbody>
{rows_html}
</tbody>
</table>
</div>
</body>
</html>
"""


def render_html(
    referees_by_referrer,
    invite_delays_by_referrer,
    successful_logins,
    missing_device_ids,
    device_accounts,
    reward_referrals,
    reward_claims,
    payout_requests,
    payout_completed,
    payout_pending,
    payout_failed,
    request_destinations,
    completed_destinations,
    missing_request_destinations,
    missing_completed_destinations,
):
    referrers = sorted(
        referees_by_referrer,
        key=lambda referrer_id: (
            -len(referees_by_referrer[referrer_id]),
            referrer_id,
        ),
    )

    body_rows = []
    for referrer_id in referrers:
        signup_count = len(referees_by_referrer[referrer_id])
        delays = invite_delays_by_referrer[referrer_id]
        if delays:
            median_days = statistics.median(delays) / 86400
            median_text = f"{median_days:.1f} days"
        else:
            median_text = "— (no invite/signup intervals)"

        if successful_logins[referrer_id] == 0:
            links_text = "0 shared devices (no successful logins)"
        elif not device_accounts.get(referrer_id):
            links_text = (
                f"No data (device IDs missing: {missing_device_ids[referrer_id]})"
            )
        else:
            invitee_ids = referees_by_referrer[referrer_id]
            shared_devices = 0
            max_with_referrer = 0
            max_without_referrer = 0

            for account_ids in device_accounts[referrer_id].values():
                if len(account_ids) < 2:
                    continue

                shared_devices += 1
                invitees_on_device = len(account_ids & invitee_ids)
                if referrer_id in account_ids:
                    max_with_referrer = max(
                        max_with_referrer, invitees_on_device
                    )
                else:
                    max_without_referrer = max(
                        max_without_referrer, invitees_on_device
                    )

            invitee_total = len(invitee_ids)
            links_text = f"{shared_devices} shared device" + ("" if shared_devices == 1 else "s")
            if max_with_referrer:
                links_text += (
                    f"; referrer + {max_with_referrer} of {invitee_total} "
                    "invitees on one device"
                )
            if max_without_referrer:
                device_word = "another" if max_with_referrer else "one"
                links_text += (
                    f"; {max_without_referrer} of {invitee_total} invitees "
                    f"on {device_word} device without the referrer"
                )
            if missing_device_ids[referrer_id]:
                links_text += (
                    f" ({missing_device_ids[referrer_id]} successful logins "
                    "missing device IDs)"
                )

        reward_text = (
            f"{len(reward_referrals[referrer_id])} qualified referrals; "
            f"{reward_claims[referrer_id]} individual reward claims"
        )

        request_shared = shared_destination_count(
            request_destinations, referrer_id
        )
        completed_shared = shared_destination_count(
            completed_destinations, referrer_id
        )
        group_account_count = len(
            referees_by_referrer[referrer_id] | {referrer_id}
        )

        request_destination_sets = request_destinations.get(referrer_id, {})
        if request_destination_sets:
            request_max_text = (
                f"{max(len(accounts) for accounts in request_destination_sets.values())} "
                f"of {group_account_count} group accounts requested"
            )
        else:
            request_max_text = "no known destination for requests"

        completed_destination_sets = completed_destinations.get(
            referrer_id, {}
        )
        if completed_destination_sets:
            completed_max_text = (
                f"{max(len(accounts) for accounts in completed_destination_sets.values())} "
                f"of {group_account_count} completed"
            )
        else:
            completed_max_text = "no known destination for completed payouts"

        payout_text = (
            f"{payout_requests[referrer_id]} requests; "
            f"{payout_completed[referrer_id]} completed; "
            f"{payout_pending[referrer_id]} pending; "
            f"{payout_failed[referrer_id]} failed. "
            f"Shared destinations: {request_shared} for requests "
            f"({missing_request_destinations[referrer_id]} missing request "
            f"destinations); {completed_shared} for completed payouts "
            f"({missing_completed_destinations[referrer_id]} missing "
            "completed-payout destinations). "
            f"Most on one destination: {request_max_text}; "
            f"{completed_max_text}."
        )

        request_max_accounts = max(
            (len(accounts) for accounts in request_destination_sets.values()),
            default=0,
        )
        completed_max_accounts = max(
            (len(accounts) for accounts in completed_destination_sets.values()),
            default=0,
        )
        payout_score_text = payout_tier(
            bool(payout_requests[referrer_id]),
            bool(request_destination_sets),
            bool(completed_destination_sets),
            completed_max_accounts,
            group_account_count,
            request_max_accounts,
        )

        payout_score_class = {
            "4/4": "payout-score-priority",
            "3/4 — Elevated payout concentration": "payout-score-elevated",
        }.get(payout_score_text, "")
        payout_score_display = (
            "4/4: Priority review."
            if payout_score_text == "4/4"
            else payout_score_text
        )

        body_rows.append(
            _render_group_row(
                referrer_id,
                f"{signup_count} distinct signups; median invite-to-signup {median_text}",
                links_text,
                reward_text,
                payout_text,
                payout_score_display,
                payout_score_class,
            )
        )

    rows_html = "\n".join(body_rows)
    return _assemble_scorecard_page(rows_html)


@dataclass
class AccountIndex:
    accounts: dict
    eligible_accounts: set


@dataclass
class ReferralIndex:
    referees_by_referrer: dict
    invite_delays_by_referrer: defaultdict
    referrer_by_referral_id: dict
    all_referral_ids: set


@dataclass
class GroupIndex:
    groups_by_account: defaultdict


@dataclass
class LoginEvidence:
    successful_logins: Counter
    missing_device_ids: Counter
    device_accounts: defaultdict


@dataclass
class RewardEvidence:
    reward_referrals: defaultdict
    reward_claims: Counter


@dataclass
class PayoutEvidence:
    payout_requests: Counter
    payout_completed: Counter
    payout_pending: Counter
    payout_failed: Counter
    missing_request_destinations: Counter
    missing_completed_destinations: Counter
    request_destinations: defaultdict
    completed_destinations: defaultdict


def _load_account_index(path):
    accounts = {}
    seen_account_ids = set()
    with csv_rows(path, REQUIRED_HEADERS["accounts.csv"]) as rows:
        for line_number, row in rows:
            account_id = required_text(
                row, "account_id", "accounts.csv", line_number
            )
            if account_id in seen_account_ids:
                raise ValueError(f"accounts.csv, line {line_number}: duplicate account_id")
            seen_account_ids.add(account_id)
            created_at = parse_utc(
                row["created_at_utc"], "accounts.csv", line_number, "created_at_utc"
            )
            accounts[account_id] = created_at

    eligible_accounts = {
        account_id
        for account_id, created_at in accounts.items()
        if created_at < CUTOFF
    }
    return AccountIndex(accounts, eligible_accounts)


def _load_referral_index(path, account_index):
    referees_by_referrer = {}
    invite_delays_by_referrer = defaultdict(list)
    referrer_by_referral_id = {}
    all_referral_ids = set()

    with csv_rows(path, REQUIRED_HEADERS["referrals.csv"]) as rows:
        for line_number, row in rows:
            referral_id = required_text(
                row, "referral_id", "referrals.csv", line_number
            )
            if referral_id in all_referral_ids:
                raise ValueError(f"referrals.csv, line {line_number}: duplicate referral_id")
            all_referral_ids.add(referral_id)

            referrer_id = required_text(
                row, "referrer_account_id", "referrals.csv", line_number
            )
            referee_id = required_text(
                row, "referee_account_id", "referrals.csv", line_number
            )
            if (
                referrer_id not in account_index.accounts
                or referee_id not in account_index.accounts
            ):
                raise ValueError(
                    f"referrals.csv, line {line_number}: account reference not found"
                )

            sent_at = parse_utc(
                row["referral_sent_at_utc"],
                "referrals.csv",
                line_number,
                "referral_sent_at_utc",
            )
            signup_at = parse_utc(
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
                signup_at >= CUTOFF
                or referrer_id not in account_index.eligible_accounts
                or referee_id not in account_index.eligible_accounts
            ):
                continue

            referees_by_referrer.setdefault(referrer_id, set()).add(referee_id)
            invite_delays_by_referrer[referrer_id].append(
                (signup_at - sent_at).total_seconds()
            )
            referrer_by_referral_id[referral_id] = referrer_id

    return ReferralIndex(
        referees_by_referrer,
        invite_delays_by_referrer,
        referrer_by_referral_id,
        all_referral_ids,
    )


def _index_group_members(referees_by_referrer):
    groups_by_account = defaultdict(set)
    for referrer_id, referee_ids in referees_by_referrer.items():
        groups_by_account[referrer_id].add(referrer_id)
        for referee_id in referee_ids:
            groups_by_account[referee_id].add(referrer_id)
    return GroupIndex(groups_by_account)


def _load_login_evidence(path, account_index, group_index):
    successful_logins = Counter()
    missing_device_ids = Counter()
    device_accounts = defaultdict(lambda: defaultdict(set))

    with csv_rows(path, REQUIRED_HEADERS["logins.csv"]) as rows:
        for line_number, row in rows:
            account_id = required_text(
                row, "account_id", "logins.csv", line_number
            )
            if account_id not in account_index.accounts:
                raise ValueError(
                    f"logins.csv, line {line_number}: account reference not found"
                )

            login_at = parse_utc(
                row["login_at_utc"], "logins.csv", line_number, "login_at_utc"
            )
            if login_at >= CUTOFF:
                continue

            login_success = required_text(
                row, "login_success", "logins.csv", line_number
            )
            if login_success not in {"0", "1"}:
                raise ValueError(
                    f"logins.csv, line {line_number}: login_success must be 0 or 1"
                )
            if login_success != "1":
                continue

            device_id = row["device_id"].strip()
            for referrer_id in group_index.groups_by_account.get(account_id, ()):
                successful_logins[referrer_id] += 1
                if not device_id:
                    missing_device_ids[referrer_id] += 1
                    continue
                device_accounts[referrer_id][device_id].add(account_id)
    return LoginEvidence(
        successful_logins, missing_device_ids, device_accounts
    )


def _load_reward_evidence(path, account_index, referral_index):
    reward_referrals = defaultdict(set)
    reward_claims = Counter()
    seen_reward_ids = set()

    with csv_rows(path, REQUIRED_HEADERS["rewards.csv"]) as rows:
        for line_number, row in rows:
            reward_id = required_text(row, "reward_id", "rewards.csv", line_number)
            if reward_id in seen_reward_ids:
                raise ValueError(f"rewards.csv, line {line_number}: duplicate reward_id")
            seen_reward_ids.add(reward_id)

            account_id = required_text(row, "account_id", "rewards.csv", line_number)
            if account_id not in account_index.accounts:
                raise ValueError(
                    f"rewards.csv, line {line_number}: account reference not found"
                )
            referral_id = required_text(
                row, "referral_id", "rewards.csv", line_number
            )
            if referral_id not in referral_index.all_referral_ids:
                raise ValueError(
                    f"rewards.csv, line {line_number}: referral reference not found"
                )

            qualified_at = parse_utc(
                row["qualified_at_utc"],
                "rewards.csv",
                line_number,
                "qualified_at_utc",
            )
            claimed_at = parse_utc(
                row["claimed_at_utc"],
                "rewards.csv",
                line_number,
                "claimed_at_utc",
                optional=True,
            )
            if qualified_at >= CUTOFF:
                continue

            referrer_id = referral_index.referrer_by_referral_id.get(referral_id)
            if referrer_id is None:
                raise ValueError(
                    f"rewards.csv, line {line_number}: qualifying reward has no "
                    "eligible referral"
                )

            reward_referrals[referrer_id].add(referral_id)
            if claimed_at is not None and claimed_at < CUTOFF:
                reward_claims[referrer_id] += 1
    return RewardEvidence(reward_referrals, reward_claims)


def _load_payout_evidence(path, account_index, group_index):
    payout_requests = Counter()
    payout_completed = Counter()
    payout_pending = Counter()
    payout_failed = Counter()
    missing_request_destinations = Counter()
    missing_completed_destinations = Counter()
    request_destinations = defaultdict(lambda: defaultdict(set))
    completed_destinations = defaultdict(lambda: defaultdict(set))
    seen_payout_ids = set()

    with csv_rows(path, REQUIRED_HEADERS["payouts.csv"]) as rows:
        for line_number, row in rows:
            payout_id = required_text(row, "payout_id", "payouts.csv", line_number)
            if payout_id in seen_payout_ids:
                raise ValueError(f"payouts.csv, line {line_number}: duplicate payout_id")
            seen_payout_ids.add(payout_id)

            account_id = required_text(row, "account_id", "payouts.csv", line_number)
            if account_id not in account_index.accounts:
                raise ValueError(
                    f"payouts.csv, line {line_number}: account reference not found"
                )

            requested_at = parse_utc(
                row["requested_at_utc"],
                "payouts.csv",
                line_number,
                "requested_at_utc",
            )
            resolved_at = parse_utc(
                row["resolved_at_utc"],
                "payouts.csv",
                line_number,
                "resolved_at_utc",
                optional=True,
            )
            if requested_at >= CUTOFF:
                continue

            referrer_ids = group_index.groups_by_account.get(account_id, ())
            if not referrer_ids:
                continue

            if resolved_at is not None and resolved_at < CUTOFF:
                status = required_text(row, "status", "payouts.csv", line_number)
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
                if destination is None:
                    missing_request_destinations[referrer_id] += 1
                else:
                    request_destinations[referrer_id][destination].add(account_id)

                if status == "completed":
                    payout_completed[referrer_id] += 1
                    if destination is None:
                        missing_completed_destinations[referrer_id] += 1
                    else:
                        completed_destinations[referrer_id][destination].add(account_id)
                elif status == "failed":
                    payout_failed[referrer_id] += 1
                else:
                    payout_pending[referrer_id] += 1

    return PayoutEvidence(
        payout_requests,
        payout_completed,
        payout_pending,
        payout_failed,
        missing_request_destinations,
        missing_completed_destinations,
        request_destinations,
        completed_destinations,
    )


def build_scorecard(data_dir, output):
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing output: {output}")

    paths = {name: data_dir / name for name in REQUIRED_HEADERS}
    for path in paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"required CSV not found: {path}")

    account_index = _load_account_index(paths["accounts.csv"])
    referral_index = _load_referral_index(
        paths["referrals.csv"], account_index
    )
    group_index = _index_group_members(referral_index.referees_by_referrer)
    login_evidence = _load_login_evidence(
        paths["logins.csv"], account_index, group_index
    )
    reward_evidence = _load_reward_evidence(
        paths["rewards.csv"], account_index, referral_index
    )
    payout_evidence = _load_payout_evidence(
        paths["payouts.csv"], account_index, group_index
    )

    document = render_html(
        referral_index.referees_by_referrer,
        referral_index.invite_delays_by_referrer,
        login_evidence.successful_logins,
        login_evidence.missing_device_ids,
        login_evidence.device_accounts,
        reward_evidence.reward_referrals,
        reward_evidence.reward_claims,
        payout_evidence.payout_requests,
        payout_evidence.payout_completed,
        payout_evidence.payout_pending,
        payout_evidence.payout_failed,
        payout_evidence.request_destinations,
        payout_evidence.completed_destinations,
        payout_evidence.missing_request_destinations,
        payout_evidence.missing_completed_destinations,
    )

    with output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(document)


def main():
    parser = argparse.ArgumentParser(
        description="Build an offline referral scorecard from the five CSV files."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="folder containing accounts.csv, referrals.csv, logins.csv, "
        "rewards.csv, and payouts.csv",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="HTML output path; existing files are never overwritten",
    )
    args = parser.parse_args()

    try:
        build_scorecard(args.data_dir, args.output)
    except (OSError, csv.Error, ValueError) as error:
        parser.error(str(error))

    print(f"Scorecard written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())