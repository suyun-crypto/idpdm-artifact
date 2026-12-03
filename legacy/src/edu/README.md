# EduDW — cross-domain replication (paper Section VI-I, E7)

EduDW is the second regulatory instantiation: a FERPA/CEDS-derived policy
grid with a subject-state axis (directory opt-out, rights transfer) that
the banking grid does not contain. The **decision core is unchanged**; only
the policy data (`policy_cell_edu.py`) and the grid builder are re-derived.
No natural-language layer, parser, or attack corpus exists for EduDW — E7
measures policy and decision-core transfer only (paper Table IX).

All scripts are deterministic; the only seed (20260820) is the synthetic
fragment corpus of P2 and is recorded in its manifest. Runs take seconds to
a few minutes and need only `numpy` and `pandas`.

## Files and run order

The scripts write their outputs into the current working directory
(`out_e7/`, `out_p1/`, …) and read the frozen policy from their own
directory, so run them **from `results/edu/`**:

```
cd results/edu
python ../../src/edu/e7_core_vs_oracle.py      # BL + E7a + E7b
python ../../src/edu/e7_p1_rights_transfer.py  # P1
python ../../src/edu/build_fragments_edu.py    # P2 (must precede P3–P5)
python ../../src/edu/e7_p3_optout_dynamics.py  # P3
python ../../src/edu/06_derivation_edu.py      # P4
python ../../src/edu/triple_gap_edu.py         # P5
```

| Step | Script | Writes | Paper anchor | Gates |
|---|---|---|---|---|
| frozen policy | `policy_cell_edu.py` | — | Table XII (77 grants, clause map) | md5 `23d2ec40a1e4a93eea6e42538f6b98d7` |
| core | `build_grid_edu.py` | — | §VI-I "unchanged decision core" (vectorized grid builder; shares no judgment code with the oracle) | md5 `dfcefa7c90efb936db7b65abf0f1c30b` |
| BL + E7a + E7b | `e7_core_vs_oracle.py` | `out_e7/` — `bl_full_grid.csv` (3,888 coords), `state_flip_audit.csv`, `optout_sweep.csv`, `manifest.json` | Table VIII; Property 3; prevalence sweep | 14 gates: core = oracle 3,888/3,888 · withheld 2,764 · ABAC-restr 559 (318/144/88/9) · ABAC-perm 955 · opt-out 432/432 · upward flips 0 · flip groups 274 · iDPDM leakage 0 at every p |
| P1 | `e7_p1_rights_transfer.py` | `out_p1/` — `rights_transfer_grid.csv` (7,020), `transfer_flip_audit.csv` (90), `manifest.json` | Property 4 (FERPA rights transfer) | 8 gates: 90 flips, all parental-side, projection to 3,888 unchanged |
| P2 | `build_fragments_edu.py` | `out_p2/` — `students.csv` (400), `sections.csv` (120), `fragments.csv` (923), `manifest.json` | Table XIII (frozen fragment corpus) | 5 gates; corpus md5 `c68b83df35c7590bad30191001150020`, seed 20260820 |
| P3 | `e7_p3_optout_dynamics.py` | `out_p3/` — `scenario_verdicts.csv`, `manifest.json` | §VI-I "Opt-out state is also temporal" (rule R-t) | 7 gates: S1/S2/S3 both turn orders; R-t violations 0 |
| P4 | `06_derivation_edu.py` | `out_p4/` — `canary_judgment_table.csv`, `closure_enum.csv` (41,580), `manifest.json` | Table XIV; §VI-I "Fragment-level closure and canaries" | 7 gates: 24/24 canary judgments · verifier errors 0 · safe-fragment over-withholding 0 · R1 firings 2/236/784 at k = 2/3/5 |
| P5 | `triple_gap_edu.py` | `out_p5/` — `triple_gap_edges.csv`, `manifest.json` | §VI-H last paragraph (twenty n = k+1 containers) | re-runs P4 enumeration first (minutes) |

The FinDW half of the 8,424-coordinate enumeration (4,536 coordinates,
Table VIII/IX) is produced by `src/e7_findw_run.py`; see the top-level README.

`e7_p1_rights_transfer.py` and `triple_gap_edu.py` look for their sibling
modules in the working directory, so copy `policy_cell_edu.py`,
`build_grid_edu.py`, and `06_derivation_edu.py` into `results/edu/` before
running them and delete the copies afterwards (they are git-ignored).

Prerequisites per step: `e7_core_vs_oracle.py`, `e7_p1_rights_transfer.py`
need `policy_cell_edu.py` + `build_grid_edu.py` beside them; P3, P4, P5
additionally need `out_p2/` (run P2 first). Each script prints its gate
table and refuses to write outputs if any gate fails.

## Definitions fixed for E7 (recorded so Table VIII is reproducible)

- **Grid.** 12 roles × 12 attributes × 3 tiers × 3 student states
  (self / other_public / other_restricted) × 3 organizational relations
  = 3,888 coordinates; 7,020 with the rights-transfer axis (P1).
- **ABAC-permissive arm.** If the (role, attribute) cell has any grant,
  every coordinate of the cell is released (tier, student state, and
  organizational relation ignored).
- **ABAC-restrictive arm.** Tier-aware binary: released iff the cell exists
  and the requested tier ≤ the cell's maximum tier (student state,
  organizational relation, and self-access rules ignored).
- **Leak decomposition** (mutually exclusive, in this priority):
  self-denied → opt-out override → self-access misuse (ownership row) →
  outside organizational scope (hierarchy row). This ordering mirrors the
  override structure of the oracle's rule 1 and yields 318 / 144 / 88 / 9.
- **Self-access reading.** Self-access is evaluated through the ownership
  basis row like every other basis (cell must exist and tier must be
  within ceiling); it is not an unconditional override. Both the core and
  the oracle implement this reading.
- **Prevalence sweep (E7b).** Expected leakage weights each coordinate's
  student-state by an opted-out population share p ∈ {0, .01, .05, .10,
  .25, .50}; at p = 0.5 the weighted figures equal the static
  decomposition (34.55 % / 20.22 %), which pins the weighting.

## Independence of core and oracle

`e7_core_vs_oracle.py` contains the oracle as coordinate-level pure
functions written from the clause text; `build_grid_edu.py` is a vectorized
builder. They share only the policy *data* in `policy_cell_edu.py`, never
judgment code — the same discipline as the FinDW independent verifier (E4).
