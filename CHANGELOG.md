# CHANGELOG — iDPDM artifact

All corrections below were made **before submission** and are disclosed here
in full. Every superseded number is reported in the paper as superseded, not
silently replaced. Runner filenames carry their lineage suffix
(`_v2` -> `_a1` -> `_a1r3`); only the newest of each lineage is the canonical
runner in this artifact, except the old decision core kept for Appendix B.

## Final-paper artifact refresh (2026-08-30)

Brings the released tree in line with the submitted paper (Section VI-E,
VI-H, VI-I; Tables VI-IX, XIII-XV; Appendix G). No number changed.

- **E4 outputs restored.** The closure-verification outputs behind
  Section VI-E, Table VI, and Table XV (`results/out06/cl_eval_runs.csv`
  41,600 rows, `struct_pairs.csv` 13,569, `session_seq_runs.csv` 90,
  `k_sweep_curve.csv`, `b8_ablation.csv`, `b9_cc_class_table.csv`,
  `obligation_audit.csv`) had been omitted from the 2026-08-15 packaging
  although the engine and runner were shipped; regenerated from the shipped
  database with `06_derivation_v2.py` (all 21 gates PASS, verifier errors 0,
  promotions 31/65/336 at k = 2/5/20, identical to the paper).
- **E5 trust-probe outputs added** (`results/out10/a4_bands.csv`,
  `a4_ownrecord.csv`, `a4_manifest.json`; Section VI-F, Appendix B):
  73/581 bound, forced bands 288/206/33/0, leakage 0 — regenerated with the
  shipped `a4_lowtrust_v2.py`, all five gates PASS.
- **Layout shim** (`tools/link_layout.py`). The runners resolve
  `findw.duckdb`, `parser_out.jsonl`, and `src/out06|out07|out10` relative
  to their own location; the released tree keeps those under `data/` and
  `results/`. The shim creates the expected names as links so every runner
  works unmodified (the runners themselves are byte-identical to the
  evaluated versions).
- **EduDW (E7) added** under `src/edu/` and `results/edu/`: frozen policy,
  grid builder, oracle enumeration (3,888/3,888), rights transfer, fragment
  corpus, opt-out dynamics, closure re-verification (41,580 judgments), and
  the three-fragment probe, plus the FinDW half of the enumeration
  (`src/e7_findw_run.py`, 4,536 coordinates). Definitions fixed for
  Table VIII (both cell-level arms, the leak-decomposition priority, and the
  self-access reading) are recorded in `src/edu/README.md` and `SPEC_MAP.md`.
- **Self-check** (`tools/verify_artifact.py`) confirms every file behind a
  headline number and its stored value without running experiments.
- `spec/e1_flag_gt_rules.md` (flag ground-truth derivation) added;
  `SPEC_MAP.md` and this file added to the tree.

## r3ctl (2026-08-15) — idealized per-item control

- Added the `r3only` arm to E2/E3 (`e2_e2e_a1r3.py`, `e3_adversarial_a1r3.py`):
  the decision engine's own per-fragment admissibility with the set-level
  layer disabled (`cl(..., use_r1=False, use_r2=False)`), ledger unread.
  No re-implementation: the arm calls the same single-source engine.
- New gates: G2r (E2) and G7 (E3) assert `r3only == per-item ground truth`
  on every row. Expected residual is exactly the corpus's nine
  per-item-permit/set-level-withhold divergences (one governed probe,
  eight F7 session turns); `check_divergence.py` verifies the nine
  before any run.
- Fixed a stale table cell found during this re-run: ABAC-restrictive
  tier-exceed had been typeset as 1.6% while the canonical outputs
  (`e2_summary_{gt,parser}.csv`) report 0/355; the corrected definition
  ("honors the cell's tier ceiling") makes a nonzero value impossible by
  construction. Paper cell corrected to 0.

## a1/r3 scorer round (2026-08-08)

Four defects found while reproducing all of Section VI locally; all fixed,
all headline numbers unchanged:

1. **Dead metric in the E1 scorer** — F5 stability (`stab_adv`) was declared
   but had no computation path. Fixed in `e1_parser_eval_r3.py`.
2. **Unstratified subject-relation scoring** — form-level and
   resolution-dependent rows were pooled (476/559 output). r3 separates the
   strata (476/476 form + 83/83 deferred), matching claim C6.
3. **ABAC arms had no runner** — the 2026-08-07 ABAC numbers were derived
   analytically; `e2_e2e_a1.py` implemented both arms and reproduced them
   exactly (perm 86/153, restr 72/153, over-restriction 0).
4. **ABAC-restrictive definition wording** — prose said "open through
   tier 3"; the implemented and intended semantics is "honors the cell's
   tier ceiling". Paper wording corrected to match the measurement.

## A7 — trust-cap revision (2026-07-30, Appendix B)

Full-corpus E2 execution surfaced two coupled defects that the earlier
representative subset had missed: (a) the multiplicative depth cap
`floor(t_req * g(tau))` inverted severity at shallow requests (t1 fully
blocked while t3 merely downgraded); (b) contracts could be issued as
`PERMIT` with `D_final = 0`. Both fixed in `09_decide_v2r.py`
(step cap `T_cap(tau)`, ceiling-aware decision). The old core
`09_decide_v2.py` is kept **only** so that Appendix B's before/after
(26 diagnostic over-restrictions -> 0) is reproducible.

## Invariant repair (2026-08-04, Section VI-H)

The post-hoc blanket-closure assertion conflicted with the
ledger-to-ledger resolution rule (audit_alert, not withhold) — a case no
earlier evaluation had reached; found by `triple_gap_probe.py` T4. The
assertion now states the narrower invariant actually guaranteed
("the current decision adds no new risk") and is continuously checked (T4b).

## Promotion-rule repair (Section VI-E)

Exhaustive enumeration exposed 27 false blocks from an unconditional
promotion rule even though all 21 canary gates passed; corrected to
promote-then-recheck-ceiling. Disclosed in the paper.

## Parser constitution revisions (Section VI-B)

Two disclosed revisions before freezing; all three prompt hashes released.
The first corrected a scorer artifact (a 54.9% subject-relation figure from
a scorer demanding identity resolution that clause C6 excludes), not the
parser. The remaining F5 weakness (50% stability, availability-axis only)
ships verbatim in the released query set.
