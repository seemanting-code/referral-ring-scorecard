#!/usr/bin/env python3
"""Verify the local synthetic fixture, without scoring or editing any files."""
import csv
import hashlib
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CUTOFF = '2026-11-01T00:00:00Z'
END = '2026-12-12T00:00:00Z'


def rows(name):
    with (ROOT / name).open(newline='', encoding='utf-8') as f:
        yield from csv.DictReader(f)


def parse(value):
    out = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert out.strftime('%Y-%m-%dT%H:%M:%SZ') == value, value
    assert '2026-01-01T00:00:00Z' <= value < END, value
    return out


def unique(name, pk):
    out = {}
    for r in rows(name):
        assert None not in r and None not in r.values(), name
        assert r[pk] and r[pk] not in out, (name, r[pk])
        out[r[pk]] = r
    return out


def main():
    acc = unique('data/accounts.csv', 'account_id')
    refs = unique('data/referrals.csv', 'referral_id')
    rewards = unique('data/rewards.csv', 'reward_id')
    payouts = unique('data/payouts.csv', 'payout_id')
    label = unique('answer_key.csv', 'account_id')
    assert len(acc) == 25_000 and label.keys() == acc.keys()
    created = {a: r['created_at_utc'] for a, r in acc.items()}
    for stamp in created.values():
        parse(stamp)
    referees = set()
    for r in refs.values():
        a, b = r['referrer_account_id'], r['referee_account_id']
        assert r['referee_signup_at_utc'] == created[b]
        sent = r['referral_sent_at_utc']
        parse(sent)
        assert created[a] <= sent <= created[b] and a != b and b not in referees, r
        referees.add(b)
    login_times = defaultdict(list)
    devices = defaultdict(set)
    login_accounts = set()
    count = at_cutoff_or_later = 0
    previous = ''
    for count, r in enumerate(rows('data/logins.csv'), 1):
        assert None not in r and None not in r.values(), count
        assert r['login_id'] == f'L{count:08d}', count
        a, t = r['account_id'], r['login_at_utc']
        dt = parse(t)
        assert created[a] <= t and previous <= t, r
        assert r['login_success'] in ('0', '1') and r['ip_address'].startswith('198.51.100.'), r
        login_accounts.add(a)
        previous = t
        if t >= CUTOFF:
            at_cutoff_or_later += 1
        else:
            devices[r['device_id']].add(a)
        if r['login_success'] == '1' and a in referees:
            login_times[a].append(dt)
    assert count == 500_000 and 0 < at_cutoff_or_later < count
    assert login_accounts == acc.keys()
    eligible = {}
    for rid, r in refs.items():
        start = parse(r['referee_signup_at_utc'])
        times = login_times[r['referee_account_id']]
        if len(times) >= 3 and times[2] <= start + timedelta(days=14):
            eligible[rid] = times[2]
    claims = defaultdict(list)
    seen = set()
    for w in rewards.values():
        rid, kind, a = w['referral_id'], w['reward_type'], w['account_id']
        role, cents = {'referrer_bonus': ('referrer_account_id', '5000'),
                       'referee_bonus': ('referee_account_id', '2000')}[kind]
        assert a == refs[rid][role] and w['amount_cents'] == cents and w['currency'] == 'USD', w
        assert (rid, kind) not in seen, w
        seen.add((rid, kind))
        qualified = parse(w['qualified_at_utc'])
        assert qualified == eligible[rid], w
        c, e = w['claimed_at_utc'], w['expired_at_utc']
        assert w['status'] in ('open', 'claimed', 'expired'), w
        assert bool(c) == (w['status'] == 'claimed') and bool(e) == (w['status'] == 'expired'), w
        if c:
            assert qualified <= parse(c) <= qualified + timedelta(days=30), w
            claims[a].append((c, int(cents)))
        if e:
            assert parse(e) == qualified + timedelta(days=35), w
    assert len(seen) == 2 * len(eligible)
    destinations = defaultdict(set)
    dest_types = {}
    paid = set()
    for p in payouts.values():
        a, r, t = p['account_id'], p['requested_at_utc'], p['resolved_at_utc']
        dt = parse(r)
        assert created[a] <= r and a not in paid, p
        paid.add(a)
        assert p['status'] in ('pending', 'completed', 'failed'), p
        assert bool(t) == (p['status'] != 'pending'), p
        if t:
            assert parse(t) > dt, p
        funded = sum(cents for stamp, cents in claims[a] if stamp < r)
        assert p['currency'] == 'USD' and p['amount_cents'].isdigit(), p
        assert 0 < int(p['amount_cents']) <= funded, p
        dest, dtype = p['destination_id'], p['destination_type']
        assert dtype in ('bank_account', 'e_wallet') and dest_types.setdefault(dest, dtype) == dtype
        if r < CUTOFF:
            destinations[dest].add(a)
    scenarios = Counter(r['scenario'] for r in label.values())
    assert scenarios.keys() == {'background', 'planted_ring', 'benign_event', 'benign_shared_device'}
    ring_groups = {r['group_id'] for r in label.values() if r['scenario'] == 'planted_ring'}
    assert len(ring_groups) == 150
    benign_large = sum(len(a) >= 4 and all(label[x]['scenario'] == 'benign_shared_device' for x in a)
                       for a in devices.values())
    benign_dest = sum(len(a) >= 2 and all(label[x]['scenario'] != 'planted_ring' for x in a)
                      for a in destinations.values())
    assert benign_large > 0, benign_large
    assert benign_dest > 0, benign_dest
    assert any(r['qualified_at_utc'] < CUTOFF <= r['claimed_at_utc'] for r in rewards.values())
    assert any(p['requested_at_utc'] < CUTOFF <= p['resolved_at_utc'] for p in payouts.values())
    print(f'Accounts: {len(acc):,}; referrals: {len(refs):,}; logins: {count:,}; '
          f'rewards: {len(rewards):,}; payouts: {len(payouts):,}')
    print(f'Logins before cutoff: {count-at_cutoff_or_later:,}; at/after cutoff: {at_cutoff_or_later:,}')
    print(f'Pre-cutoff lookalikes: {benign_large} benign devices shared by 4+ accounts; '
          f'{benign_dest} destinations shared by 2+ benign accounts.')
    print('Answer key:', dict(sorted(scenarios.items())))
    print('PASS: counts, keys, joins, timestamps, reward rule, balances, cutoff cases, and lookalikes.')
    print('logins.csv SHA-256:', hashlib.sha256((ROOT / 'data/logins.csv').read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
