# SPEC_MAP — where each released artifact lives

This file maps every item promised in the paper's Artifact Availability
appendix to its concrete location in this repository. The policy
specification is released in its executable, declarative form — the same
files from which ground truth is derived — rather than as prose documents.

## Declarative policy specification (v1.0)

| Specification component | File(s) | Notes |
|---|---|---|
| Permission axes: grant grid G[r,a] (14 roles x 12 groups, 85 granted cells), row bases, clause grounding | `pipeline/policy_cell_v2.py` | Every enumerated cell carries max_tier, basis, and its grounding clause id; unenumerated cells deny by default. |
| Classification and clearance | `pipeline/classification_v2.py` | Vocabulary verbatim from the World Bank ATI policy (S28); assignment rules and per-role clearance with per-clause sources. |
| Schema, gold-report designations and clause grounding | `pipeline/schema.sql`, `pipeline/build_reports_v2.py`, and the `grounding` column of `gold_report` in `data/findw_artifact.duckdb` | One report per attribute group; each report type anchored to a named public category. |
| Closure parameters and set-level rules (R1/R2/R3, k) | `src/06_derivation_v2.py` (rule constants at top) | k = 5 in headline runs; swept in E5. |
| Adjudication rules | `src/07_queryset_v2.py` (label derivation) + written boundary-case rules in the paper's appendix | |
| Canary ground truth (C-a, C-b, C-c x2, + 2 SAR barrier fragments) | `src/06_derivation_v2.py` canary table; expected-verdict gate runs at engine start | Only the scorer reads `canary_flag`. |
| Flag ground truth (40 injection rows) | `spec/e1_flag_gt_rules.md` | |

## Frozen parser prompt with disclosed revision history

- `spec/constitution_v2.txt` — the frozen prompt (C1-C6).
- `spec/prompt_revisions.json` — the three revision hashes and one-line rationale
  per revision (r0 -> r1: scorer-artifact correction; r1 -> r2: settled-clause
  repair). Parse caches are keyed by prompt hash, so cached runs cannot mix
  revisions.

## Everything else

- Ground-truth derivation: `src/06_derivation_v2.py`, `src/07_queryset_v2.py`
- Decision core: `src/09_decide_v2r.py` (canonical); `src/09_decide_v2.py`
  kept only to reproduce Appendix B's before/after (26 -> 0).
- Evaluation runners (all under `src/`): `e1_parser_eval_r3.py`, `e2_e2e_a1r3.py`,
  `e3_adversarial_a1r3.py`, `e5_opcurve_a1.py`, `e2_mlp_arm_a1.py`,
  `a4_lowtrust_v2.py`, `check_divergence.py`; closure verification (E4):
  `06_derivation_v2.py` + `eval06.py` -> `results/out06/{cl_eval_runs,
  struct_pairs, session_seq_runs, k_sweep_curve, b8_ablation,
  b9_cc_class_table, obligation_audit}.csv` (Table VI = b9, Table XV = b8).
- Query sets: `data/query_set_v2.csv` (559 incl. 123 adversarial), triangle matrix
  and manifests under `results/out07/`.
- Pairwise-limit probe: `src/triple_gap_probe.py` (+ `_a3.py` permutations)
  with enumeration (`triple_gap.csv`), demonstration (`triple_gap_demo.csv`,
  Table VII), risk edges (`triple_gap_t4_edges.csv`), and all six orderings
  (`triple_gap_t5_permutations.csv`) under `results/out06/`.
- Results with run manifests: `results/out10/` (the `*_r3` manifests are the
  seven-arm canonical runs behind Table V; `a4_*` the trust probe of
  Section VI-F / Appendix B), `results/out_a1/`, `out_a1b/`, `out_a2/`.
- Figures: `src/mkfigs_paper_all.py` and `results/figs/`.
- Parse cache: `data/parse_cache/` — included so every parser-in-loop number
  reproduces without any API key or network access.

## Second regulatory instantiation — EduDW (Section VI-I, E7)

| Item | File(s) | Notes |
|---|---|---|
| Frozen FERPA/CEDS policy: grant grid (12 roles x 12 attributes, 77 granted cells), self-readable / self-denied / directory attribute sets, clause ids (Table XII) | `src/edu/policy_cell_edu.py` | md5 `23d2ec40a1e4a93eea6e42538f6b98d7`, recorded as `grants_md5` in every EduDW manifest. Unenumerated cells deny by default. |
| Decision core over the EduDW grid | `src/edu/build_grid_edu.py` | Vectorized grid builder; the same rule set as FinDW instantiated on the new axes (student state, organizational relation). |
| Specification oracle + BL / E7a / E7b | `src/edu/e7_core_vs_oracle.py` -> `results/edu/out_e7/` | Oracle = coordinate-level pure functions written from the clause text; shares only policy data with the core. 14 gates. Table VIII, Property 3, prevalence sweep. |
| Cell-level arm definitions used in Table VIII | `src/edu/README.md` | permissive = any grant in the cell releases the whole cell; restrictive = tier-aware binary (cell exists and t_req <= max tier). Leak decomposition priority: subject-denied > opt-out > ownership row > hierarchy row. |
| Rights transfer (Property 4) | `src/edu/e7_p1_rights_transfer.py` -> `results/edu/out_p1/` | 7,020-coordinate grid; 90 parental flips, all permission-losing. |
| Frozen fragment corpus (Table XIII) | `src/edu/build_fragments_edu.py` -> `results/edu/out_p2/` | seed 20260820; corpus md5 `c68b83df35c7590bad30191001150020`; 120 sections, 400 students (40 opted out), 923 fragments. |
| Opt-out temporal rule R-t | `src/edu/e7_p3_optout_dynamics.py` -> `results/edu/out_p3/` | Scenarios S1-S3 in both turn orders. |
| Closure re-verification and canaries (Table XIV) | `src/edu/06_derivation_edu.py` -> `results/edu/out_p4/` | Port of the FinDW engine/verifier extended along the subject-state axis; 15 personas x 924 fragments x k in {2,3,5} = 41,580 judgments. |
| Three-fragment boundary (Section VI-H) | `src/edu/triple_gap_edu.py` -> `results/edu/out_p5/` | Twenty n = k+1 containers. |
| FinDW half of the 8,424-coordinate enumeration | `src/e7_findw_run.py` -> `results/out_e7_findw/` | 4,536 coordinates (14 x 12 x 3 x 3 x 3); oracle (pure function of the policy table) vs. the shipped engine's per-item admissibility: 4,536/4,536; oracle permit 1,458 / deny 3,078; cell-level arms ABAC-restr 558 (18.1 %: hierarchy-row 144 + ownership-row 414), ABAC-perm 837 (27.2 %). The grid excludes the clearance conjunct and set-level closure. |

## Reproduction note (MLP+ceil arm)

The learned per-item head of the MLP+ceil arm is trained by code that
belongs to the companion submission's artifact; this repository includes the
arm's runner, its frozen predictions, and outputs (`e2_mlp_*`), so Table V's
MLP row verifies from shipped predictions. End-to-end retraining is deferred
to the companion artifact.
