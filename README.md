# Referral Ring Scorecard

Built by Karen See. This is my step-by-step walkthrough of a simulated referral-ring investigation. All data is synthetic.

I investigated how referral activity, account links, rewards, and payouts can help an investigator decide which groups to review first. I used payout evidence to prioritize manual review because completed payouts to the same destination show a concrete financial link; a payout request alone does not mean money was sent. The score sets review priority, not a finding of fraud.

A shared device gives me useful context for looking at accounts together, but it does not prove coordination. A household may have a perfectly legitimate reason to share a device.

In section 10, using device evidence put one more planted ring and two more benign shared-device groups in the queue, increasing it from four reviews to seven. That led me to test whether the signal helped with only four review slots. In section 11's separate fictional test, using device evidence only to break payout-score ties selected two planted rings instead of one, with the same number of benign shared-device groups and no increase in reviews.

I tested the tiebreaker, but I did not adopt it. Device links remain supporting evidence, with no score points or standalone review trigger. These fictional tests do not establish live performance.

[Read the end-to-end investigation walkthrough](docs/end-to-end-investigation.md)

The generated files aren't included in the repo. Generate them locally before running validation or the scorecard. The generator writes the five synthetic CSVs to `data/` and `answer_key.csv` beside the script. Each CSV is UTF-8, comma-separated, with one header row. The 500,000 rows in `logins.csv` do not include the header. The data is entirely fictional. There are no credentials, actual account or session actions, real payout instructions, scores, or restrictions.

| File | Data rows | One row per |
| --- | ---: | --- |
| `data/accounts.csv` | 25,000 | Account |
| `data/referrals.csv` | 2,413 | Invite linked to a signup |
| `data/logins.csv` | 500,000 | Mock login attempt |
| `data/rewards.csv` | 2,824 | Qualified reward, per beneficiary and referral |
| `data/payouts.csv` | 1,180 | Mock payout request |
| `answer_key.csv` | 25,000 | Account and its fixture label; evaluation only |

## End-to-end investigation

This synthetic scorecard shows what I would review before assigning points: referral timing, shared devices, reward activity, and whether payouts went to the same destination. One shared device is a clue; ten distinct accounts completing payouts to the same destination would move the group up my manual review queue. Payout is the only category scored so far.

[Read the End-to-End Investigation walkthrough](docs/end-to-end-investigation.md).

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

## Generate and validate on Windows

1. In PowerShell, open the project root—the folder containing `generate_data.py`.
2. Run `python generate_data.py`. If you use the Windows Python launcher, run `py -3.13 generate_data.py` instead. The generator writes the five synthetic CSVs to `data/` and `answer_key.csv` beside the script. It refuses to overwrite existing fixtures, so use a fresh copy of the project if you need a clean rerun rather than deleting your files.
3. Run `python validate_data.py`. If you use the Windows Python launcher, run `py -3.13 validate_data.py` instead.

The generator uses only the standard library; no package installs, internet access, or account sign-in are needed. Its fixed seed reproduces a run in the same Python release series. It prints the SHA-256 checksum for `data/logins.csv`; it does not create `SHA256SUMS.txt`.
