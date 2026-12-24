#!/usr/bin/env python3
"""Deterministic synthetic referral-ring mock telemetry generator.

Project: referral-ring-scorecard
Purpose: defensive analytics fixture ONLY. Generates static mock CSVs for
         studying referral-abuse patterns in a scorecard. It never creates
         real accounts or sessions, contains no credentials, no real
         identities or PII, and performs no scoring or enforcement.

Run:  python generate_data.py
Out:  ./data/accounts.csv, referrals.csv, logins.csv, rewards.csv,
      payouts.csv  (+ answer_key.csv beside ./data)

Standard library only. Python 3.13 (Windows/macOS/Linux).
Fixed seed -> reproducible output on the same Python release series.
"""

import csv
import hashlib
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 20261213
OUT_DIR = Path(__file__).resolve().parent / "data"
ANSWER_KEY_PATH = Path(__file__).resolve().parent / "answer_key.csv"

N_ACCOUNTS = 25_000
N_RINGS = 150                 # planted referral rings (the answer key)
TARGET_LOGINS = 500_000       # exact login row count
ANALYSIS_CUTOFF = datetime(2026, 11, 1, tzinfo=timezone.utc)  # strict as-of
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)                # first signup
T_END = datetime(2026, 12, 12, tzinfo=timezone.utc)           # last raw event

COUNTRIES = ["SG", "HK", "MY", "ID", "PH", "VN", "IN", "US", "GB", "AU"]
COUNTRY_W = [18, 16, 10, 10, 8, 8, 8, 8, 7, 7]
USER_AGENTS = ["Chrome-Windows", "Chrome-Android", "Safari-iOS",
               "Safari-macOS", "Edge-Windows", "Firefox-Windows"]
UA_W = [30, 28, 16, 8, 10, 8]
REFERRAL_REWARD_CENTS = 5000
REFEREE_REWARD_CENTS = 2000
CURRENCY = "USD"


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rand_dt(rng, start, end):
    span = int((end - start).total_seconds())
    return start + timedelta(seconds=rng.randrange(max(span, 1)))


def _generate_accounts(rng):
    accounts = []  # dicts
    for i in range(1, N_ACCOUNTS + 1):
        # 95% of accounts created before the analysis cutoff; 5% after,
        # retained in raw data but excluded from any as-of analysis.
        if rng.random() < 0.95:
            created = rand_dt(rng, T0, ANALYSIS_CUTOFF - timedelta(days=1))
        else:
            created = rand_dt(rng, ANALYSIS_CUTOFF, T_END - timedelta(days=2))
        accounts.append({
            "account_id": f"A{i:07d}",
            "username": f"user_{i:07d}",
            "created_at_utc": created,
            "home_country": rng.choices(COUNTRIES, COUNTRY_W)[0],
            # Each account has 1-2 baseline devices / IP tokens
            "devices": [f"D{rng.randrange(16**10):010x}"
                        for _ in range(rng.randint(1, 2))],
            "ips": [f"198.51.100.{rng.randint(2, 254)}"
                    for _ in range(rng.randint(1, 2))],
        })
    acc_by_id = {a["account_id"]: a for a in accounts}
    return accounts, acc_by_id


def _generate_rings_and_families(rng, acc_by_id):
    # Shuffle cohort allocation so ID ranges do not encode the labels.
    ring_members = set()
    rings = []  # (ring_id, referrer_id, [referee_ids], meta)
    assignment = list(acc_by_id)
    rng.shuffle(assignment)
    pool = iter(assignment)
    for r in range(1, N_RINGS + 1):
        size = rng.randint(4, 15)
        ids = [next(pool) for _ in range(size)]
        referrer = ids[0]
        referees = ids[1:]
        shared_device = f"D{rng.randrange(16**10):010x}"
        shared_ip = rng.choice(acc_by_id[referrer]["ips"])
        payout_dests = [f"DEST-{rng.randrange(16**10):010x}"
                        for _ in range(rng.randint(1, 2))]
        burst_start = rand_dt(rng, T0 + timedelta(days=14),
                              ANALYSIS_CUTOFF - timedelta(days=10))
        rings.append({
            "ring_id": f"RING-{r:04d}",
            "referrer": referrer,
            "referees": referees,
            "device": shared_device,
            "ip": shared_ip,
            "payout_dests": payout_dests,
            "burst_start": burst_start,
        })
        for a in ids:
            ring_members.add(a)
        # referee signups burst inside 24-72h of each other
        for ref_id in referees:
            acc_by_id[ref_id]["created_at_utc"] = (
                burst_start + timedelta(hours=rng.randint(0, 72),
                                        minutes=rng.randint(0, 59)))
        acc_by_id[referrer]["created_at_utc"] = (
            burst_start - timedelta(days=rng.randint(1, 5)))

    # legitimate lookalikes: groups sharing one device, 2-8 accounts,
    # some shared mock payout destinations
    fam_members = set()
    fam_pool = iter(a for a in assignment if a not in ring_members)
    families = []
    for f in range(200):
        size = rng.randint(2, 8)
        ids = []
        for _ in range(size):
            try:
                ids.append(next(fam_pool))
            except StopIteration:
                break
        if len(ids) < 2:
            continue
        device = f"D{rng.randrange(16**10):010x}"
        families.append({"family_id": f"FAM-{f:04d}", "members": ids,
                         "device": device})
        fam_members.update(ids)

    return assignment, rings, families, ring_members, fam_members


def _generate_referrals(
    rng, accounts, acc_by_id, assignment, rings, ring_members, fam_members
):
    referrals = []
    seen_referees = set()

    def add_referral(referrer, referee, sent_at, channel):
        if referee in seen_referees or referrer == referee:
            return
        seen_referees.add(referee)
        referrals.append({
            "referrer": referrer,
            "referee": referee,
            "sent_at": max(sent_at, acc_by_id[referrer]["created_at_utc"]),
            "signup_at": acc_by_id[referee]["created_at_utc"],
            "channel": channel,
        })

    # ring referrals: all referees referred by the ring referrer,
    # invites sent in a tight burst just before the signup burst
    for ring in rings:
        for ref_id in ring["referees"]:
            signup = acc_by_id[ref_id]["created_at_utc"]
            add_referral(ring["referrer"], ref_id,
                         signup - timedelta(hours=rng.randint(1, 12)),
                         rng.choice(["link", "qr", "email", "social"]))

    # Benign event clusters: a single public event can create a signup burst.
    # Model the resulting records only. No account creation or session actions.
    event_candidates = [a for a in assignment if a not in ring_members and a not in fam_members]
    benign_events = []
    cohort_rng = iter(event_candidates)
    for j in range(60):
        host, *guests = [next(cohort_rng) for _ in range(rng.randint(4, 12))]
        event_at = rand_dt(rng, T0 + timedelta(days=14), ANALYSIS_CUTOFF - timedelta(days=10))
        acc_by_id[host]["created_at_utc"] = event_at - timedelta(days=rng.randint(1, 10))
        for guest in guests:
            signup = event_at + timedelta(hours=rng.randint(0, 72), minutes=rng.randint(0, 59))
            acc_by_id[guest]["created_at_utc"] = signup
            add_referral(host, guest, signup - timedelta(hours=rng.randint(1, 12)),
                         rng.choice(["link", "qr", "email", "social"]))
        benign_events.append((f"EVENT-{j+1:04d}", [host, *guests]))
    event_members = {a for _, members in benign_events for a in members}

    # Organic referrers: invitations spread across the observation window.
    organic_ids = [a["account_id"] for a in accounts
                   if a["account_id"] not in ring_members and a["account_id"] not in event_members]
    rng.shuffle(organic_ids)
    referee_cursor = iter(organic_ids)
    referrers = organic_ids[:400]
    for referrer in referrers:
        for _ in range(rng.randint(1, 6)):
            try:
                referee = next(referee_cursor)
            except StopIteration:
                break
            signup = acc_by_id[referee]["created_at_utc"]
            if acc_by_id[referrer]["created_at_utc"] >= signup:
                continue
            add_referral(referrer, referee,
                         signup - timedelta(days=rng.randint(0, 14)),
                         rng.choice(["link", "email", "qr", "social"]))
    referrals.sort(key=lambda r: (r["sent_at"], r["referee"]))
    for j, r in enumerate(referrals, 1):
        r["referral_id"] = f"R{j:07d}"

    return referrals, benign_events, event_members


def _generate_logins(rng, accounts, acc_by_id, rings, families):
    logins = []  # (login_at, account_id, device, ip, ua, success, method)

    def core_login(acc_id, when, device, ip, ua=None, success=1):
        logins.append((when, acc_id, device, ip,
                       ua or rng.choices(USER_AGENTS, UA_W)[0],
                       success, "password"))

    # baseline organic logins for every account
    for acc in accounts:
        n = rng.randint(5, 25)
        for _ in range(n):
            when = rand_dt(rng, acc["created_at_utc"], T_END)
            core_login(acc["account_id"], when,
                       rng.choice(acc["devices"]), rng.choice(acc["ips"]),
                       success=1 if rng.random() < 0.97 else 0)

    # ring logins: correlated windows on the shared device/IP
    for ring in rings:
        for acc_id in [ring["referrer"]] + ring["referees"]:
            if rng.random() < 0.22:
                continue
            acc = acc_by_id[acc_id]
            n = rng.randint(10, 30)
            for _ in range(n):
                when = rand_dt(rng, max(ring["burst_start"], acc["created_at_utc"]),
                               min(T_END, ring["burst_start"] + timedelta(days=21)))
                core_login(acc_id, min(when, T_END), ring["device"],
                           ring["ip"],
                           success=1 if rng.random() < 0.99 else 0)

    # family lookalike logins: same device with background IP tokens
    for fam in families:
        for acc_id in fam["members"]:
            acc = acc_by_id[acc_id]
            for _ in range(rng.randint(4, 10)):
                when = rand_dt(rng, acc["created_at_utc"], T_END)
                core_login(acc_id, when, fam["device"],
                           rng.choice(acc["ips"]))

    core_count = len(logins)
    assert core_count < TARGET_LOGINS, (
        f"core logins {core_count} exceed target {TARGET_LOGINS}; "
        "lower baseline counts")
    # deterministic filler: extra organic logins until exactly TARGET_LOGINS
    while len(logins) < TARGET_LOGINS:
        acc = accounts[rng.randrange(N_ACCOUNTS)]
        when = rand_dt(rng, acc["created_at_utc"], T_END)
        core_login(acc["account_id"], when,
                   rng.choice(acc["devices"]), rng.choice(acc["ips"]),
                   success=1 if rng.random() < 0.97 else 0)

    logins.sort(key=lambda t: (t[0], t[1]))  # by time, then account

    return logins, core_count


def _generate_rewards_and_payouts(
    rng, referrals, logins, rings, families, benign_events, ring_members,
    acc_by_id,
):
    # documented mock rule: a referral qualifies when the referee has >=3 successful
    # logins within 14 days of signup. Rings qualify fast; organic spread.
    login_by_acc = {}
    for when, acc_id, _, _, _, success, _ in logins:
        if success:
            login_by_acc.setdefault(acc_id, []).append(when)

    rewards = []
    for r in referrals:
        signup = r["signup_at"]
        early = [t for t in login_by_acc.get(r["referee"], [])
                 if signup <= t <= signup + timedelta(days=14)]
        if len(early) < 3:
            continue
        q_at = early[2]
        for rtype, amt, who in (("referrer_bonus", REFERRAL_REWARD_CENTS, r["referrer"]),
                                 ("referee_bonus", REFEREE_REWARD_CENTS, r["referee"])):
            quick = rng.random() < (0.65 if r["referrer"] in ring_members else 0.35)
            c_at = q_at + timedelta(hours=rng.randint(0, 47) if quick else rng.randint(48, 720))
            x_at = q_at + timedelta(days=35)
            status, claimed, expired = "open", "", ""
            if rng.random() < 0.08:
                if x_at < T_END:
                    status, expired = "expired", iso(x_at)
            elif c_at < T_END:
                status, claimed = "claimed", iso(c_at)
            rewards.append({
                "account_id": who, "referral_id": r["referral_id"],
                "reward_type": rtype, "amount_cents": amt, "currency": CURRENCY,
                "qualified_at_utc": iso(q_at), "claimed_at_utc": claimed,
                "expired_at_utc": expired, "status": status,
            })
    rewards.sort(key=lambda w: (w["qualified_at_utc"], w["account_id"], w["referral_id"]))
    for j, w in enumerate(rewards, 1):
        w["reward_id"] = f"W{j:07d}"

    claims = {}
    for w in rewards:
        if w["status"] == "claimed":
            claims.setdefault(w["account_id"], []).append(w)
    ring_of = {a: ring for ring in rings for a in [ring["referrer"], *ring["referees"]]}
    family_dest = {}
    for fam in families:
        if rng.random() < 0.45:
            dest = f"DEST-{rng.randrange(16**10):010x}"
            family_dest.update((a, dest) for a in fam["members"])
    # Some benign event participants use the same mock destination token.
    for _, members in benign_events:
        if rng.random() < 0.55:
            dest = f"DEST-{rng.randrange(16**10):010x}"
            family_dest.update((a, dest) for a in members)
    payouts = []
    dest_types = {}
    for acc_id, rows in claims.items():
        if rng.random() < 0.25:
            continue
        ring = ring_of.get(acc_id)
        dest = family_dest.get(acc_id)
        if ring and rng.random() < 0.68:
            dest = rng.choice(ring["payout_dests"])
        if dest is None:
            dest = f"DEST-{rng.randrange(16**10):010x}"
        if dest not in dest_types:
            dest_types[dest] = rng.choice(["bank_account", "e_wallet"])
        latest = datetime.fromisoformat(max(w["claimed_at_utc"] for w in rows).replace("Z", "+00:00"))
        req = latest + timedelta(hours=rng.randint(1, 24 * 20))
        if req >= T_END:
            continue
        resolved = req + timedelta(hours=rng.randint(1, 72))
        status = "pending"
        resolved_at = ""
        if resolved < T_END and rng.random() < 0.95:
            status = rng.choices(["completed", "failed"], [94, 6])[0]
            resolved_at = iso(resolved)
        payouts.append({
            "account_id": acc_id, "requested_at_utc": iso(req),
            "amount_cents": sum(w["amount_cents"] for w in rows), "currency": CURRENCY,
            "destination_type": dest_types[dest], "destination_id": dest,
            "status": status, "resolved_at_utc": resolved_at,
        })
    payouts.sort(key=lambda p: (p["requested_at_utc"], p["account_id"]))
    for j, p in enumerate(payouts, 1):
        p["payout_id"] = f"P{j:07d}"

    return rewards, payouts


def _write_outputs(
    accounts, referrals, logins, rewards, payouts, rings, families,
    benign_events, acc_by_id, ring_members, fam_members, event_members,
    core_count,
):
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(OUT_DIR / "accounts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["account_id", "username", "created_at_utc",
                    "home_country"])
        for a in accounts:
            w.writerow([a["account_id"], a["username"],
                        iso(a["created_at_utc"]), a["home_country"]])

    with open(OUT_DIR / "referrals.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["referral_id", "referrer_account_id",
                    "referee_account_id", "referral_sent_at_utc",
                    "referee_signup_at_utc", "channel"])
        for r in referrals:
            w.writerow([r["referral_id"], r["referrer"], r["referee"],
                        iso(r["sent_at"]), iso(r["signup_at"]), r["channel"]])

    with open(OUT_DIR / "logins.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["login_id", "account_id", "login_at_utc", "device_id",
                    "ip_address", "user_agent", "login_success",
                    "auth_method"])
        for j, (when, acc_id, dev, ip, ua, ok, method) in enumerate(logins, 1):
            w.writerow([f"L{j:08d}", acc_id, iso(when), dev, ip, ua,
                        ok, method])

    with open(OUT_DIR / "rewards.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["reward_id", "account_id", "referral_id", "reward_type",
                    "amount_cents", "currency", "qualified_at_utc",
                    "claimed_at_utc", "expired_at_utc", "status"])
        for w_ in rewards:
            w.writerow([w_["reward_id"], w_["account_id"], w_["referral_id"],
                        w_["reward_type"], w_["amount_cents"], w_["currency"],
                        w_["qualified_at_utc"], w_["claimed_at_utc"],
                        w_["expired_at_utc"], w_["status"]])

    with open(OUT_DIR / "payouts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["payout_id", "account_id", "requested_at_utc",
                    "amount_cents", "currency", "destination_type",
                    "destination_id", "resolved_at_utc", "status"])
        for p in payouts:
            w.writerow([p["payout_id"], p["account_id"], p["requested_at_utc"],
                        p["amount_cents"], p["currency"],
                        p["destination_type"], p["destination_id"],
                        p["resolved_at_utc"], p["status"]])

    # answer key: keep OUTSIDE data/ so it never feeds an analysis by mistake
    with open(ANSWER_KEY_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["account_id", "scenario", "group_id", "role"])
        memberships = [(a, "planted_ring", ring["ring_id"], "referrer" if a == ring["referrer"] else "referee")
                       for ring in rings for a in [ring["referrer"], *ring["referees"]]]
        memberships += [(a, "benign_shared_device", fam["family_id"], "member")
                        for fam in families for a in fam["members"]]
        memberships += [(a, "benign_event", group, "host" if a == members[0] else "guest")
                        for group, members in benign_events for a in members]
        memberships += [(a, "background", "", "") for a in acc_by_id
                        if a not in ring_members and a not in fam_members and a not in event_members]
        w.writerows(sorted(memberships))

    # ---------------- summary ----------------
    sha = hashlib.sha256(
        (OUT_DIR / "logins.csv").read_bytes()).hexdigest()
    n_ring_ref = sum(len(r["referees"]) + 1 for r in rings)
    print(f"accounts:   {len(accounts)}")
    print(f"referrals:  {len(referrals)}")
    print(f"logins:     {len(logins)}  (core {core_count}, filler "
          f"{len(logins) - core_count})")
    print(f"rewards:    {len(rewards)}")
    print(f"payouts:    {len(payouts)}")
    print(f"rings:      {len(rings)} covering {n_ring_ref} accounts "
          f"(+ {sum(len(f_['members']) for f_ in families)} legit family "
          f"lookalikes)")
    print(f"logins.csv sha256: {sha}")
    print("wrote:", ", ".join(sorted(p.name for p in OUT_DIR.iterdir())),
          "+ answer_key.csv")


def main():
    files = ("accounts.csv", "referrals.csv", "logins.csv", "rewards.csv", "payouts.csv")
    if ANSWER_KEY_PATH.exists() or any((OUT_DIR / name).exists() for name in files):
        raise SystemExit("Existing fixture files found. Copy this script to a fresh folder to regenerate.")
    rng = random.Random(SEED)

    accounts, acc_by_id = _generate_accounts(rng)
    (assignment, rings, families, ring_members,
     fam_members) = _generate_rings_and_families(rng, acc_by_id)
    referrals, benign_events, event_members = _generate_referrals(
        rng, accounts, acc_by_id, assignment, rings, ring_members, fam_members
    )
    logins, core_count = _generate_logins(
        rng, accounts, acc_by_id, rings, families
    )
    rewards, payouts = _generate_rewards_and_payouts(
        rng, referrals, logins, rings, families, benign_events, ring_members,
        acc_by_id,
    )
    _write_outputs(
        accounts, referrals, logins, rewards, payouts, rings, families,
        benign_events, acc_by_id, ring_members, fam_members, event_members,
        core_count,
    )


if __name__ == "__main__":
    main()
