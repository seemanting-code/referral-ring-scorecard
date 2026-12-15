# End-to-End Investigation

**Question:** Is this referral group worth a closer look, and what evidence would make me put it higher in the review queue?

`referral-ring-scorecard` is a separate, synthetic project. It reconstructs what a reviewer could have known at a fixed cutoff and puts four kinds of evidence side by side. The current version scores payout evidence only. It does not make fraud decisions or take action on accounts.

**Preview sequence:** `scorecard-links.html` → `scorecard-payout.html` → `scorecard-payout-highlighted.html`. First show the evidence, then add payout points, then use color to guide manual review.

## 1. Before points: set the investigation window

Start with one row per eligible referrer and their distinct, eligible **direct** invitees. Use events strictly before **2026-11-01 00:00 UTC**. An event at the cutoff is out. Check account creation, referee signup, successful login, reward qualification, claim, payout request, and payout resolution against their own dates. For an in-scope payout request, use the resolved status only if it resolved before the cutoff; otherwise it was still pending at that point.

The first practice exercise used a tiny login CSV to ask which distinct accounts used one device before a cutoff. A repeated login from the same account still counts once. That practice file is separate from the five-table dataset used for the scorecard.

## 2. `scorecard-links.html`: show the evidence, not points

| Evidence | What to check | What not to assume |
| --- | --- | --- |
| Referral activity | Count distinct direct signups and check the median time from invite to signup. | A lot of signups or fast signups are not enough to call a ring. |
| Account links | Count devices used in successful logins by at least two distinct group accounts. Compare the largest single-device invitee count where the referrer was on the device with the largest count on an invitee-only device. | One shared device could link two invitees or the referrer and eight of ten invitees. Do not combine counts across devices, count the referrer as an invitee, or treat missing device IDs as an observed zero. |
| Reward activity | Join rewards on `referral_id`. Count distinct qualifying referrals and individual pre-cutoff reward claims separately. | One qualifying referral can produce two reward rows. Two claims do not necessarily mean two referrals qualified. |
| Payout evidence | Compare request, completed, pending, and failed totals. For requests and completions separately, count shared known destinations and show the most distinct accounts on any one destination. Keep missing-destination counts visible. | One shared destination can mean two accounts or ten. A request is not proof money went out. The two maxima can refer to different destinations. |

Use all eligible direct invitees for the device share, even if some never had a successful login. Use the full eligible group (referrer plus direct invitees) for the payout share, even if some members never requested a payout. Match destinations by type and ID together; count each account once per destination. Don't display device or destination IDs or count payout links again under Account links.

**What would move a case up my queue?** One shared device may be a weak clue by itself. If ten distinct accounts completed payouts to the same destination, I would look closer even if the device column shows only one shared device. The count and share help explain why the row deserves attention; neither proves fraud.

The first `scorecard.html` showed the evidence without points. The links preview made device participation and payout concentration visible. The initial `scorecard-links.html` was missing the payout breakdown; the edit was saved and checked in `scorecard-links-v2.html`. That preview became the main `scorecard-links.html`, with the previous version kept as `scorecard-links-old.html`.
## 3. Before points: compare the payout signal with benign lookalikes

Use development data to choose the rule, not the holdout. The synthetic calibration included 415 groups: 125 planted-ring groups and 290 non-ring groups. Six of 52 benign event groups had at least two distinct accounts complete payouts to the same destination. One benign group reached 3 of 8; another reached 2 of 4 (50%). That's why the highest tiers use both a minimum account count and a minimum share.

| Threshold on the development groups | Planted-ring groups flagged | Non-ring groups flagged |
| --- | ---: | ---: |
| 4/4: at least 3 completed accounts and at least 40% | 27 of 125 | 0 of 290 |
| 3/4 or higher: keep the 3-account, 25% rule for 3/4 | 49 of 125 | 3 of 290 |
| 3/4 or higher: require 4 accounts and 25% for 3/4, leaving 4/4 unchanged | 40 of 125 | 0 of 290 |

I kept the 3-account rule for 3/4 because this is a **manual review queue**. Compared with the stricter option, it surfaced nine more planted groups at the cost of reviewing three more benign groups. The top tier alone missed 98 of 125 planted groups. Zero non-ring hits at 4/4 in development does not mean none will occur on new data.

## 4. `scorecard-payout.html`: add one payout tier

Use the first matching tier, highest first. For 3/4 and 4/4, apply both thresholds to the same completed destination. Compare percentages without first rounding. Never add request and completion points.

| Display | Rule | Why it gets this tier |
| --- | --- | --- |
| 4/4: Priority review | At least 3 distinct accounts completed payouts to one destination, covering at least 40% of the full group. | Both several accounts and a large share of the group actually paid out there. Start here, but still check the rest of the evidence. |
| 3/4: Elevated payout concentration | At least 3 distinct accounts completed payouts to one destination, covering at least 25% of the full group. | The pattern reaches a meaningful share of the group, but benign examples also reached it. Keep it in the manual queue. |
| 2/4 | At least 2 distinct accounts completed payouts to one destination. | Money went to the same destination, but a pair alone is a weaker clue, even if it makes up a large share of a small group. |
| 1/4 | At least 2 distinct accounts requested payouts to one destination. | A shared destination is visible at request time, but there isn't a shared completion signal. |
| 0/4 | At least one known destination was observed, but none met a sharing threshold. | No shared destination was observed. That does not clear the group. |
| No payout evidence | There are no eligible payout records or no known destinations. | There isn't enough information to assign points. If only some destinations are missing, score the known evidence and keep the missing counts visible. |

Quick checks: 3 of 12 completed scores 3/4; 3 of 8 also scores 3/4; 4 of 10 scores 4/4; 2 of 4 scores 2/4 even at 50%; 4 of 12 requesting with no shared completion scores 1/4.

## 5. `scorecard-payout-highlighted.html`: show where to start

Highlight only the Payout score cell: red for 4/4 and amber for 3/4, with text labels so the meaning doesn't depend on color. Lower tiers and missing evidence stay neutral. Keep the original sort by referred-signup count, then referrer ID. Referral activity, Account links, Reward activity, and Total still say `Not scored`; the 16-point total is a plan, not an implemented result.

## 6. Reproduce and check the latest preview locally

Use Windows PowerShell from the root of `referral-ring-scorecard`, with Python 3.13 in `.venv`. Put the extracted synthetic `accounts.csv`, `referrals.csv`, `logins.csv`, `rewards.csv`, and `payouts.csv` in `data/`. The builder uses the standard library, reads logins row by row, and produces standalone HTML. It does not read `answer_key.csv`; keep labels for offline validation and evaluation. Keep `data/` and the answer key out of Git.

```powershell
.\.venv\Scripts\python.exe .\validate_data.py
.\.venv\Scripts\python.exe .\build_scorecard.py `
    --data-dir .\data --output .\scorecard-payout-highlighted.html
```

- **Validate the fixture.** The local validator passed on 25,000 accounts, 2,413 referrals, 500,000 logins, 2,824 reward rows, and 1,180 payout rows. It checked counts, keys, joins, timestamps, the reward rule, balances, cutoff cases, and lookalikes. This checks the data, not detection performance.
- **Use fresh preview filenames.** If a build refuses to overwrite a preview, open the existing file or choose a fresh filename. If a change seems missing, check both that VS Code saved the edit and that you opened the new file. For a small edit, review the Copilot diff before keeping it; a pasted Python block can fail if the `if` and `elif` do not line up. Running the current script under an older preview name will not restore the earlier logic.
- **Open the HTML in Edge or Chrome.** The evidence table rendered locally, and the updated links preview was checked for `Most on one destination`. The later payout and color changes were reviewed in the diffs. For a fresh visual check, search for `Priority review` and `Elevated payout concentration`. Check that just those payout cells are colored and that the other three scores and Total still say `Not scored`. A visual check is not a detection test.

## 7. Holdout results: the payout score on unseen groups

With the tiers in section 4 frozen, the holdout was scored once. The evaluator first checked the split (71 holdout and 415 development groups) and replayed the development calibration counts (planted: 49 of 125 at 3/4 or higher and 27 of 125 at 4/4; non-ring: 3 of 290 at 3/4 or higher and 0 of 290 at 4/4). Both checks passed before any holdout group was scored. The table separates benign event, benign shared-device, and background groups so the source of each non-ring flag is visible.

| Tier | Planted ring | Benign event | Benign shared-device | Background | Non-ring total |
| --- | ---: | ---: | ---: | ---: | ---: |
| No payout evidence | 0/25 (0.0%) | 4/8 (50.0%) | 1/1 (100.0%) | 25/37 (67.6%) | 30/46 (65.2%) |
| 0/4 | 2/25 (8.0%) | 1/8 (12.5%) | 0/1 (0.0%) | 12/37 (32.4%) | 13/46 (28.3%) |
| 1/4 | 2/25 (8.0%) | 0/8 (0.0%) | 0/1 (0.0%) | 0/37 (0.0%) | 0/46 (0.0%) |
| 2/4 | 11/25 (44.0%) | 1/8 (12.5%) | 0/1 (0.0%) | 0/37 (0.0%) | 1/46 (2.2%) |
| 3/4 | 4/25 (16.0%) | 2/8 (25.0%) | 0/1 (0.0%) | 0/37 (0.0%) | 2/46 (4.3%) |
| 4/4 | 6/25 (24.0%) | 0/8 (0.0%) | 0/1 (0.0%) | 0/37 (0.0%) | 0/46 (0.0%) |

- **Review queue tradeoff.** At 3/4 or higher, the queue held 12 groups: 10 of 25 planted (40.0%) and 2 of 46 non-ring (4.3%). Both non-ring flags were benign event groups. At 4/4, it flagged 6 of 25 planted groups and no non-ring groups in this sample.
- **Blind spot.** 15 of 25 planted groups stayed below 3/4. Thirteen had fewer than 3 distinct completed accounts on one destination. The other two reached 3 accounts but covered less than 25% of the group (3 of 13 and 3 of 15). A ring that completes payouts for only a couple of accounts stays under these tiers.
- **Read these as synthetic results.** The development counts chose the thresholds; the holdout was scored once, after the rules were frozen, and was not used to adjust them. The non-ring denominators are small (8 benign event groups and 1 benign shared-device group), so one group moves these rates. Neither run measures real-world detection.

Keep the thresholds as they are: retuning on the holdout would turn the test into another calibration round. If a rule changes later, choose it on development data and score a fresh holdout. Before assigning points to referral activity, account links, or reward activity, calibrate each one against benign lookalikes the same way. The output of this workflow is a review priority with an explanation, not an account restriction or an automated decision.

### My Copilot prompt comparison

**Planned comparison (development only).** The payout-only queue missed 15 of 25 planted groups on the synthetic holdout. That raises a question: could shared-device evidence bring additional planted groups into review, and at what cost in extra benign reviews? A shared device can have ordinary explanations, such as a family tablet or a shared event device. Overlap tells us when the two signals flag the same group; groups flagged only by Account links show what it adds. Compare both the additional planted groups and the extra benign workload, including shared-device and event groups. This is a hypothesis to test on the 415 development groups, not a result. The 71 seen holdout groups stay out of this comparison.

**Original Account links comparison prompt:**

```text
Inspect the local `referral-ring-scorecard` project only. Propose a plan and paste a complete draft of a separate `compare_account_links.py` in chat for my review (Python 3.13, standard library). Read source only: no CSV rows or answer-key contents now, no creating/editing files, no terminal or Python execution (including imports), no Git, and no changes to the evaluator, docs, scorecard, or generated HTML. Keep `referral-ring-demo` untouched. Do not calculate or guess the results.

Question: On the 415 synthetic development groups, how many additional planted and non-ring groups would Account links bring into manual review beyond the frozen payout 3/4+ queue?

Split and baseline: In the draft, reuse `evaluate_holdout.py` helpers for the exact existing eligible group membership, connected-component split, payout scoring and referrer-level reporting labels. Check the source for import safety (including `build_scorecard.py`) before proposing imports; do not call either CLI/main, invoke `--holdout`, or duplicate/reimplement the split or payout rules. If import-safe reuse isn't possible, explain the blocker and stop. A later run may use the answer key only for the existing split and aggregate reporting, never for features, scores, or candidate flags. Check the split sizes (415 development, 71 holdout). The shared loader may read payout inputs as it already does; pass only development IDs to the scoring and new device feature steps. No holdout scores, device features, analysis, or tuning. Stop if development baseline parity fails: 49/125 planted and 3/290 non-ring at 3/4+, and 27/125 planted and 0/290 non-ring at 4/4. Keep the payout score unchanged.

Device evidence: Follow the login pass and Account links definition in `build_scorecard.py`. Use successful logins strictly before 2026-11-01 00:00 UTC and nonblank device IDs. Within each group, count distinct eligible accounts per device, not logins; a shared device needs at least two group accounts. Compute the largest number of eligible direct invitees on any single device with the referrer and on any single device without the referrer, separately. Do not combine devices or count the referrer as an invitee. For both shares use all distinct eligible direct invitees in that group as denominator. Keep no successful logins, only missing device IDs, and observed no qualifying device distinct; show partial missingness separately. Missing evidence is not an observed zero and does not trigger a flag.

Compare a small, fixed set of review flags, not points: A = at least 2 invitees on one device without the referrer; B = referrer plus at least 2 invitees on one device. Repeat A and B with an added requirement that the same device cover at least half the eligible invitees (inclusive, no rounding). Compare A, B, and A OR B at each setting, with A AND B overlap reported once per setting. These are exploratory candidates, not a scoring rule.

Report one aggregate table or compact set of tables with category counts and denominators: planted ring, benign event, benign shared-device, background, and all non-ring. With P = payout 3/4+ and D = each device candidate, report P, D, P intersect D, D outside P (the added groups), and P OR D (the combined queue, no double counting). Show added groups both as counts and shares of groups outside P in each category; mark zero denominators n/a. Report data gaps and flag small denominators. End with what would count as useful added coverage versus extra benign review work. No device points, total score, account action, or claims about real-world performance. No IDs or row-level labels in the output. Wait for my approval before creating or running anything.
```

## 8. Test account links on the development groups

The payout tiers left one question open: could shared-device evidence (the Account links column) add planted groups the payout queue missed, without adding benign ones? A separate comparison script checked this on the 415 development groups only. It reused the frozen split, the payout scoring, and the device evidence definition, replayed the split and development calibration checks (both passed), and compared two candidate review flags against the frozen payout 3/4+ queue (P). It assigned no points and did not touch the holdout.

Both candidates required at least 2 invitees on one device, with that device covering at least half of the group's eligible invitees: A = invitees only, without the referrer; B = the referrer plus invitees.

| Candidate | Flagged by device rule | Already in P | Added outside P | Combined queue (P OR D) | Non-ring added outside P |
| --- | ---: | ---: | ---: | ---: | ---: |
| A: invitee-only | 25/125 | 10/125 | 15/76 | 64/125 | 0/287 |
| B: referrer + invitees | 93/125 | 39/125 | 54/76 | 103/125 | 0/287 |
| A OR B | 118/125 | 49/125 | 69/76 | 118/125 | 0/287 |

Planted counts are out of the 125 development planted groups; "added outside P" is out of the 76 planted groups the payout queue missed. The non-ring added column uses the 287 non-ring groups outside the payout queue (290 total, 3 already queued). The combined queue covered 118 of 125 planted groups (94.4%), up from 49 of 125 (39.2%), with no added non-ring groups in this sample. Most of the gain came from the referrer-plus-invitees pattern (54 added); invitee-only sharing added another 15.

**The gap this run cannot answer.** None of the 11 groups labeled benign shared-device shared a device within their own referral group (0 of 11 flagged; all 11 observed no qualifying within-group device). So this run shows device evidence can add coverage, but not how much benign review work the rule would create when benign referral groups really do share devices. Before assigning any device points, build a fresh synthetic test with benign referral groups that genuinely share devices inside the group and measure the added benign review work.

Limits: a development-only group comparison on synthetic data, with exploratory candidate flags rather than a scoring rule. The payout tiers, the other scores, the Total, and the holdout stay unchanged, and nothing here measures real-world performance.

## 9. Test benign device sharing

The development comparison added no non-ring groups to review, but none of the groups labeled benign shared-device had qualifying device sharing within its own referral group. That leaves a question: when benign referral group members really do share a device, which groups would the Account links flags send to review, and which would be new to the queue?

**Candidate flags.** Check each device separately using successful logins before a fixed cutoff, known device IDs, and accounts in the referral group. Count each eligible invitee once per device. A device qualifies only if at least two distinct eligible invitees used it and they make up at least half of all distinct eligible invitees in the group, including those with no usable login evidence. Do not pool devices, round the threshold, or count the referrer as an invitee. A flags a group if a qualifying device has no qualifying referrer login. B flags it if a qualifying device has a qualifying referrer login. Different devices can trigger both flags in one group; count A OR B once.

**Test cases.** Draft a separate, deterministic test using fresh, hand-authored, in-memory synthetic groups, balanced across A only, B only, both, and neither. Give the sharing cases plausible benign reasons, such as a household tablet. Check an exact-half pass, an odd-sized group just below half, sharing split across devices, and one invitee logging in repeatedly. Also check missing device IDs, no successful logins, partial missing evidence that leaves the denominator unchanged, and failed or at/after-cutoff referrer logins that cannot turn A into B. Record and check the expected A/B flags for each case. Report any extra edge cases separately from the balanced set.

**How to read the outcomes.** Report counts and shares for A only, B only, both, neither, and D (A OR B). Mark illustrative payout-queue membership (P) by hand without running payout scoring. Report P, D, D outside P, and P OR D with denominators. D outside P shows the additional benign groups sent to review, as a share of groups not already in P. These shares describe the chosen synthetic cases, not a real-world false-positive rate or measured payout performance.

**Status: complete.** The standalone `stress_test_account_links.py` run matched the expected A/B flags for all 24 hand-authored benign fixtures. A only, B only, both, and neither each accounted for 6/24 groups (25.0%). In control N3, repeated logins from one of two eligible invitees met the half-share threshold but did not meet the two-person minimum, so neither flag fired.

| Review queue | Result |
| --- | ---: |
| P (hand-assigned illustrative payout queue) | 12/24 (50.0%) |
| D (A OR B, counted once per group) | 18/24 (75.0%) |
| D outside P (groups newly sent to review) | 9/12 outside P (75.0%) |
| P OR D (combined queue) | 21/24 (87.5%) |

**What this adds.** Section 8 added no non-ring groups to review, but none of its 11 benign shared-device groups had qualifying sharing within the referral group. These fixtures show what that comparison could not: genuine benign sharing can trigger either device flag, including when the referrer uses the device. Treat a flag as a reason to check the context, not as proof of fraud.

The balanced fixture design deliberately yields 18/24 flagged groups when the rules behave as expected. The nine added reviews depend on the hand-assigned P labels; payout scoring was not run. These are results for the chosen scenarios, not estimates of real-world false positives, review workload, or payout performance. Leave Account links points unassigned and scoring rules unchanged.

## 10. Shared-device validation: what it adds to manual review

The payout-only queue left one question open: could device links catch planted rings that payout review misses, and how much additional review work would they create? We compared the frozen payout queue (P) with P OR D, where D is A OR B under the existing device rules.

This was a fresh fictional cohort of 12 groups: 4 planted rings, 4 benign shared-device groups, and 4 ordinary benign groups. Ground-truth labels were assigned from each scenario before scoring. All 18 payout and device boundary checks passed.

| Review queue | Planted rings caught | Benign groups queued | Total review volume |
| --- | ---: | ---: | ---: |
| Payout only (P) | 2/4 | 2/8 | 4 |
| Payout plus device evidence (P OR D) | 3/4 | 4/8 | 7 |

Of the 3 groups added by device evidence outside P, 1 was a planted ring and 2 were benign shared-device groups. No ordinary benign groups were added.

**Decision.** Keep device links as supporting evidence for investigators, with no score points and no standalone review trigger. In this small cohort, adding device links recovered one ring missed by payout review but also added two legitimate shared-device groups.

These results describe only this fictional cohort. They do not estimate live false-positive rates or show whether device evidence would improve results at the same review capacity.

## 11. Next test: device evidence at fixed review capacity

**Completed experiment on one fixed fictional cohort.**

Section 10 showed me that adding device evidence caught one more planted ring while expanding the queue from four groups to seven. That comparison did not tell me whether device evidence would help me choose a better four, so I compared two four-group queues on one fixed, hand-built fictional cohort. Ground-truth labels were assigned before scoring and used only to report the selected groups.

Queue A ranked groups that met the existing payout review cutoff by payout score, then used a fixed group-ID order to break ties. Queue B used the same scores and cutoff, but put groups with device evidence first only within a payout-score tie, then used the same group-ID fallback. Device evidence did not add points, outrank a higher payout score, or make a group eligible on its own.

All six checks passed: both queues contained four unique eligible groups; a payout-score tie crossed the fourth slot; both queues selected the same mix of payout scores; the swaps had matching payout scores; reversing and fixed-seed shuffling the input left both ordered queues unchanged; and the group-ID fallback was deterministic.

| Selected groups | Queue A: payout score, then group ID | Queue B: device evidence only within payout-score ties, then group ID |
| --- | ---: | ---: |
| Planted rings | 1/4 | 2/4 |
| Benign shared-device groups | 2/4 | 2/4 |
| Ordinary benign groups | 1/4 | 0/4 |
| All benign groups | 3/8 | 2/8 |
| Review slots filled | 4/4 | 4/4 |

With the same review capacity, the tiebreaker put one more planted ring and one fewer benign group in the queue in this example. The number of benign shared-device groups did not change. Unlike section 10, this comparison did not create more reviews.

This is one worked example, not a holdout or an estimate of live performance. It does not tell me how often the tiebreaker would help on other cases. My decision remains to keep device links as supporting evidence, without score points or a standalone review trigger.
