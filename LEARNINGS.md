# Learnings

Short notes on design decisions and surprising results, newest first.

## 2026-12-15: Rechecking 11 ACI draft codes (validate-v2)

- **What changed.** History codes no longer need treatment at this visit, and the model may not code a detail the note doesn't state. It must pick the unspecified code and say why. The offered list now also includes 5 codes matching the note's own quote, because F32.A (Depression, unspecified) wasn't on the list for D2N090.
- **Result.** 11 codes in 11 charts, gpt-oss-120b, 20,516 tokens. Warnings across the 50 drafts went from 8 to 4. The rules fixed D2N169 (aura), D2N028 (constipation type) and the history codes in D2N017 and D2N148.
- **The model still infers detail when told not to.** D2N058 stays acute systolic heart failure, D2N090 stays recurrent depression even with F32.A offered, and D2N034 and D2N194 stay impingement syndrome. D2N116 got worse: it lost the right side, which the note states. D2N153 is now an active fracture code for an old injury.
- **Decision.** Leave these for human review instead of tuning the prompt against 11 charts.

## 2026-12-15: Validation pass over the ACI drafts (validate-v1)

- **What changed.** After drafting, any code that disagrees with the official list goes back to the model once, with its official description and the official codes close to it. A code only settles if the model saw its official description. Otherwise it stays as drafted and keeps its warning.
- **Result.** 39 existing drafts checked with gpt-oss-120b (not redrafted, so E/M levels are untouched): 68,450 tokens. Of 50 flagged codes, 31 were replaced, 11 confirmed and 8 left unresolved. Warnings went from 50 to 8, in 6 charts.
- **Fewer warnings isn't the same as correct codes.** Once the official description is stored, the warning disappears even if the code is wrong. The review tool therefore shows the first draft and the model's reason (`~~`). Some replacements add detail the note doesn't have, such as "without aura" in D2N169 and impingement syndrome for rotator cuff tendinopathy in D2N034, D2N116 and D2N194.
- **Prompt flaw.** The shared rules say to code only conditions treated at this visit, and the model applied that to history-only items. At least 4 of the 8 unresolved codes were refused for that reason. They were not asked again, since each chart gets one request.

## 2026-12-15: 39 of the 50 ACI draft codings have a code or description problem

- **What happened.** The ACI review tool now checks every drafted code against the full CMS FY2027 ICD-10-CM list (74,879 billable codes). Of 102 billed codes, 13 aren't in the list and 29 have a description that isn't the code's official one. Of 17 history-only codes, 1 and 7.
- **Why it matters.** Some mismatches are only wording (M19.90), but others are the wrong code: Q63.2 was drafted as renal hypoplasia and is officially ectopic kidney. An unreviewed draft can't serve as reference coding.
- **Decision.** Warn on any difference beyond case and spacing, and let the reviewer judge. Warnings don't block verifying. The full list is a separate file from the 90-code table, which is part of prompt agent-v3d and stays frozen.

## 2026-12-15: What the quote check hides, and agent-v3d

- **The quote check hides rule-breaking more than it did.** Without it, v3c would flag 3 of 12 clean charts instead of 1, and v3b 4 instead of 3. v3c's precision on `uncoded_chronic_condition` would be 33.3%, not 60.0%. The check hid no correct finding in either run.
- **agent-v3d is built and frozen, but not run.** It is v3c plus the official description of each billed ICD-10 code, looked up in code, so a chart still takes one request. The system prompt gains one sentence saying the descriptions are there. Tests pin the description table and the user prompt format, because the prompt lock only covers the system prompt.
- **Descriptions come from NLM, not our own data.** All 25 codes billed in the stress set are valid. The ACI reference drafts are less reliable: 10 codes known to the project aren't in NLM's list (for example M54.5), and some drafted descriptions belong to another condition (Q63.2 is "Ectopic kidney", drafted as "Renal hypoplasia"). Check code and description together when reviewing those drafts.

## 2026-12-15: Decision rule for the single test run (final, set before agent-v3d runs)

- **Rule.** Use agent-v3d for the single held-out test run only if, on the 30 dev charts, it meets all three:
  1. flags at least 16 of the 18 error charts,
  2. flags at most 2 of the 12 clean charts,
  3. gets at least 25 of 30 E/M levels right.

  Otherwise use agent-v3c. **This rule is final.**
- **Where v3c stands on dev:** 14 of 18 error charts flagged, 1 of 12 clean charts flagged, 26 of 30 levels right.
- **It replaces an earlier rule** (v3d at least 3 charts better on level accuracy, with no drop in flag recall). That one needed 29 of 30 levels right, though code descriptions mostly bear on diagnosis findings. Both rules were written before v3d ran on any chart, so neither was fitted to its results.

## 2026-12-15: Dev runs finished for v2, v3a, v3b; agent-v3c adds the history rule

- **All four versions now have all 30 dev charts** on qwen3.8-27b, under the frozen labels. One run per version; no test-split calls.

  | Dev, 30 charts | v2 | v3a | v3b | v3c |
  | --- | --- | --- | --- | --- |
  | E/M level accuracy | 40.0% (12) | 66.7% (20) | 80.0% (24) | 86.7% (26) |
  | Leveled too low / too high | 17 / 1 | 7 / 3 | 4 / 2 | 2 / 2 |
  | Clean charts flagged (of 12) | 10 | 7 | 3 | 1 |
  | Flag precision | 60.0% | 69.6% | 83.3% | 93.3% |
  | Flag recall | 83.3% | 88.9% | 83.3% | 77.8% |
  | Flag F1 | 69.8% | 78.0% | 83.3% | 84.8% |

- **v3c traded recall for precision.** It misses 4 of 18 error charts (syn-0012, 0046, 0050, 0060); v3b missed 3. The v3b to v3c differences are a few charts each way, and the history rule doesn't mention levels, so some of the level change may be run-to-run variation.
- **The model still breaks the history rule sometimes.** On clean charts syn-0010 and syn-0041 it reported history-only conditions, but stitched the quotes together with "...", so the grounding check discarded them. Without that check v3c would flag 3 clean charts, not 1. The grounding rate fell from 81.8% to 63.6% (7 of 11 quotes).
- **Groq now enforces 1,000 output tokens per minute on Qwen**, counted from the requested cap. Our cap of 1,024 was rejected as "request too large", and the retries used up requests. The cap is now 512 (longest real answer so far: 373), and these runs were paced with `LLM_RPM_LIMIT=3`.

## 2026-12-14: Landing page

- **A landing page at `/`, with the demo moved to `/demo`** (review) and `/demo/evaluation`. A `/demo` layout route holds the app header, so the landing page has its own nav. The old `/evaluation` link redirects.
- **Result numbers are placeholders (`XX%`) on purpose.** The held-out test set hasn't been run yet, so the landing page can't honestly show test numbers. All placeholders are in one block at the top of `routes/index.tsx` and show with a dashed underline until they're filled in. The line "held-out test set, run once" only becomes true after that run.
- **The scroll reveal starts only once JavaScript runs.** Without JS, or with reduced motion, everything is visible straight away. The page uses no images; the hero is a static HTML picture of the review screen.
- **Surprise:** TanStack's exact `activeOptions` also compares search params, so the Review tab lost its active state whenever `?chart=` was set. Fixed with `includeSearch: false`.

## 2026-12-14: Lovable frontend wired to real data

- **The Lovable design is copied into `frontend/` unchanged and then wired up**, so its markup, classes, colors and fonts stay as designed. Only placeholder values were replaced with real ones. The app is React with TanStack Start, not the Next.js `web/` app the original plan named. `web/` is still empty.
- **Data comes from one static export by default** (`frontend/demo/demo.json`, built by `margin.demo.export` from saved runs). Each chart entry has the same shape as the `/api/demo` responses, so one adapter serves both the static file and the FastAPI toggle. The toggle reaches the backend through a Vite dev proxy, so the backend needed no CORS change.
- **"Flagged" in the chart list means the agent flagged the chart**, not the gold label, so nothing from the answer key shows before it's revealed. The 3 charts whose saved reviews are stale have no status dot and appear only under "All charts".
- **Mapped design slots:** the MDM card reasons are the AMA meaning of each rating (the agent returns no reasons). "Based on N of 3 elements" counts the elements at or above the level the median sets. Notes have no visit date, so the date slot says "Synthetic record".
- **The agent-v3a run grounds every quote**, so the default export never shows the "Quote not found" badge. To see it, use the v2 run (`DEMO_RUN=...agent-v2...`, syn-0056).

## 2026-12-14: Demo UI

- **Static page served by FastAPI**, not Next.js: `web/` was still empty, and a static page needs no Node and starts with one command (`uv run python -m margin.demo`). It uses the same app and endpoints as the API (`/api/demo/*`).
- **Reviews come from a saved eval run** (`DEMO_RUN`, else the run with the most up-to-date dev reviews, currently agent-v3a). Browsing makes no model calls. The live button uses the run's own saved prompt text, so a live review matches the saved ones.
- **The answer key is a separate endpoint**, and the page never fetches it until "Reveal answer key" is pressed. The live endpoint sends only the note and claim to the model.
- **The agent gives MDM ratings but no reasons.** The page shows what each rating means under the AMA table, labelled as such. Real per-element reasons would need a prompt change (a new version, agent-v3c or later).
- **Stale saved reviews are hidden, not shown wrong.** syn-0023, syn-0034 and syn-0053 have no current review in v2 or v3a since their claims changed with the label fixes. The page says so and offers the live button.
- **Eval tab reports were regenerated with `--report-only`** (no model calls) so they use the corrected labels: v2 dev flag F1 68%, level accuracy 37% (10/27); v3a dev flag F1 78%, level accuracy 67% (18/27). v3b is left out until its dev run is complete. The held-out test column stays pending until a prompt is final.

## 2026-12-14: ACI eval-subset drafts

- **All 50 eval-subset charts drafted in one pass** with gpt-oss-120b (reasoning effort low, prompt draft-v1). There were no failures and no daily limit. That's 79,949 tokens, about 1,600 per chart, in 50 requests. All drafts are `verified: false` and committed, so the review shows up as a diff.
- **Levels skew high:** 35 × 99214, 13 × 99213, 2 × 99212. ACI encounters are long and often multi-problem, so this may be right, but check it during review.
- **The model's own stated level disagrees with the calculator in 8 charts.** In 6 of them it stated 99212 while its MDM ratings give 99213. Those are D2N017, D2N034, D2N064, D2N072, D2N099, D2N104, D2N140 and D2N194. The gold level is the calculator's.
- **Surprise: 30 quotes in 15 charts aren't verbatim.**
  - 21 are excerpts spliced with "...", where every fragment is verbatim.
  - 9 add a label ("Assessment:", "Hypothyroidism.") or merge two nearby sentences. One (D2N100) contains a "�" character.
  - None looks invented. The matching was left strict, and the review CLI shows each warning.
  - Possible later change: accept "..."-joined fragments when every fragment matches, in order.

## 2026-12-14: Prompt versions frozen once used

- **The v3 versions are renamed.** Both v3 dev runs had used the name `agent-v3` with different text. The first wording (problem rubric only) was recovered from git (`24233e7`) as **agent-v3a**, hash `0f3c05ee`, which a test checks. The later text with the data and risk rubrics is **agent-v3b** (`9269076e`). The next prompt will be **agent-v3c**. No wording changed.
- **Runs save their prompt text.** Each run's metadata stores its exact system prompt, checked against the run's fingerprint, and a resumed run sends that saved text. A run therefore keeps its wording even if the registry changes, and `--run <run key>` can resume any saved run with its own model. The three local runs were migrated (renamed to v3a/v3b, text saved), and their dev re-scores are unchanged.
- **Prompt lock.** `backend/src/margin/agent/prompt_lock.json` holds the sha256 of every version an eval run has used. A new run locks its version and refuses one whose locked text has changed, and a test fails if any locked version's text differs from the registry. A one-character edit to a shared rubric made both v3 versions fail, as intended. Tests use a temporary copy of the lock. **Rule: a used version is never edited; add a new one.**
- **Next session's commands** (stress dev only, about 58 Qwen requests):
  - `--split dev --prompt agent-v2`: 3 stale charts.
  - `--split dev --prompt agent-v3a`: 3 stale charts.
  - `--split dev --prompt agent-v3b`: 21 pending plus 1 stale.
  - agent-v3c with the history rule: 30 charts.

## 2026-12-14: Labels frozen; influenza and viral URI reclassified

- **Decision: the stress labels are now frozen.** Any further label change needs an external citation (AMA, CMS, CDC, ICD-10-CM guidelines or similar) recorded in the catalog next to the definition, and goes in its own commit with a diff showing which charts changed. Agent results alone are never a reason to change a label.
- **Influenza (J11.1) now depends on the patient.** It's acute uncomplicated by default. It counts as acute illness with systemic symptoms when the patient is in a CDC higher-risk group for flu complications: age 65 or older, or diabetes, asthma or COPD in the note.
  - The AMA reserves "systemic symptoms" for illness with a high risk of morbidity without treatment. It sends fever and body aches in an illness treated to shorten its course to minor or acute uncomplicated.
  - All three flu charts are high-risk by age: syn-0013 (70, test), syn-0015 (69, dev) and syn-0046 (82, dev). So **none changed**.
- **Viral URI (J06.9) is now self-limited or minor.** In the AMA definition, a normally self-limited problem counts as acute uncomplicated only when it isn't resolving on its expected course.
  - Two charts changed: syn-0016 (test) and syn-0034 (dev), gold 99213 to 99212.
  - syn-0021 (URI plus stable anxiety) keeps problems = low.
  - Claims moved with the gold level, so the injected errors still hold: syn-0016 is still billed one level too high (now 99213), and syn-0034 still bills the unsupported N39.0 at its gold level (now 99212).
  - Note text and the other 58 charts are unchanged. The generator still reproduces the files, and the split strata are unchanged.
- **Label versions so far:** the original labels (to `e0a68f1`); after the J30.2 fix (`970e253`, which changed syn-0023 and syn-0053); and current (which also changed syn-0016 and syn-0034). Gold levels now: 8 × 99212, 21 × 99213, 27 × 99214, 4 × 99215.
- **All saved runs re-scored with `--report-only`, no model calls.** Charts whose claim changed after the run are stale and excluded, so n varies. v3 has no test results, because no model calls were made on test.

  | Split | Run | Labels | Scored | Level acc. | Too low / high | Clean flagged | Flag P / R / F1 |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | dev | v2 | original | 30 | 43.3% | 16 / 1 | 9 of 12 | 62.5 / 83.3 / 71.4 |
  | dev | v2 | after J30.2 | 28 | 39.3% | 16 / 1 | 9 of 11 | 60.9 / 82.4 / 70.0 |
  | dev | v2 | current | 27 | 37.0% | 16 / 1 | 9 of 11 | 59.1 / 81.2 / 68.4 |
  | dev | v3 problems (`0f3c05ee`) | original | 30 | 63.3% | 7 / 4 | 7 of 12 | 68.2 / 83.3 / 75.0 |
  | dev | v3 problems | after J30.2 | 28 | 67.9% | 7 / 2 | 6 of 11 | 71.4 / 88.2 / 78.9 |
  | dev | v3 problems | current | 27 | 66.7% | 7 / 2 | 6 of 11 | 70.0 / 87.5 / 77.8 |
  | dev | v3 + data/risk (`9269076e`, partial) | original | 9 | 66.7% | 1 / 2 | 1 of 3 | 80.0 / 66.7 / 72.7 |
  | dev | v3 + data/risk | current | 8 | 75.0% | 1 / 1 | 1 of 3 | 80.0 / 80.0 / 80.0 |
  | test | v2 | original | 30 | 43.3% | 16 / 1 | 8 of 12 | 66.7 / 88.9 / 76.2 |
  | test | v2 | current | 29 | 44.8% | 15 / 1 | 8 of 12 | 65.2 / 88.2 / 75.0 |

  Stale, waiting for a rerun:
  - dev: syn-0023, syn-0034 and syn-0053 for v2 and for v3 problems; syn-0023 for v3 + data/risk.
  - test: syn-0016 for v2. This one stays stale until a test run is approved.
- **`--report-only --run <run key>`** scores any saved run, including one made with an older wording of a prompt version. Report-only no longer creates an empty run when none exists.
- **Next session, in order:**
  1. Rerun the stale dev charts for v2 (3 requests) and v3 commit 1 (3 requests).
  2. Finish commit 2's dev run (21 pending plus syn-0023, 22 requests).
  3. Add the history rule and run it on dev (30 requests).

  That's about 58 of the 100 daily requests. **Blocker for step 1:** the runner can only send a version's current text, and v3 commit 1's wording (`0f3c05ee`) now exists only in git history. It has to be made runnable first, for example by saving each run's system prompt in its metadata so a saved run can be resumed with the exact text it started with.

## 2026-12-14: Stress catalog audit and allergic rhinitis fix

- **Audit.** I checked every catalog problem definition against the 2021 AMA "number and complexity of problems addressed" definitions, using only the catalog text (complaint, HPI, assessment, plan) and each chart's encounter. No model output was used. Counts below are charts where the condition is a problem addressed at the visit.

  | Code | Catalog kind | AMA reading | Charts (dev / test) | Gold levels that would change |
  | --- | --- | --- | --- | --- |
  | J30.2 seasonal allergic rhinitis | minor | **Misclassified.** The AMA lists allergic rhinitis as an example of an acute uncomplicated illness. | 2 / 0 | 2 (99212 to 99213) |
  | J11.1 influenza (fever, myalgias, oseltamivir) | acute with systemic symptoms | **Likely misclassified.** The AMA says general systemic symptoms (fever, body aches) in an illness treated to relieve symptoms or shorten its course belong under minor or acute uncomplicated. "Acute illness with systemic symptoms" needs a high risk of morbidity without treatment. | 2 / 1 | 3 (99214 to 99213) |
  | J06.9 viral URI, supportive care | acute uncomplicated | **Debatable, leans minor.** The AMA definition says a normally self-limited problem counts as acute uncomplicated only when it isn't resolving on its expected course, and the common cold is the usual example of a minor problem. | 1 / 2 | 2 (99213 to 99212) |
  | N10 pyelonephritis | threat to life or bodily function | **Keep, borderline.** The AMA's example for acute illness with systemic symptoms is pyelonephritis, but this one has vomiting, tachycardia, low-normal BP, concern for sepsis and an ED referral, and the AMA allows the threat category when workup and treatment match that severity. | 1 / 3 | none if kept |

  All other definitions hold up:
  - Insect bite, irritant dermatitis and cerumen are minor.
  - Pharyngitis, UTI, sinusitis beyond 10 days, sprain, low back pain and bronchitis are acute uncomplicated.
  - Cellulitis with fever and tachycardia is acute with systemic symptoms.
  - Chest pain concerning for ACS, with ED transfer, is a threat to life.
  - The 8 stable chronic conditions are at goal.
  - The 4 chronic exacerbations are worsening.
  - The COPD exacerbation with hypoxemia is severe.

  Only J30.2 is fixed so far. J11.1 and J06.9 are waiting on the user's decision.
- **J30.2 fix (`970e253`).** J30.2 is now `acute_uncomplicated`, and its catalog entry quotes the AMA definition. It stays in the minor-complaint pool, so seeded sampling is unchanged. Regenerating with seed 42 changes only syn-0023 and syn-0053 (both dev): gold 99212 becomes 99213 (problems straightforward to low). Their claims move with the gold level, so each keeps its injected issue. syn-0023 is still billed one level too high (now 99214), and syn-0053 is still clean (now 99213). Note text and the other 58 charts are byte-identical, and the generator still reproduces the committed files. Gold levels are now 6 × 99212, 23 × 99213, 27 × 99214, 4 × 99215.
- **Stale results are now detected.** Saved eval results were matched to charts by note ID only, so a changed claim would have been scored with the old review and skipped on resume. Each result now stores a digest of the note text and claim, and a mismatch counts as stale: excluded from scoring and rerun on the next run.
- **Re-scored dev runs, old vs corrected labels.** New-label numbers cover the 28 charts whose claims didn't change. The 2 relabeled charts were reviewed against their old claims, so they're excluded. Level accuracy on all 30 is shown separately as an approximation; the note text is unchanged, but the agent saw the old claim.

  | Run | Labels | Charts | Level accuracy | Too low / high | Clean flagged | Flag P / R / F1 |
  | --- | --- | --- | --- | --- | --- | --- |
  | agent-v2 | old | 30 | 43.3% | 16 / 1 | 9 of 12 | 62.5 / 83.3 / 71.4% |
  | agent-v2 | new | 28 | 39.3% | 16 / 1 | 9 of 11 | 60.9 / 82.4 / 70.0% |
  | agent-v3 problems (`0f3c05ee`) | old | 30 | 63.3% | 7 / 4 | 7 of 12 | 68.2 / 83.3 / 75.0% |
  | agent-v3 problems (`0f3c05ee`) | new | 28 | 67.9% | 7 / 2 | 6 of 11 | 71.4 / 88.2 / 78.9% |
  | agent-v3 + data/risk (`9269076e`, partial) | old | 9 | 66.7% | 1 / 2 | 1 of 3 | 80.0 / 66.7 / 72.7% |
  | agent-v3 + data/risk (`9269076e`, partial) | new | 8 | 75.0% | 1 / 1 | 1 of 3 | 80.0 / 80.0 / 80.0% |

  Level accuracy on all 30 against the corrected gold: v2 36.7% (it rated both J30.2 charts 99212), v3 problems 70.0% (it rated both 99213). The label fix widens v3's lead, and 2 of v3's 4 "too high" levels were label errors.
- **Plan for the ICD-10 lookup (decided with the user).** The lookup runs in code before the model call. It fetches descriptions for the billed codes and puts them in the prompt, so each chart stays at one request under Groq's 100 requests per day.

## 2026-12-14: agent-v3, MDM rubrics (dev only)

- **Prompt versions live side by side.** They're in `margin.agent.prompt.PROMPTS`, and a test pins the sha256 of each released prompt. The eval run key includes an 8-character hash of the prompt text, so rewording a version starts a new run instead of resuming the old one, and older runs stay addressable by run key. `python -m margin.evals.compare` compares two runs chart by chart and lists the charts that got worse. The default prompt is still agent-v2 until v3 proves itself.
- **Commit 1: problem complexity rubric** (agent-v3 `0f3c05ee`, all 30 dev charts, compared with agent-v2):

  | Metric | agent-v2 | agent-v3 |
  | --- | --- | --- |
  | E/M level accuracy | 43.3% | 63.3% |
  | Leveled too low / too high | 16 / 1 | 7 / 4 |
  | Clean charts flagged | 9 of 12 | 7 of 12 |
  | Flag precision / recall | 62.5 / 83.3% | 68.2 / 83.3% |

  The rubric fixed 9 under-leveled charts. 12 charts got worse in some way, mostly new `uncoded_chronic_condition` false positives on history-only conditions (13 vs 9). The rubric's emphasis on stable chronic illnesses seems to make the model treat past history as addressed problems. The history rule (next) targets this.
- **Possible gold label issue: allergic rhinitis.** The stress catalog classes J30.2 (seasonal allergic rhinitis) as a minor problem, so its gold problems rating is straightforward. The AMA definition of an acute uncomplicated illness gives allergic rhinitis as an example, which would make it low. Two of v3's three new too-high levels are these charts (syn-0023 and syn-0053, both dev; they're the only J30.2 charts). Raised with the user. Labels are unchanged.
- **Commit 2: data and risk rubrics** (agent-v3 `9269076e`). Only **9 of 30** dev charts finished, so there's no result yet. On those 9: level accuracy was 66.7% (v2 22.2%, v3 commit 1 77.8%), and clean charts flagged were 1 of 3. Too few charts to read anything into. The run resumes with the same command.
- **Surprise: the binding Groq limit is requests per day, not tokens.** qwen3.8-27b on the free tier allows **100 requests per day**, and we hit it at about 138K of the 200K daily tokens. Each dev run is 30 requests, so at most 3 runs a day, fewer if anything else runs. Our daily-limit detection caught the 429 on requests per day and stopped cleanly. Retries and invalid-JSON failures also count against the 100.

## 2026-12-14: Full stress baseline and dev/test split

- **Split.** The 60 stress charts are split 30/30 into dev and a held-out test set (`data/stress/split.json`, seed 20261214). The split is stratified by error type, with clean charts as their own stratum: each half has 12 clean charts and 3–4 of each error type. Prompt work looks at dev only, including its error analysis. Test is only for reporting. `--split` reuses the saved full run, so reporting on either half costs no tokens.
- **Baseline: qwen/qwen3.8-27b, agent-v2, all 60 charts scored.**

  | | All 60 | Dev 30 | Test 30 |
  | --- | --- | --- | --- |
  | Flag precision / recall / F1 | 64.6 / 86.1 / 73.8% | 62.5 / 83.3 / 71.4% | 66.7 / 88.9 / 76.2% |
  | False flag rate (clean) | 17/24 (70.8%) | 9/12 (75.0%) | 8/12 (66.7%) |
  | E/M level accuracy | 26/60 (43.3%) | 13/30 (43.3%) | 13/30 (43.3%) |
  | ICD-10 precision / recall | 68.5 / 83.5% | 67.2 / 87.2% | 70.0 / 79.5% |
  | Grounding | 92.3% | 92.3% | 92.3% |
  | Tokens per chart | 1,230 | 1,220 | 1,241 |
  | Latency p50 / p95 | 0.9 / 1.6 s | 0.9 / 1.4 s | 1.0 / 1.8 s |
  | Cost per chart | $0.0016 | $0.0015 | $0.0016 |

  Per-type recall and precision on all 60:

  | Error type | Recall | Precision |
  | --- | --- | --- |
  | em_level_too_high | 100% | 25% |
  | em_level_too_low | 29% | 50% |
  | unsupported_diagnosis | 86% | 33% |
  | uncoded_chronic_condition | 71% | 24% |
  | missing_required_element | 0% | 0% |

- **What drives the errors (dev only):**
  - **Systematic under-leveling.** 16 of the 17 level errors are too low, with the problems element underrated in 15 of them. Each one becomes a derived `em_level_too_high` finding on a correctly billed claim. That's 11 of 24 false positives, and the main reason 75% of clean charts get flagged. It also explains `em_level_too_low` recall of 29%: the agent rarely thinks a chart deserves more.
  - **History-only conditions flagged as uncoded.** This accounts for 9 false positives: hyperlipidemia, GERD, anxiety, and diabetes on the problem or medication list with no assessment or plan. Our labeling rule (MEAT) says these must not be coded.
  - **Code meanings misread.** S50.861A (insect bite of forearm) was read as a cut or contusion twice, and N39.0 (UTI) was "corrected" to N30.0.
  - **`missing_required_element` is never caught (0 of 7).** The agent doesn't notice a billed condition whose note mentions it only in history.
- **Surprise: Groq JSON mode can fail outright.** Qwen sometimes produces invalid JSON, and Groq answers with a 400 "Failed to generate JSON" (2 of about 62 calls). The SDK error used to escape and crash the run. Now it's wrapped in `LLMError`, recorded as a failed chart, and retried on the next run.
- **Decision: no prompt changes yet.** The user wants the full baseline first. The first fixes to try, on dev, are under-leveling of problems and the MEAT rule for history-only conditions.

## 2026-12-14: Eval harness

- **Matching rules.** A finding counts only if it isn't ungrounded. It matches a gold issue when the types agree and, for code issues, the codes agree. Level issues match on type alone. A finding with the right code but the wrong type counts as both a false positive and a miss, and the error analysis labels it "type confusion" so the pattern stands out.
- **Usage comes from the call log, not the review.** Every eval call is tagged `eval:<run_uid>:<note_id>`, and tokens and latency are summed per chart from `results/llm_calls.jsonl`. Retries are counted too, so the cost reflects what was actually billed.
- **Resumable by run key** (dataset, subset, model, prompt version). The limit isn't part of the key, so `--limit 5` followed by `--limit 20` only reviews the 15 new charts. A prompt version bump starts a new run automatically.
- **Eval reports are gitignored** (`evals/results/`), per the rule that eval outputs stay out of git. Baselines are recorded here instead.
- **Baseline, stress set, first 5 charts only (qwen/qwen3.8-27b, agent-v2, 2026-12-14).** These checked the harness, so they're far too few to trust.

  | Metric | Value |
  | --- | --- |
  | Flag precision / recall / F1 | 33% / 50% / 40% |
  | False flag rate | 2 of 3 clean charts |
  | E/M accuracy | 4/5 |
  | ICD-10 precision / recall | 62.5% / 83.3% |
  | Grounding | 1/1 quoted findings |
  | Tokens per chart | about 1,190 (1,009 in, 184 out) |
  | Latency p50 / p95 | 1.2 s / 2.7 s |
  | Cost | about $0.0015 per chart ($1.54 per 1,000) |

  The errors already show patterns:
  - **Unspecified code read as unsupported.** On syn-0004 the agent flagged J45.901 as unsupported because the note says "mild-moderate", treating a specificity nitpick as an unsupported diagnosis.
  - **Under-leveling.** On syn-0005 the agent rated problems straightforward (gold: moderate), so it leveled the chart 99212 and then called the correctly billed 99214 too high.
  - **Code from a negative finding.** Also on syn-0005, it suggested Z91.19 from "No known drug allergies".
  - **Missed missing element.** syn-0001's missing-element issue (GERD, K21.9) was missed.

  The next step is a larger stress run before any prompt changes. The ACI subset waits for drafting, verification, and the user's go-ahead.

## 2026-12-10: Review agent

- **One leveling rule everywhere.** The agent rates MDM elements and `margin.data.mdm` computes the level, just as for the gold labels. The MDM and ICD-10 rule text lives in `margin/coding_rules.py` and is shared by the drafting and agent prompts (the draft prompt text didn't change; I verified it byte for byte). Level findings are reconciled with the calculator: one that contradicts it is dropped, and a missing one is derived.
- **Deterministic guards on the model's output.**
  - A finding with an evidence quote that isn't in the note is `ungrounded` and can't flag a chart.
  - An undocumented diagnosis and a calculator-confirmed level finding need no quote (`not_applicable`).
  - Code findings must fit the claim: an unsupported or missing-element code must be billed, and an uncoded condition must not be.
- **Kept raw output.** Each review stores `model_output`, and `build_review()` is pure, so rule changes can be re-checked on saved runs without spending tokens. That's how the fixes below were checked.
- **Qwen (`qwen/qwen3.8-27b`) on Groq returns plain JSON with no reasoning tokens in JSON mode,** so no special parameters were needed. The prompt asks for compact output (short keys, 15-word explanations and quotes). The real run used about 1,240 tokens per chart: about 980 in and 230–285 out.
- **First real run (3 stress charts, agent-v1):** all three E/M levels were correct. One of two injected issues was caught with the right type. There were 3 false-positive findings:
  1. A code-knowledge error: Qwen read S50.861A (insect bite) as a contusion.
  2. A history-only, unbilled condition reported as `uncoded_chronic_condition`, even though the model's own explanation said it wasn't managed.
  3. `missing_required_element` for a code that wasn't billed.

  The correct level finding was also marked ungrounded because the model left its quote empty. Fixes:
  - #3 and the empty level quote are now handled by deterministic rules (verified offline on the saved outputs).
  - #2 is addressed by a prompt change (agent-v2), not yet measured.
  - #1 needs either a stronger model or code descriptions in the prompt. **Code-knowledge errors look like the main precision risk for small models,** and the evals should measure them separately.

## 2026-12-10: Running on Groq's free plan

- **Separate models per role.** `DRAFT_MODEL` (reference drafting) and `AGENT_MODEL` (review agent and evals) both fall back to `LLM_MODEL`, and `--model` overrides either. Keeping them separate means the agent being evaluated doesn't have to be the model that drafted the gold labels. That reduces self-agreement bias, and on Groq, where limits are per model, it also doubles the daily budget.
- **We throttle client-side and our own retries are the only ones.** A sliding 60-second window estimates each call (prompt characters ÷ 3.5, plus a running average of recent output size) and waits to stay under 90% of TPM/RPM, then corrects the reservation to actual usage. The SDKs' built-in retries are off (`max_retries=0`), so they can't silently retry around our throttle. A 429 waits for `retry-after` (or Groq's "try again in" hint). A daily limit, detected from "per day (TPD/RPD)" in the message or a reset over 2 minutes away, raises `DailyLimitError`, and the draft run stops cleanly so it can be resumed.
- **Measured cost:** one ACI chart with gpt-oss-120b at low effort used 1,828–1,935 tokens (1,332 in, 496–603 out, of which 191–367 were reasoning tokens). That's about 100 charts/day on the free plan. Token usage is logged per call so the evals can report tokens and cost per chart.
- **Surprises:**
  - Groq no longer serves `llama-3.3-70b-versatile`, which was our original default.
  - The current openai and anthropic SDKs use `httpx2`, not `httpx`, so tests build SDK errors with `httpx2`.
  - gpt-oss copies "x-ray" as "x‑ray", with a non-breaking hyphen (U+2011). That made correct quotes look fabricated, so the quote check now folds typographic dashes, quotes, and spaces.
  - Windows consoles default to cp1252 and crashed while printing that same character, so the CLIs now write UTF-8.
- **Eval subset:** 50 charts drawn once with a fixed seed and frozen in `data/aci/eval_subset.json`, so the subset never shifts. It spans all five splits and all three ACI subsets. Its clean/issue mix only approximates 40/60, because issues are assigned across all 207 charts.

## 2026-12-10: Two datasets: ACI-Bench (headline) and stress (coverage)

- **Decision: ACI-Bench is the headline benchmark for realism. The stress set is for coverage of error types.** Expert-written notes are long, messy, and varied in ways our templates aren't, so headline numbers come from `--dataset aci`. The template-generated stress set (`data/stress/`) has known-by-construction labels and balanced error types, so it's where we check that each error type is caught. Both datasets share one schema (`margin.data.schema`), and `margin.data.datasets.load_dataset(name)` loads either. The evals will take `--dataset aci|stress`.
- **ACI-Bench passes the no-real-patient-data rule.** It's CC BY 4.0. The paper says the encounters were role-played or written by annotators for demonstrations, with imaginary EHR details. We pin the source commit and keep the encounter IDs (`D2N001`–`D2N207`) as note IDs.
- **The gold label for ACI-Bench is an LLM draft plus human review.** The LLM rates the MDM elements, and our MDM calculator derives the level, so the leveling rules match the stress set. The LLM's own stated level is kept only for comparison. Every supporting quote is checked against the note automatically (whitespace- and case-insensitive). The original draft is saved next to the reviewed coding, so we can measure how often the LLM agrees with human review.
- **Errors go into the claim only, never the note.** Some issue types need certain notes: an uncoded chronic condition needs a chronic code and at least 2 codes, and a missing element needs a history-only condition. So the scarcest issue types pick notes first, and any slot no note can fill is reported as a shortfall. Unsupported-diagnosis codes are picked only when none of their keywords (condition or drug names) appear anywhere in the note.
- **Known simplification:** every ACI note is treated as an established-patient office visit (99212-99215) leveled by MDM. Some ACI encounters read like new-patient or specialty consults, and the review step is where to catch notes that don't fit.
- **Surprise:** the current Anthropic SDK (2.x) no longer accepts `temperature` on `messages.create`, so the provider sends only parameters every backend supports. Reproducibility comes from saving drafts, not from sampling settings. Groq is called through the OpenAI SDK at its OpenAI-compatible endpoint, so two SDKs cover three providers.

## 2026-12-10: Synthetic data generator

- **Templates, not an LLM.** Notes are assembled from a hand-written catalog, so every gold label is correct by construction and the dataset is reproducible from a seed. The tradeoff is repetitive phrasing a model could pattern-match. A later LLM paraphrase pass could add variety, as long as it's checked to preserve the labels.
- **E/M leveling uses MDM only** (2021 AMA office visit rules, simplified). Time-based leveling is out of scope. All visits are established patients (99212-99215). By the strict table, one acute uncomplicated problem plus one stable chronic problem is still "low" problem complexity.
- **Distractor history.** Clean notes also list PMH conditions and meds that are not addressed. That way "condition in PMH" doesn't give away the missing-element issue. Our rule: a medication-list mention alone doesn't support billing a code. The note needs an assessment or plan (MEAT).
- **Labels live in a separate file** (`labels.jsonl`) so the gold answer can't leak into the agent's input.
- **Surprise:** I16.0 (hypertensive urgency) must be coded together with the underlying hypertension code. The one-code-per-problem catalog can't model that, so it was replaced with acute pyelonephritis. Paired-code ("code also") rules are a good future eval case.
- **Level skew:** the seed-42 set has gold levels of 8 × 99212, 21 × 99213, 27 × 99214, 4 × 99215. Upcoding can't start from 99215, and uncoded-chronic notes always add a comorbidity, so the mix leans toward 99214. Evals should report accuracy per level, not just overall.

## 2026-12-10: Granular commits

- Switched from one commit per feature to one commit per unit of work (file, function, test, fix, config, prompt tweak). History becomes easier to bisect and review, and each prompt change can be traced to the eval results it produced.

## 2026-12-10: Project setup

- Backend uses a `src/` layout (`backend/src/margin/`) so tests import the installed package, not files that happen to be on the path.
- All LLM calls go through `margin/llm/provider.py`, selected by `LLM_PROVIDER`. That lets us compare Groq, OpenAI, and Anthropic on the same evals without touching app code.
- Eval outputs go in `results/` and are gitignored, so big generated files never end up in the repo.
