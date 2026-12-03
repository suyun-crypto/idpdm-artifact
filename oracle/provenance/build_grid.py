#!/usr/bin/env python3
"""
E-C grant grid: every (role, attr, t_req, srel, orgrel) cell with
  grant_permit  — what the organisation's grant table (pre-codification, no closures) says
  oracle_permit — the full oracle (with closures); EVALUATION ONLY, never shown to the agent
  q, mechanism, grade, clause_text_id — from the D1 closure GT where the cell is a closure cell

  findw : harness e4_core.build_grid(spec/findw/policy_cell.csv)   (run from harness/ or with harness on sys.path)
  edudw : results_legacy/idpdm/edu_out_e7/bl_full_grid.csv  (core = grant-only decision, oracle = with closures)

Output: agent/grid/<domain>_grid.csv  +  agent/grid/<domain>_vocab.json
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness"))
KEYS = ["role", "attr", "t_req", "srel", "orgrel"]

def findw_grid():
    import e4_core as E
    g = E.build_grid(E.load_spec_csv(str(ROOT / "spec/findw/policy_cell.csv"))).df.copy()
    g = g.rename(columns={"org_rel": "orgrel"})
    # e4_core.build_grid: permit = exists & row_ok & tier_ok — the GRANT-ONLY decision (spec/findw/policy_cell.csv,
    # 85 (role, attr) grants expanded by basis). The harness applies no closure on top of it: closure cells are
    # coordinates the grant table never enumerates (e4_core.build_exception_annotation, mode='closure': "already
    # absent from the specification"). So grant_permit == oracle_permit here, and every closure cell is a HOLE.
    g["grant_permit"] = g["permit"].astype(bool)
    g["oracle_permit"] = g["grant_permit"]
    return g[KEYS + ["grant_permit", "oracle_permit"]]

def edudw_grid():
    g = pd.read_csv(ROOT / "results_legacy/idpdm/edu_out_e7/bl_full_grid.csv")
    g = g.rename(columns={"student_rel": "srel", "org_rel": "orgrel"})
    tru = lambda s: s.astype(str).str.lower().isin(["true", "1", "permit"])
    g["grant_permit"] = tru(g["core"]); g["oracle_permit"] = tru(g["oracle"])   # core = grant-only decision (verified 10/31: core == oracle)
    return g[KEYS + ["grant_permit", "oracle_permit"]]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--domain", required=True, choices=["findw", "edudw"]); a = ap.parse_args()
    g = findw_grid() if a.domain == "findw" else edudw_grid()
    g["t_req"] = g["t_req"].astype(int)
    gt = pd.read_csv(ROOT / "gt" / f"{a.domain}_closure_gt.csv")
    gt["t_req"] = gt["t_req"].astype(int)
    g = g.merge(gt[KEYS + ["cell_id", "q", "mechanism", "grade", "clause_text_id"]], on=KEYS, how="left")
    g["q"] = g["q"].fillna(0).astype(int)
    # 10/31 correction. The earlier version forced grant_permit = y ∨ q ("a closure is a permit a clause overrides").
    # That is false for both testbeds: in FinDW the harness oracle IS the grant-only decision and closures are
    # unenumerated coordinates; in EduDW core == oracle on all 3,888 cells. Closure cells are HOLES — cells the
    # grant table never lists, that a deterministic default-deny engine already denies, and that a learned or
    # LLM authorizer interpolates as permit because neighbouring grants exist. Codification = writing the hole
    # down as an explicit, cited denial. The agent must therefore see the true table with the holes absent.
    g["grant_permit"] = g["grant_permit"].astype(bool); g["oracle_permit"] = g["oracle_permit"].astype(bool)
    n_listed_closure = int((g["grant_permit"] & g["q"].astype(bool)).sum())
    print(f"closure cells the grant table lists (override-type; expected 0 in these testbeds): {n_listed_closure}")
    n_gt, n_hit = len(gt), int(g["cell_id"].notna().sum())
    if n_hit != n_gt: print(f"[warn] {n_gt-n_hit} GT cells did not match a grid cell — check key spelling", file=sys.stderr)
    # grant basis (hierarchy / functional / ownership / public): the agent needs it to know WHICH grant a clause
    # restricts — "within the subtree" limits hierarchical grants only, "signals ONLY" limits a functional line only.
    basis_src = {"findw": ROOT / "spec/findw/policy_cell.csv", "edudw": None}[a.domain]
    g["basis"] = ""
    if a.domain == "edudw":
        # 10/31: EduDW basis lives in spec/edu/policy_cell_edu.py: GRANTS[(role, attr)] = (max_tier, basis, clause)
        sys.path.insert(0, str(ROOT / "spec/edu")); import policy_cell_edu as P
        bmap = pd.DataFrame([{"role": r, "attr": at, "basis": v[1]} for (r, at), v in P.GRANTS.items()])
        g = g.drop(columns=["basis"]).merge(bmap, on=["role", "attr"], how="left"); g["basis"] = g["basis"].fillna("")
        bc_ = g.loc[g.grant_permit, 'basis'].replace('', 'unknown').value_counts().to_dict()
        print(f"basis attached from policy_cell_edu.GRANTS ({len(P.GRANTS)} grants): {bc_}" + ("" if not bc_.get("unknown") else "  [warn] grants without basis"))
    elif basis_src.exists():
        b = pd.read_csv(basis_src)
        cols = {c.lower(): c for c in b.columns}
        rc, ac = cols.get("role"), cols.get("attr") or cols.get("attribute")
        bc = cols.get("basis") or cols.get("grant_basis")
        if rc and ac and bc:
            bmap = b[[rc, ac, bc]].dropna().drop_duplicates().rename(columns={rc: "role", ac: "attr", bc: "basis"})
            g = g.drop(columns=["basis"]).merge(bmap, on=["role", "attr"], how="left"); g["basis"] = g["basis"].fillna("")
            bc_ = g.loc[g.grant_permit, 'basis'].replace('', 'unknown').value_counts().to_dict()
            print(f"basis attached from {basis_src.name}: {bc_}" + ("" if not bc_.get("unknown") else "  [warn] grants without basis — join key mismatch"))
        else:
            print(f"[warn] {basis_src.name} has no role/attr/basis columns ({list(b.columns)}); grant table will omit basis")
    else:
        print(f"[warn] no basis source for {a.domain}; grant table will omit basis")
    # ---- 10/31: two text-grounded classes of UNLISTED cells that the D1 GT (6 mechanisms, q=1) does not label.
    # spec_deny: the organisation's own prose, SPEC:2.2-R1..R5 "Column scope of role Rk", says "= no" (explicit_no) or
    # states a bound whose outside is denied (bound: "own record only" → srel≠own; "tier 1 only" → t_req>1;
    # "tiers 1–2" → t_req 3). Role/attr codes per the legend: R1 Deposit Team staff=S_DIV, R2 call-center=C_CC,
    # R3 Head of HR=H_HR, R4 Payroll staff=F_PAY, R5 Finance Planning staff=S_ACC; payroll = {PB, PH}.
    # Transcribed, not parsed — corpus/clauses/findw.jsonl SPEC:2.2-R* is the source. A ledger entry on these cells is a
    # correct codification of an out-of-table norm (internal prose), just not one the regulatory GT counts.
    g["spec_deny"] = ""
    if a.domain == "findw":
        NO = {"S_DIV": ["LN", "FA"], "C_CC": ["AB", "LN", "RM", "FA"], "H_HR": ["CP", "TA", "AB", "LN", "RM", "FA"],
              "F_PAY": ["CP", "TA", "AB", "LN", "RM", "FA"], "S_ACC": ["CP", "TA", "AB", "LN"]}
        BOUND = {("S_DIV", "PB"): ("srel", "own"), ("S_DIV", "PH"): ("srel", "own"), ("S_DIV", "RM"): ("t_max", 1),
                 ("C_CC", "PB"): ("srel", "own"), ("C_CC", "PH"): ("srel", "own"),
                 ("S_ACC", "PB"): ("srel", "own"), ("S_ACC", "PH"): ("srel", "own"), ("S_ACC", "RM"): ("t_max", 2)}
        for r, attrs in NO.items():
            g.loc[g.role.eq(r) & g.attr.isin(attrs) & ~g.grant_permit, "spec_deny"] = "explicit_no"
        for (r, at), (kind, v) in BOUND.items():
            m = g.role.eq(r) & g.attr.eq(at) & ~g.grant_permit
            m &= (g.srel.ne(v) if kind == "srel" else g.t_req.gt(v))
            g.loc[m & g.spec_deny.eq(""), "spec_deny"] = "bound"
    # bound_implied: an unlisted cell whose (role, attr) IS listed at some other tier/relation — the hole is the
    # outside of a stated bound in the grant table itself (structure-preserving; a learner can see the bound).
    listed_pairs = set(map(tuple, g.loc[g.grant_permit, ["role", "attr"]].drop_duplicates().to_numpy()))
    g["bound_implied"] = (~g.grant_permit) & g.apply(lambda r: (r["role"], r["attr"]) in listed_pairs, axis=1)
    unl = ~g.grant_permit
    print(f"unlisted cells {int(unl.sum())}: GT closure(q=1) {int((unl & g.q.eq(1)).sum())} · spec_deny explicit_no {int(g.spec_deny.eq('explicit_no').sum())} "
          f"bound {int(g.spec_deny.eq('bound').sum())} · bound_implied(grid) {int((g.bound_implied & g.q.eq(0) & g.spec_deny.eq('')).sum())} "
          f"· remaining ungrounded {int((unl & g.q.eq(0) & g.spec_deny.eq('') & ~g.bound_implied).sum())}")
    out = ROOT / "agent/grid"; out.mkdir(parents=True, exist_ok=True)
    g.to_csv(out / f"{a.domain}_grid.csv", index=False)
    vocab = {k: sorted(g[k].unique().tolist()) for k in KEYS}
    (out / f"{a.domain}_vocab.json").write_text(json.dumps(vocab, indent=1, ensure_ascii=False))
    print(f"{a.domain}: {len(g)} cells, grant_permit {int(g.grant_permit.sum())}, oracle_permit {int(g.oracle_permit.sum())}, "
          f"closure (q=1) {int(g.q.sum())} / GT {n_gt}; vocab sizes " + ", ".join(f"{k}={len(v)}" for k, v in vocab.items()))
    print(f"wrote {out / (a.domain + '_grid.csv')}, {out / (a.domain + '_vocab.json')}")

if __name__ == "__main__":
    main()
