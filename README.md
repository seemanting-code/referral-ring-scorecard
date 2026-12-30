# Referral Ring Scorecard

Built by Karen See.

**Question:** When referral accounts look connected, which groups should an investigator review first?
**Result:** On a frozen holdout, payout score 3/4 or higher queued 10 of 25 planted rings and 2 of 46 non-ring groups; 15 of 25 rings stayed below the cutoff.
**Limit:** Synthetic fixture only — these numbers describe this data, not live performance, and a score sets review priority, not a finding of fraud.

**Question:** When referral accounts look connected, which groups should an investigator review first — and what evidence is strong enough to move a group up the queue?

I built a synthetic, end-to-end investigation to answer that. The scorecard puts four kinds of evidence side by side — referral activity, shared devices, reward activity, and payout destinations — and currently scores **payout evidence only**. The score sets manual-review priority. It is not a finding of fraud and it takes no action on accounts.

All data is fictional: 25,000 accounts and 500,000 mock login attempts, with planted referral rings alongside benign lookalikes (households sharing a device, event groups). I froze the payout tiers on 415 development groups, then scored a 71-group holdout once, without retuning.

![Referral ring scorecard: the first seven referrer rows, with payout evidence scored and the other categories not scored](docs/scorecard.svg)

*The scorecard's first seven rows (synthetic data). Payout evidence is the only scored category; the amber 3/4 and red 4/4 cells mark where manual review starts.*

## What the holdout showed (synthetic)

| Review cutoff | Planted rings queued | Non-ring groups queued |
| --- | ---: | ---: |
| Payout score 3/4 or higher | 10 of 25 | 2 of 46 (both benign event groups) |
| Payout score 4/4 only | 6 of 25 | 0 of 46 |

The blind spot matters as much as the hits: 15 of 25 planted groups stayed below 3/4, mostly because fewer than three accounts completed payouts to one destination. These numbers describe this fixture, not live performance.

## A decision I made: device evidence stays unscored

A shared device is useful context, but a household can share one legitimately. I tested device evidence three ways — as an added review trigger, against hand-built benign sharing cases, and as a tiebreaker at fixed review capacity. The tiebreaker helped in one small fictional cohort (2 planted rings selected instead of 1, with the same 4 review slots), but one worked example is not enough to adopt it. Device links remain supporting evidence: no score points, no standalone review trigger.

## How I used AI

I used AI assistance to draft and review code and to stress-test my reasoning, with guardrails: no answer-key labels as features, no tuning on the holdout, and every threshold checked against benign lookalikes before I kept it. The investigation choices — what counts as evidence, where the tiers sit, and what not to score — are mine, and the walkthrough shows the reasoning.

## Known limitations

The current account-link checks count distinct accounts with successful pre-cutoff logins on the same device within a referral group; they do not use IP addresses. A heavily shared device, such as a kiosk or shared tablet, could make unrelated accounts within the same referral group look connected. If IP-based links are added later, shared office networks could create a similar false signal. A shared link alone is not evidence of a fraud ring. Before production, I would measure group sizes, test a cap or down-weighting rule for very common links, and check whether it reduces false positives without missing genuine rings. This is proposed work, not implemented.

[Read the end-to-end investigation walkthrough](docs/end-to-end-investigation.md)

## Run it

```powershell
python generate_data.py
python validate_data.py
python build_scorecard.py --data-dir .\data --output .\scorecard.html
```

Then open `scorecard.html` in a browser. If you use the Windows Python launcher, run the same commands with `py -3.13` instead of `python`. Standard library only; no installs, internet, or sign-in needed. The generator refuses to overwrite existing fixtures, so use a fresh copy for a clean rerun.

## Data files

The generated files aren't included in the repo. Generate them locally before running validation or the scorecard. The generator writes the five synthetic CSVs to `data/` and `answer_key.csv` beside the script. Each CSV is UTF-8, comma-separated, with one header row. The 500,000 rows in `logins.csv` do not include the header. The data is entirely fictional. There are no credentials, actual account or session actions, real payout instructions, scores, or restrictions.

| File | Data rows | One row per |
| --- | ---: | --- |
| `data/accounts.csv` | 25,000 | Account |
| `data/referrals.csv` | 2,413 | Invite linked to a signup |
| `data/logins.csv` | 500,000 | Mock login attempt |
| `data/rewards.csv` | 2,824 | Qualified reward, per beneficiary and referral |
| `data/payouts.csv` | 1,180 | Mock payout request |
| `answer_key.csv` | 25,000 | Account and its fixture label; evaluation only |

## Data dictionary

- **accounts**: `account_id` is the primary key; `username` is a placeholder linked to that ID; `created_at_utc` is signup time; `home_country` is a simulated country code.
- **referrals**: `referral_id` is the primary key; `referrer_account_id` and `referee_account_id` join to `accounts.account_id`; `referral_sent_at_utc` is the invite time; `referee_signup_at_utc` matches the referee's account creation; `channel` records how the fictional invite arrived. This table does not contain unconverted invites; don't use it to calculate conversion rate.
- **logins**: `login_id` is the primary key; `account_id` joins to accounts; `login_at_utc` is when the attempt occurred; `device_id` and `ip_address` are synthetic linkage values, not identity; the IPs use a documentation-only block. `user_agent` is a simplified browser/OS label, `login_success` is `1` (success) or `0` (failure), and `auth_method` is a mock method label, not a credential.
- **rewards**: `reward_id` is the primary key; `account_id` is the beneficiary and `referral_id` joins to referrals. `reward_type` distinguishes referrer and referee bonuses. `amount_cents` and `currency` record integer USD cents. `qualified_at_utc` is the referee's third successful login within 14 days of signup. `claimed_at_utc` and `expired_at_utc` are present only when that outcome occurred. `status` is the final raw snapshot (`open`, `claimed`, `expired`). An unqualified signup has no reward rows.
- **payouts**: `payout_id` is the primary key; `account_id` joins to accounts; `requested_at_utc` is request time. `amount_cents` is integer USD cents drawn from prior claims. `destination_id` is an opaque mock token; `destination_type` is `bank_account` or `e_wallet`. `resolved_at_utc` is populated for `completed` or `failed` payouts. Otherwise final `status` is `pending`. A request is not evidence of money sent. Multiple accounts can have the same destination token.
- **answer key**: `account_id`, `scenario`, `group_id`, `role`. The labels cover planted rings, benign shared-device groups, benign event groups, and background accounts. Blank group/role means background. The answer key belongs outside `data/`: use it after designing your checks, not as an input feature.

## Use the strict cutoff

Use only facts with event times **strictly before `2026-11-01T00:00:00Z`**. The raw files deliberately include later events. Filter accounts by signup, converted referrals by referee signup, logins by login time, rewards by qualification time, and payouts by request time. For retained rewards, use claim/expiry only if their own timestamps precede the cutoff; otherwise the reward is still open. For retained payouts, a resolution at or after the cutoff (or no resolution) means pending as of the cutoff. Do not read final raw `status` directly as the historical status. Count destinations of completed payouts separately from destinations of requests.

There are 347,745 login attempts before the cutoff and 152,255 at or after it. Shared devices, signup bursts, and reused destination tokens also occur in benign records. Avoid using row order, identifiers, or answer-key labels as features. For an evaluation, keep each labeled group together in one split, keep the holdout hidden while making decisions, and report false positives separately for benign groups. This is a fixture for testing logic, not an estimate of real fraud frequency or production performance.
