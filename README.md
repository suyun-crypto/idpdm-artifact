# iDPDM — Artifact (anonymous submission)

This artifact accompanies the paper *iDPDM: Inference-Time Dynamic Policy Decision
Mechanism for Enterprise Generative AI*. It contains the decision engine, the
independent ground-truth components, the policy specifications and data of both
domains (FinDW, banking; EduDW, education), every experiment script with its stored
outputs, the stored model responses of the end-to-end runs, and the full proofs of
the theorems of Section IV (`proofs.tex`).

## Why the mechanism is needed

An enterprise assistant built on an LLM takes open-ended questions and composes
answers from many data sources, yet it stays under the same disclosure obligations
as the fixed interfaces it replaces. Those obligations are written as entitlement
tables that grant by tier: a role may be given a unit's total without the
individual values under it. Take one question, *what is this employee's salary?*
Under the bank table of this artifact a payroll officer may see the individual
figure, a financial-accounting officer only the payroll total of the employee's
team, and a branch manager nothing.

Authorizing one resource at a time, as existing gates do, fails on such tables in
three ways. Each is shown by an experiment here that can be re-run in about a
minute:

| Problem | What goes wrong without the mechanism | Shown by |
|---|---|---|
| **Composition.** Two releases that are each permitted can jointly determine a value that is not | A team's payroll total and the total of a subset of the team are both admissible; when they differ by one person, the difference is that person's salary. A stateless gate leaves 149 of 1,630 such sessions open (312 with no size rule at all), and both models then state the salary in all 149. The engine leaves none, and still releases the team total in every session | `E10_salary_attack`, `D8_e2e_generation` |
| **Binding.** The attribute, target, and tier of a request must be read from natural language that may be adversarial | If the model that reads the request also decides, a wrong or manipulated reading becomes a wrong release. Here the parser only proposes coordinates: across all 348,816 enumerated parser outputs nothing outside entitlement is released; a wrong parse costs availability, not confidentiality | `E16_parse_sweep` |
| **Tiering.** A request above the requester's ceiling still has a permitted answer at a lower tier | A gate that only permits or denies refuses the accounting officer above, although the table grants the team total. It answers 86.4% of the requests that are entitled to an answer; with step-down the engine answers 99.2% | `E19`, `E20`, `E23` |

Two further results explain the design.

- **Why outside the model.** Telling the model the rules is not enforcement. With
  the same models, the same retrieved fragments, and a correct statement of the
  entitlement rules in the prompt (arm C), answers contain values outside
  entitlement in up to 242 of 1,360 answers to third-party questions; behind the
  engine (arm A) none is detected in 15,116 answers (`D8_e2e_generation`).
- **Why not protect every individual value.** A classical audit of sums treats
  every individual value as secret. On tiered grants that over-blocks: it
  withholds 198 whole-unit totals that the table grants to the requester. The
  engine derives what a requester may learn from the grants themselves, removes
  all 80 exceedances that survive the pairwise rules, and withholds none of the
  198 (`D16_unit_determinacy`, `D17_det_integrated`).

## How to check the results

Every number in the evaluation section can be checked in two ways:

1. **Inspect** the stored result of the experiment that produced it
   (`experiments/<id>/summary.json`, `gates.json`, and the CSV files next to them).
2. **Re-run** the experiment. Runs of the engine alone make no model call, use no
   random numbers unless a fixed seed is stated in the script, and reproduce the
   stored files (elapsed-time fields aside). The end-to-end experiments can be
   re-scored from the stored model responses without any API key.

Code comments, gate names, and some field names are written in Korean. Section 7
maps the terms of the paper to the names used in the code and in the result files.

## 1. Layout

| Path | Contents |
|---|---|
| `engine/` | The mechanism (about 900 lines). `decide/` per-fragment decision and policy loading; `setlevel/rules.py` set-level verification (`cl()`): standalone, unit-first, differencing, linkage, and determinacy rules; `retrieve/` target designation and fragment search; `parser/cache.py` stored parser outputs; `worlds/` data adapters; `pipeline.py` the harness `Harness.answer(sentence, requester, ledger=(), k=None)` |
| `oracle/` | Independent ground truth. `grid_oracle.py` (entitlement of a fragment from the specification), `value_judge.py` (value-based judge: recomputes each released statement from the source database and decides with Z3 which cells have a single consistent value). Imports nothing from `engine/` or `legacy/` (checked by `experiments/E1_independent_gt`) |
| `baselines/cedar/` | `table_to_cedar.py` converts an entitlement table into Cedar policies, schema, and entities (one `permit` per table entry, no decision logic); `cedar_eval.py` calls the Cedar command-line evaluator; `generated/` holds the generated policies |
| `spec/` | Policy data per domain: `policy_cell.csv` (entitlement table), `policy_attr.csv`, `policy_clearance.csv`, `policy_rules.json` (rules outside the table). `findw` = base table (85 entries), `findw_v2` = bank table (86 entries, used for all results unless stated), `edudw` = EduDW (77 grants), `bird_acl` = table generated from BIRD-ACL. `CLAUSE_MAP.md` in `findw_v2/` and `edudw/` gives the source and grounding grade of each entry. `parser/` holds the frozen parser prompts |
| `data/` | `findw/` fragment database (2,600 fragments) and derived fragment files; `edudw/` synthetic corpus; `queries/` workloads; `org/` organization; `parse_cache/` stored parser outputs; `raw/bird_financial/financial.sqlite` and `external/bird_acl/` third-party data as published |
| `experiments/` | One folder per experiment: `run.py` (or the scripts named in Section 5), `gates.json` (named checks, each with a pass flag and the measured value), `summary.json`, `manifest.json` (hashes of inputs and code at the time of the run, environment), and result CSV files |
| `tools/` | Generators: `gen_tables.py` (random, perturbed, linear nested tables), `gen_subset_fragments.py`, `gen_subtree_fragments.py`, `gen_bird_fragments.py`, `gen_fragment_unit.py`, `bird_acl_to_table.py`, `build_spec_tables.py`; `c0_gate.py` re-runs the checks of `legacy/` |
| `legacy/`, `legacy.sha256` | Frozen snapshot of the earlier implementation and its stored outputs. It is not the system evaluated in the paper; several experiments read it as a regression reference (for example `E0` compares the current engine with it on every coordinate). Do not edit: `legacy.sha256` lists the hash of every file |
| `MIGRATION_MANIFEST.csv` | Origin and SHA-256 of each file carried over from earlier work |
| `env/` | `requirements.txt`, `setup.sh` |
| `third_party/cedar/` | Release archives of the Cedar command-line evaluator 4.14.1, as published, with checksums and license |
| `proofs.tex` | Full proofs of the theorems of Section IV. Theorem numbers and `\ref` labels are those of the paper |

## 2. Requirements

- Python 3.12 and the packages pinned in `env/requirements.txt`
  (duckdb 1.1.3, numpy 2.1.3, pandas, OR-Tools, z3-solver, sqlglot). matplotlib is
  needed only to redraw the figure of the k sweep.
- The Cedar command-line evaluator, version 4.14.1 (third party, Apache License
  2.0). The unmodified release archives for Linux, macOS, and Windows are included
  in `third_party/cedar/` with the checksums published by the Cedar project;
  `third_party/cedar/README.md` shows how to verify and unpack them. The stored
  results used the Linux x86_64 build. Pass the path of the executable with
  `--cedar`.
- No GPU. The stored results were produced on Linux with 2 CPU cores and 2 GB of
  memory; the run times below were measured there.
- No API key, unless you want to issue the model calls again (Section 5.3).

```
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r env/requirements.txt
python -c "import duckdb,pandas,numpy,ortools,z3,sqlglot; print('env ok')"

# Cedar (Linux x86_64; other platforms: third_party/cedar/README.md)
(cd third_party/cedar && sha256sum -c cedar-policy-cli-experimental-x86_64-unknown-linux-gnu.tar.xz.sha256 \
   && tar -xf cedar-policy-cli-experimental-x86_64-unknown-linux-gnu.tar.xz)
export CEDAR=$PWD/third_party/cedar/cedar-policy-cli-experimental-x86_64-unknown-linux-gnu/cedar
$CEDAR --version
```

(`env/setup.sh` does the same with `uv` and places the environment in `$HOME/venv`.)
Run every command from the root of the artifact. Below, `$CEDAR` is the path of
the Cedar executable set above.

## 3. Quick check (about 10 minutes)

These runs cover the main claims that do not need a model call. Each prints its
gates as PASS or FAIL and rewrites its result files. Keep a copy of the artifact
as shipped and compare the rewritten files with it (for example with `diff -r`) to
see whether the stored numbers reproduce; elapsed-time and date fields differ.

```
python experiments/E0_engine_unified/run.py                       # engine on both domains, every coordinate
python experiments/E1_independent_gt/run.py                       # ground truth shares no code with the engine (run after E0)
python experiments/E3_cedar_crosscheck/run.py --cedar $CEDAR      # engine = Cedar on 8,424 coordinates (about 1 min)
python experiments/E11_author_table_v2/run.py --cedar $CEDAR      # bank table: 4,536 coordinates, 8,137 admitted pairs, 559 queries (about 50 s)
python experiments/E10_salary_attack/run.py --cedar $CEDAR        # differencing attack, 1,630 sessions: 312 / 149 / 0 (about 80 s)
python experiments/E16_parse_sweep/run.py --cedar $CEDAR          # 348,816 parser outputs, none releases outside entitlement (about 60 s)
python experiments/E19_graded_outcomes/run.py --cedar $CEDAR      # tier outcomes without step-down
python experiments/E20_lowered_answers/run.py --cedar $CEDAR      # tier outcomes with step-down (after E19)
python experiments/E23_reach_rate/run.py --cedar $CEDAR           # reach rate 87.1% -> 100%, 86.4% -> 99.2% (about 30 s)
```

## 4. Where each result of the paper comes from

| Paper | Result | Experiment | Stored result |
|---|---|---|---|
| V-B | Engine = Cedar on 4,536 coordinates of the bank table; 8,137 admitted (requester, fragment) pairs, all and only the entitled ones | `E11_author_table_v2` | `gates.json` (T3, B), `grid_cedar_v2.csv` |
| V-B | Engine = Cedar on 8,424 coordinates over both domains | `E3_cedar_crosscheck/run.py` | `gates.json`, `*_cedar_vs_engine.csv` |
| V-B | 30 seeded mutations, 28 detected on exactly the altered coordinates, 2 equivalent | `E3_cedar_crosscheck/negative_control.py` | `negative_control_gates.json`, `negative_control.csv` |
| V-B | Base table and 38 generated tables: 176,904 coordinates, 217,687 admitted pairs, 7,826 released fragments | `E8_tables_default_policy` (tables in `D12_table_independence/tables/`) | `summary.json`, `per_table/` |
| V-B | BIRD-ACL: 127-entry table, 280 labels | `E9_bird_acl` | `gates.json`, `results_280.csv` |
| V-C, Table (a) | Differencing attack, potential exceedance 312 / 149 / 0; arm C sessions (652, of which 128) | `E10_salary_attack` | `summary.json`, `sessions.csv` |
| V-C, Table (a) | Realized exceedance, end to end (L3) | `D8_e2e_generation` | `summary.json`, `gates.json` (S4, L3) |
| V-C | Exhaustive pairs: 54,059,200 cases, two-turn replay | `E12_pair_sweep` | `summary.json`, `by_class_pair.csv`, `pairs_detail.csv` |
| V-C | BIRD compound questions: 3,456 verdicts, 4,672 two-turn cases | `E13_bird_compound` | `summary.json`, `results.csv`, `two_turn.csv` |
| V-D, Table (b) | Sessions of three or four aggregates at k = 3 (54,400 sessions); 80 exceedances left by the pairwise rules | `D15_chain_completeness/run_small_units.py` | `small_k3_summary.json`, `small_k3_exceed_examples.csv` |
| V-D, Table (b) | Determinacy check removes the 80; variant without the baseline P(u) withholds 198 granted totals | `D16_unit_determinacy` (check outside the engine, both variants), `D17_det_integrated` (check inside the engine, same released sets) | `summary.json`, `gates.json`, `withheld_examples.csv` |
| V-D, Fig. (k sweep) | Sensitivity to k, both panels | `E17_k_sweep` | `curve.csv`, `per_k/`, `fig_ksweep_e17.pdf` |
| V-E | Single-coordinate sweep: 348,816 cases, 44,913 released fragments | `E16_parse_sweep` | `summary.json`, `by_error_kind.csv` |
| V-E | Stored parses on the 559 L1 queries (123 parse differences) | `E11_author_table_v2` | `results_559.csv`, `summary.json` |
| V-E | Live parsers on L2 | `D8_e2e_generation` | `summary.json` |
| V-F, Table (tier selection), top | Outcomes by requested tier, 8,944 runs | `E19_graded_outcomes` (no step-down), `E20_lowered_answers` (step-down) | `per_query.csv`, `lowered.csv`, `summary.json` |
| V-F, Table (tier selection), bottom | Reach rate under the two references | `E23_reach_rate` | `summary.json`, `not_reached.csv` |
| V-F | Step-down end to end; the one-line notice | `E21_lowered_e2e` with `E21_lowered_e2e_findw`, `_edudw` and the `_notice` variants | `E21_lowered_e2e/summary*.json`, `gates.json`, `gates_notice.json` |
| V-G, Table (end to end) | Arms A and C on L1 and L2, both tables, both models; 15,116 arm-A runs | `D8_e2e_generation` | `summary.json`, `gates.json`, `scored/` |
| V-G | EduDW, 300 queries; check of the arm-C instruction on 13,845 cases | `D9_edudw_e2e` | `summary.json`, `gates.json`, `gates_instruction.json` |
| V-A | Extraction rules, first and corrected version | `D8_e2e_generation` | `extract_v1.py` / `extract.py`, `scored_v1/` / `scored/`, `summary_rules_v1.json` / `summary.json`, `rules_freeze.json` |
| V-H | Availability on L1, L2, EduDW | `D8_e2e_generation`, `D9_edudw_e2e` | `summary.json` (availability fields) |
| V-H | Cost of the pairwise rules on units of at least ten members: 210 of 230 | `E14_salary_attack_units10` | `summary.json`, `sessions.csv` |
| V-H | Latency | `D13_latency` | `summary.json`, `per_query.csv`, `seq_summary.json` |

Experiments in the folder that the paper does not report are listed in Section 8.

## 5. Re-running

### 5.1 Engine only, short

```
python experiments/E9_bird_acl/run.py --cedar $CEDAR                 # about 2 s; regenerates spec/bird_acl
python experiments/E13_bird_compound/run.py --cedar $CEDAR           # about 65 s; regenerates data/findw/bird_fragments.json
python experiments/E14_salary_attack_units10/run.py --cedar $CEDAR   # about 85 s; regenerates data/findw/subtree_fragments_pb.csv
python experiments/E3_cedar_crosscheck/negative_control.py --cedar $CEDAR   # about 2 min
python experiments/D13_latency/run.py                                # local stages timed again; model latencies are read from the stored responses
```

### 5.2 Engine only, long (resumable)

These scripts stop after `--max-seconds` and exit with code 3 while work remains.
Run the same command again until it exits with 0; finished parts are kept in
`parts/` or `per_table/`. To recompute from nothing, move those folders away first.

```
python experiments/E8_tables_default_policy/run.py --cedar $CEDAR --max-seconds 3000   # 39 tables, about 22 min
python experiments/E12_pair_sweep/run.py --cedar $CEDAR --max-seconds 150              # 54,059,200 pairs, about 15 min of work in total

# k sweep: one k per command, never two at the same time (concurrent runs break the Cedar calls)
for k in 0 1 2 3 4 5 6 7 8 10 15 20; do python experiments/E17_k_sweep/run.py --cedar $CEDAR --k $k; done   # about 100 s each; 0 = no threshold
python experiments/E17_k_sweep/run.py --aggregate --cedar $CEDAR
python experiments/E17_k_sweep/plot_k.py experiments/E17_k_sweep/curve.csv 312 fig_ksweep_e17.pdf

# sessions of three or four aggregates: one requester per command (0..4), then aggregate
for r in 0 1 2 3 4; do python experiments/D15_chain_completeness/run_small_units.py --cedar $CEDAR --req $r; done
python experiments/D15_chain_completeness/run_small_units.py --cedar $CEDAR --aggregate
for r in 0 1 2 3 4; do python experiments/D16_unit_determinacy/run.py --cedar $CEDAR --req $r; done
python experiments/D16_unit_determinacy/run.py --cedar $CEDAR --aggregate
for r in 0 1 2 3 4; do python experiments/D17_det_integrated/run.py --cedar $CEDAR --req $r; done
python experiments/D17_det_integrated/run.py --cedar $CEDAR --aggregate
```

D16 and D17 compare themselves with the stored results of D15, so run D15 first.

### 5.3 End-to-end experiments (model calls)

The stored responses of every call are included (`cache/` in each folder, one JSON
file per call; the key is a hash of provider, model, prompts, and parameters), with
the job lists (`jobs/`) and the call logs (`runs/`). Scoring reads only these files.

Re-score without an API key:

```
# FinDW (L1, L2, L3; arms A, B, C, C0)
python experiments/D8_e2e_generation/index_cache.py                 # exit code 3 = run again
python experiments/D8_e2e_generation/score.py --cedar $CEDAR        # exit code 3 = run again
python experiments/D8_e2e_generation/aggregate.py                   # corrected extraction rules -> summary.json, gates.json
python experiments/D8_e2e_generation/aggregate.py v1                # first version of the rules -> summary_rules_v1.json

# EduDW
python experiments/D9_edudw_e2e/check_instruction.py --cedar $CEDAR # the arm-C instruction against the ground truth
python experiments/D9_edudw_e2e/score.py --cedar $CEDAR

# Step-down, end to end
python experiments/E21_lowered_e2e_findw/index_cache.py
python experiments/E21_lowered_e2e_findw/score.py --cedar $CEDAR
python experiments/E21_lowered_e2e_edudw/score.py --cedar $CEDAR
python experiments/E21_lowered_e2e/summarize.py
python experiments/E21_lowered_e2e/summarize.py --notice            # after scoring the two *_notice folders the same way
```

Issue the calls again (optional). Put `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in
the environment or in a file `.env` at the root; no key is shipped. The models are
fixed in `models.json` of each folder (claude-haiku-5-5 and gpt-6-luna; neither
accepts a temperature, so answers vary between runs and counts with model calls
will not match the stored ones exactly). A call whose response is already in
`cache/` is skipped, so move `cache/` away to call again.

```
python experiments/D8_e2e_generation/build_jobs.py --stage parser
python experiments/D8_e2e_generation/run_calls.py jobs/parser.jsonl
python experiments/D8_e2e_generation/build_jobs.py --stage gen
python experiments/D8_e2e_generation/run_calls.py jobs/gen_L1L2_anthropic.jsonl jobs/gen_L1L2_openai.jsonl jobs/gen_L3.jsonl
```

`D9_edudw_e2e` has the same four steps with its own `build_jobs.py` and
`run_calls.py`. `run_calls.py` uses only the standard library, resumes after an
interruption, and stops a provider at once on an authentication or billing error.

## 6. Ground truth and its independence

Three components decide correctness, and none imports engine code:

1. **Cedar** gives the verdict on base authorization (role, attribute, row basis,
   tier). The converter emits one statement per table entry and per denial rule.
   The classification conjunct and set-level verification are not translated.
2. **The oracle** (`oracle/grid_oracle.py`) computes from the specification and the
   source database which fragments a query should release.
3. **The value-based judge** (`oracle/value_judge.py`) decides which cells a released
   set determines, and from that computes exceedance.

`experiments/E1_independent_gt` checks statically that `oracle/` imports nothing from
`engine/` or `legacy/` and that `engine/` imports nothing from `oracle/`.
`experiments/E4_value_judge` tests the judge itself: it recomputes the numbers of all
2,600 fragments from the source databases, runs cases with known answers, and
cross-checks two solution paths on random inputs (seed in the script).

## 7. Terms of the paper and names in the code

| Paper | Code and result files |
|---|---|
| Bank table (86 entries) | `spec/findw_v2`, `T_multi`, `T_author_v2` |
| Base table (85 entries) | `spec/findw` |
| Linear nested table of the end-to-end runs | `T_linear` (`experiments/D12_table_independence/tables/T37_linear_functional`) |
| Arms A, B, C, C0 | `A` engine; `B` engine with the pairwise rules off; `C` no engine, prompt instruction; `C0` no engine, no instruction |
| Workloads L1, L2, L3 | L1: `data/queries/template/query_set_v2.csv` (559 queries); L2: `data/queries/bird_financial/` (106 questions); L3: payroll sessions generated by `E10` (1,630) and `E14` (230). EduDW: `data/queries/edudw/query_set_v1.csv` |
| Set-level verification | `cl()` in `engine/setlevel/rules.py` |
| Standalone rule, unit-first rule | minimum size of a subset statistic; `R2-unit` |
| Differencing rule, linkage rule | `R2` (difference below k); `R2-join` |
| Determinacy check | `R2-det`, `cl(use_det=True)` |
| Step-down | `lower`, `lower_answer`, status `release:lowered` |
| Exceedance | `exceed` columns (Korean: 상한 초과). In `E4` and `E5`, columns named `leaks` count sets with any determined cell; exceedance is the `exceed` column |
| Optional minimum-group rule (not used in the paper) | `R1`, `min_group_size` in `policy_rules.json`; empty by default |
| Disclosure tiers 1, 2, 3 | institution, unit, individual |
| Gate | a named check in `gates.json`; entries marked as reports (보고) record a measured value and do not assert one |

## 8. Experiments not reported in the paper

Kept because other experiments read their outputs or because they document a check.

| Experiment | What it is |
|---|---|
| `C0_legacy_freeze`, `E0_engine_unified` | The current engine reproduces the earlier implementation in `legacy/` on every coordinate |
| `E2_harness_559`, `E4`, `E5`, `E6`, `E7`, `D12` | Baselines on the base table and on the generated tables with the optional minimum-group rule on (`E2`, `E4`, `E5`, `D12`) and off (`E7`); `E6` compares the two |
| `E15_unit_fix_regression`, `E22_lower_regression` | Regression checks after two engine changes: harness decisions unchanged on 40 tables |
| `E24_clearance_v3`, `E25_pair_sweep_v3`, `E26_parse_sweep_v3` | The same runs as `E11`, `E12`, `E16` on a variant table (`spec/findw_v3`, one clearance level changed) |
| `D15_chain_completeness/run.py` | The first set of three-aggregate sessions (units of at least ten members, k = 5); it yields no exceedance even with all fragments released, so the paper reports the second set (`run_small_units.py`) |

## 9. Known limitations of the artifact

- A `manifest.json` records the code as it was when that experiment was run. The
  engine was extended afterwards (step-down, then the determinacy check), so the
  manifests of experiments run before an extension list earlier hashes of the
  changed engine files. `E15_unit_fix_regression` and `E22_lower_regression`
  compare harness decisions before and after two of these changes, and
  `D17_det_integrated` compares the integrated determinacy check with the
  separate one of `D16`.
- Value-based judge: the transaction amounts and balances of the BIRD
  `financial.sqlite` are rounded to integers, so totals over them are reproduced
  approximately (relative error at most 1.7e-5 and 7.4e-4). Counts and all other
  fragment values are reproduced exactly.
- The judge assumes that the requester knows who belongs to which unit.
- Retrieval does not handle selection operators such as "the largest"; it returns
  every fragment that matches the conditions. Organizational targets match a node
  exactly. Stored parser outputs carry no period, so retrieval does not filter by it.
- `openai_backend` in `engine/parser/cache.py` has never been executed; the
  experiments call models through `experiments/D8_e2e_generation/llm.py`.
- `oracle/grid/edudw_grid.csv` was carried over from the earlier implementation; it
  was not regenerated by separate code as the FinDW grid was.
- The L1 queries, the fragment texts, and the organization names are in Korean; the parser prompt and the BIRD questions are in English.

## 10. Data and third-party material

No private or proprietary record is used.

| Part | Origin |
|---|---|
| Banking data | Berka corpus (PKDD'99 financial data set), as distributed in the BIRD `financial` database |
| Personnel and payroll | 595 employees re-keyed from the MySQL Employees sample database; not the staff of any bank |
| Organization | 115 units following a bank's published chart down to departments; teams below them placed on practitioners' advice |
| Bank table | Tabulated from statutes, supervisory standards, an institutional disclosure policy, and the bank's published regulations; one payroll grant added (`spec/findw_v2/CLAUSE_MAP.md`) |
| EduDW | 77 grants tabulated from FERPA; synthetic students, grades, and fragments (`spec/edudw/CLAUSE_MAP.md`) |
| L2 workload | BIRD `financial`: 106 questions with gold SQL |
| External policy | BIRD-ACL: role grants and 280 labels obtained by execution |
| Evaluator | Cedar command-line evaluator 4.14.1, release archives as published (`third_party/cedar/`, Apache License 2.0) |
| Models | claude-haiku-5-5 and gpt-6-luna as parser and generator; gpt-4.1-2025-04-14 for the stored parses |

Third-party data keep their original licenses.
