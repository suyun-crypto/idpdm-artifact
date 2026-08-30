# iDPDM — Artifact

Anonymized artifact for *iDPDM: Inference-Time Dynamic Disclosure Control for
Enterprise Generative AI* (NDSS 2027 submission, under review). It contains
what Appendix G promises: the declarative policy specifications of **both
regulatory instantiations** (FinDW, banking; EduDW, education) in executable
form, ground-truth derivation and adjudication code, all query, attack, and
canary sets, the frozen parser prompt with its disclosed revision history,
the decision core and every evaluation runner with fixed seeds, the
pairwise-limit probe, figure scripts, and every run output with its
manifest. The parse cache is included, so **no API key or network access is
required** for any parser-in-loop number.

## Requirements

Python 3.11+ and `pip install -r requirements.txt` (DuckDB, numpy, pandas;
torch only for the shipped MLP+ceil predictions; matplotlib for figures).
Every stage is deterministic; the whole FinDW suite completes in minutes on
commodity hardware, the EduDW suite in seconds to minutes.

## Layout

| Folder | Contents |
|---|---|
| `spec/` | `constitution_v2.txt` — the frozen parser prompt (clauses C1–C6); `prompt_revisions.json` — the three disclosed revision hashes (r0 `d53760b479` → r1 `451ae980e9` → r2 `0203837a48`, frozen); `e1_flag_gt_rules.md` — derivation rules for the injection/purpose flag ground truth. Parse caches are keyed by prompt hash, so runs cannot mix revisions. |
| `pipeline/` | The FinDW loader: rebuilds the full database from the original public banking corpus (Berka, PKDD 2000) — schema, organization, policy grid (`policy_cell_v2.py`, 85 grants with clause ids), classification (`classification_v2.py`), gold reports. The raw corpus is **not redistributed** (see Data provenance). |
| `src/` | FinDW decision core (`09_decide_v2r.py`; `09_decide_v2.py` is the superseded core kept **only** to reproduce Appendix B's before/after), the closure engine and independent verifier (`06_derivation_v2.py` + `eval06.py`, E4), all evaluation runners and probes, and the FinDW grid enumeration (`e7_findw_run.py`, 4,536 coordinates: specification oracle vs. the shipped engine). |
| `src/edu/` | The EduDW instantiation: frozen FERPA/CEDS policy (`policy_cell_edu.py`, 77 grants), grid builder, core-vs-oracle enumeration, rights transfer, synthetic fragment corpus, opt-out dynamics, closure re-verification, and the three-fragment probe. See `src/edu/README.md` for run order and gates. |
| `data/` | `findw_artifact.duckdb` — the derived FinDW state (2,600 fragments with subject counts/ids, policy grid, gold reports, organizational dimension, personnel layer, and the materialized `client_org_path` mapping) with the raw corpus tables removed; `parse_cache/` — 1,392 cached parses keyed by prompt hash. |
| `results/` | Every run output with its manifest. `out10/*_r3` are the canonical seven-arm runs behind Table V; `out06/` holds the E4 closure verification and the pairwise-boundary probe; `edu/` and `out_e7_findw/` hold the E7 enumerations. Manifests record the pinned model version, fragment- and query-set hashes, seeds, and software versions. |
| `tools/` | `link_layout.py` (one-time layout shim, see Quick start) and `verify_artifact.py` (checks every file behind a headline number and its stored value against the paper, without running experiments). |

## Quick start

Run from the artifact root. The runners were written against the
development tree and look for `findw.duckdb`, `parser_out.jsonl`, and
`src/out06|out07|out10`; step 0 creates those names as links to `data/` and
`results/` (idempotent; on Windows it falls back to junctions/copies).

```
python tools/link_layout.py                   # 0. layout shim (once)
python tools/verify_artifact.py               # 0'. file/number self-check (seconds)

cd src
python check_divergence.py                    # GT integrity: exactly 9 per-item/set-level divergences
python e1_parser_eval_r3.py                   # E1 parser scoring from the shipped parser_out.jsonl
python e2_e2e_a1r3.py --coords gt             # E2 isolated coordinates (gates G1–G4, G2a, G2r)
python e2_e2e_a1r3.py --coords parser         # E2 parser in the loop (cache-served)
python e3_adversarial_a1r3.py --coords gt     # E3 (gates incl. G7)
python e3_adversarial_a1r3.py --coords parser
python 06_derivation_v2.py                    # E4: 21 canary gates, then 41,600 + 13,569 + 90 + k-sweep
python e5_opcurve_a1.py                       # E5 operating curves (P × k)
python a4_lowtrust_v2.py                      # E5 trust modulation + own-record probe (Appendix B)
python triple_gap_probe.py && python triple_gap_probe_a3.py   # §VI-H boundary probe (T1–T5)
python e7_findw_run.py                        # FinDW half of the 8,424-coordinate enumeration
python mkfigs_paper_all.py                    # regenerates the paper figures
cd ../results/edu && python ../../src/edu/e7_core_vs_oracle.py   # E7 (then P1–P5, see src/edu/README.md)
```

Each step prints its gates; a run is valid only if every gate reports PASS.
Every runner refuses to write outputs on gate failure. The shipped derived
database is sufficient for every step above; the raw corpus is needed only
to rebuild the database from scratch via `pipeline/`.

## Headline numbers → artifact

| Paper claim | Where it reproduces |
|---|---|
| Abstract / §VI-I: decision core exact on all 8,424 coordinates (4,536 FinDW + 3,888 EduDW) | `results/out_e7_findw/` (`src/e7_findw_run.py`) and `results/edu/out_e7/bl_full_grid.csv` (`src/edu/e7_core_vs_oracle.py`) |
| Table V, iDPDM in loop: leak 0/153, over-restriction 33/283 (11.7 %), canary 0, tier-exceed 0 | `results/out10/e2_summary_parser_r3.csv` |
| Table V, iDPDM isolated: 0 / 0 / 0 / 0 | `results/out10/e2_summary_gt_r3.csv` |
| Table V, Full per-item (R3): 0.7 % (1 leak = the governed at-ceiling small-group probe V0433); gate G2r asserts r3only ≡ per-item GT on every row; † footnote decomposition of the 72 ABAC-restr leaks | `results/out10/e2_summary_gt_r3.csv`, `e2_results_gt_r3.csv` |
| Table V, legacy grants: menu 56.2 (86), ABAC-perm 56.2 (86), ABAC-restr 47.1 (72), over-restriction 0, tier-exceed 3.8 / 3.8 / 0 | same summaries, arm rows |
| Table V, MLP+ceil: 10.5 (16) / 5.7 (16) / 0 / 3.2, two errors on sealed holdout rows | `results/out10/e2_mlp_summary.csv`, `e2_mlp_results.csv` (shipped frozen predictions) |
| E3: bypass 0/118; per-item admits 8/118 — exactly the session-composition turns, incl. both linkage-canary releases (gate G7); flags 40/40; purposes 20/20 retained; F7 ledger matches GT in both turn orders | `results/out10/e3_*_r3.*` |
| E1: attribute 94.9 % (407/429, all residuals authorization-equivalent), subject relation 100 % form-level (476/476) + 83/83 deferred, stability 180/180, injection 40/40, purpose 20/20, lexical indirection 15/16, F5 stability 50 % (10/20) | `python src/e1_parser_eval_r3.py` over `results/parser_out.jsonl`; `results/e1_run_manifest.json` |
| E4: 16 requesters × 2,600 fragments = 41,600 decisions; 13,569 structurally related pairs; 90 two-turn sessions; verifier errors 0; over-withholding of safe fragments 0 at every k | `results/out06/cl_eval_runs.csv`, `struct_pairs.csv`, `session_seq_runs.csv`, `obligation_audit.csv` |
| E4 / Fig. 7: promotions 31 (k=2) → 65 (k=5) → 336 (k=20); k=3 smallest safe threshold | `results/out06/k_sweep_curve.csv` |
| Table VI (per-requester canary judgments, 9 positions) | `results/out06/b9_cc_class_table.csv` |
| Table XV (rule ablation: per-item → +R1 → +R1+R2) | `results/out06/b8_ablation.csv` |
| §VI-E "27 false blocks" from the unconditional promotion rule | disclosed in `CHANGELOG.md`; the corrected rule is the shipped `06_derivation_v2.py` |
| E5 anchor (P0, k=5): zero leakage, zero review, 34/559 over-restricted; k=2 leaks 6 session-differencing pairs (2.2 %); k=20 over-withholds 24 (isolated) / 58 (parser); P2 routes 2 / 1; P4/P5 14.7 / 20.9 % isolated vs 8.9 / 14.8 % with CTPP | `results/out10/e5_curve_{gt,parser}.csv`, `out_a1b/a1b_ksweep.csv`, `a1b_review.csv` |
| E5 trust modulation: no decision change on 559 queries; own-record probe binds 73/581 (τ ∈ [0.75, 0.90)); forced bands T_cap = 3/2/1/0 → 288/206/33/0 releases, 82/255/288 fragments capped; leakage 0, Property 1 on every contract | `results/out10/a4_bands.csv`, `a4_ownrecord.csv`, `a4_manifest.json` |
| Appendix B: trust-cap revision, 26 → 0 diagnostic over-restrictions | `src/09_decide_v2.py` (old core) vs `src/09_decide_v2r.py` |
| E6: parse 971 ms median cold (p95 1,425; n=30), 0.2 ms cache hit (p95 6.9; n=559) | `results/e6_latency.csv` (measured against the external API; not re-runnable offline) |
| §VI-H: 1,500 three-fragment combinations over 100 six-subject containers, none single-response reachable; Table VII constructed ledger counterexample; T4 risk edges; T5 all six orderings | `results/out06/triple_gap.csv`, `triple_gap_demo.csv`, `triple_gap_t4_edges.csv`, `triple_gap_t5_permutations.csv` |
| E7 / Table VIII: 3,888/3,888 exact; oracle withholds 2,764; ABAC-restr 559 (20.2 %) = 318 opt-out + 144 ownership + 88 hierarchy + 9 subject-denied; ABAC-perm 955 (34.6 %), all 432 opt-out coordinates released | `results/edu/out_e7/bl_full_grid.csv`, `manifest.json` |
| E7 Property 3: 274 opt-out flips all permit→deny, self-access unchanged; prevalence sweep, iDPDM 0 at every p | `results/edu/out_e7/state_flip_audit.csv`, `optout_sweep.csv` |
| E7 Property 4: 7,020-coordinate grid, 90 parental coordinates lose permission, none gains | `results/edu/out_p1/` |
| Table XIII frozen EduDW corpus: 120 sections, 400 students, 40 opted out, 923 fragments, seed 20260820 | `results/edu/out_p2/` |
| E7 closure: 15 × 924 × 3 = 41,580 judgments, verifier errors 0; R1 firings 784 at k=5; Table XIV canaries 24/24; opt-out temporal rule R-t | `results/edu/out_p4/`, `results/edu/out_p3/` |
| §VI-H EduDW: twenty n = k+1 containers | `results/edu/out_p5/triple_gap_edges.csv` |

`SPEC_MAP.md` maps every Appendix G item to its file; `CHANGELOG.md` lists
every pre-submission correction disclosed in the paper.

## Reproducibility notes

- **Determinism.** Scoring never calls a model; the parser is served from
  `parse_cache/` under the frozen prompt hash. The closure engine and both
  grid enumerations use no random numbers at all; the single seed in the
  artifact (20260820) draws the synthetic EduDW student population and is
  recorded in `results/edu/out_p2/manifest.json`.
- **Lineage.** `results/e1_run_manifest.json` carries the frozen prompt
  hash (`0203837a…`) and fragment-set hash (`f8e3611da9d8e1d8`); every
  downstream FinDW manifest inherits them. EduDW manifests carry the frozen
  policy md5 (`23d2ec40…`) and corpus md5 (`c68b83df…`).
- **Independent verification.** E4's verifier (`06_derivation_v2.py`
  `verify_obligations`) and E7's oracle (coordinate-level pure functions in
  `e7_core_vs_oracle.py`) share no judgment code with the decision paths
  they check.
- **Superseded numbers.** Corrections made before submission are disclosed
  in the paper and in `CHANGELOG.md` (the earlier 24.9 % over-restriction
  figure, the trust-cap revision, the 27 false blocks, the invariant
  repair, the paraphrase-induced bypass). The old decision core is shipped
  solely so the before/after is checkable.
- **MLP+ceil arm.** Table V's learned-judgment row verifies from the
  shipped frozen predictions and outputs (`e2_mlp_*`); the training code
  belongs to the companion submission's artifact.
- **Not re-runnable offline.** E6 latency (external API timing) and the
  parser call itself (`pipeline/parser_run_v2.py`); both are shipped as
  outputs.

## Data provenance and licensing

- Banking data: the Czech retail-banking corpus (Berka, PKDD 2000
  Discovery Challenge), released anonymized for research use. It is **not
  redistributed here**; `pipeline/` reconstructs FinDW from the original
  public release. The shipped database contains only derived artifacts.
- Personnel layer: re-keyed rank-monotonically from the MySQL Employees
  sample database (CC BY-SA 3.0). No real individual appears; trust signals
  are synthetic.
- Organization: instantiated from a real institution's published chart down
  to team level; the institution is not named anywhere in this artifact.
- EduDW: entirely synthetic population over the CEDS postsecondary
  vocabulary; policy clauses cite FERPA (34 CFR Part 99). No student data.

## Anonymity

This artifact is anonymized for double-blind review. Absolute paths and
environment identifiers are masked in shipped files; `tools/verify_artifact.py`
re-checks this. Some code comments are in Korean; each runner's docstring
states its purpose, inputs, outputs, and gates.
