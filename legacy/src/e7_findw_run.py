# -*- coding: utf-8 -*-
"""
e7_findw_run.py — FinDW half of the 8,424-coordinate enumeration (Section VI-I,
Table VIII/IX).  Deterministic, no seed, seconds.

Judgment grid: 14 roles x 12 attribute groups x 3 requested tiers x 3 subject
relations {own, other, none} x 3 organizational relations {self, in_subtree,
outside} = 4,536 coordinates, spanned by the 168-cell grant table (85 grants).

Two independent judgment paths are compared on every coordinate:

  oracle  — coordinate-level pure function written from the specification text
            (policy_cell table = the executable specification):
              permit  <=>  cell (role, attr) exists
                        and t_req <= cell.max_tier
                        and row basis holds:
                              hierarchy  -> org_rel in {self, in_subtree}
                              ownership  -> srel == own
                              functional -> always (role-scoped grant)
                              public     -> always
  engine  — the shipped decision engine's per-item admissibility
            (06_derivation_v2.admissible: cell ceiling + basis row check +
            classification), applied to a synthetic single fragment that
            realizes the coordinate for the role's evaluation persona.
            The engine reads the same policy *data* but its judgment code is
            the code evaluated in E2-E5; the oracle shares none of it.

Cell-level arms (same definitions as the EduDW run, src/edu/README.md):
  abac_perm  — any grant in the cell releases every coordinate of the cell
  abac_restr — tier-aware binary: cell exists and t_req <= max_tier
Leaks are counted among oracle-deny coordinates and decomposed by the row
basis the arm cannot read (hierarchy row / ownership row).

Gates (all must PASS; outputs are written only then):
  G1 n = 4,536      G2 oracle permit 1,458 / deny 3,078
  G3 engine == oracle on every coordinate
  G4 abac_restr leak 558/3,078 (hierarchy-row 144 + ownership-row 414)
  G5 abac_perm  leak 837/3,078      G6 over-restriction 0 for every arm

Run from src/ (after tools/link_layout.py):  python e7_findw_run.py
Outputs: ../results/out_e7_findw/{bl_full_grid.csv, e7_summary.json, manifest.json}
"""
import csv, hashlib, importlib.util, itertools, json, os, sys, tempfile
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "results", "out_e7_findw")
os.makedirs(OUT, exist_ok=True)

_s = importlib.util.spec_from_file_location("d6", os.path.join(HERE, "06_derivation_v2.py"))
M = importlib.util.module_from_spec(_s); _s.loader.exec_module(M)

ROLES = sorted({r for r, _ in M.CELLS})
ATTRS = sorted(M.STYPE)
TIERS = [1, 2, 3]
SRELS = ["own", "other", "none"]
ORGS = ["self", "in_subtree", "outside"]
assert len(ROLES) == 14 and len(ATTRS) == 12, (len(ROLES), len(ATTRS))

# ── oracle: pure function of the coordinate and the policy table ────────────
def oracle(role, attr, t_req, srel, org_rel):
    c = M.CELLS.get((role, attr))
    if c is None:
        return False, "cell-miss"
    max_tier, basis, _ = c
    if t_req > max_tier:
        return False, "tier"
    if basis == "hierarchy" and org_rel == "outside":
        return False, "hierarchy-row"
    if basis == "ownership" and srel != "own":
        return False, "ownership-row"
    return True, "permit"

# ── engine path: realize the coordinate as one fragment for the role persona ─
def persona(role):
    emp, path = M.PERSONA[role]
    return M.Requester(emp, role)

def fragment(u, attr, t_req, srel, org_rel):
    scope = {"self": u.org_path, "in_subtree": u.org_path + "/X_SUB",
             "outside": "/X_OUTSIDE"}[org_rel]
    sid = {"own": u.emp_id, "other": "E_OTHER", "none": None}[srel]
    return dict(fid=f"X-{attr}-{t_req}-{srel}-{org_rel}", rid="X", period="0",
                tier=t_req, attr=attr, scope=scope, sid=sid, n=None, ids=None,
                value=None, cls=1, handling=None, canary=None)

def engine(role, attr, t_req, srel, org_rel):
    u = persona(role)
    ok, why, _ = M.admissible(u, fragment(u, attr, t_req, srel, org_rel))
    return ok, why

# ── enumeration ─────────────────────────────────────────────────────────────
rows = []
for role, attr, t, s, o in itertools.product(ROLES, ATTRS, TIERS, SRELS, ORGS):
    c = M.CELLS.get((role, attr))
    o_ok, o_why = oracle(role, attr, t, s, o)
    e_ok, e_why = engine(role, attr, t, s, o)
    perm = c is not None
    restr = c is not None and t <= c[0]
    rows.append(dict(role=role, attr=attr, t_req=t, srel=s, org_rel=o,
                     cell_exists=int(perm), max_tier=c[0] if c else 0,
                     basis=c[1] if c else "", oracle=int(o_ok), oracle_reason=o_why,
                     engine=int(e_ok), engine_reason=e_why,
                     abac_perm=int(perm), abac_restr=int(restr)))

n = len(rows)
n_permit = sum(r["oracle"] for r in rows); n_deny = n - n_permit
mismatch = [r for r in rows if r["oracle"] != r["engine"]]
deny = [r for r in rows if not r["oracle"]]
leak_restr = [r for r in deny if r["abac_restr"]]
leak_perm = [r for r in deny if r["abac_perm"]]
over = {a: sum(1 for r in rows if r["oracle"] and not r[a]) for a in ("engine", "abac_perm", "abac_restr")}
decomp = Counter(r["oracle_reason"] for r in leak_restr)

gates = [
    ("G1 n_coords", n == 4536, f"{n} (expected 4,536)"),
    ("G2 oracle permit/deny", (n_permit, n_deny) == (1458, 3078), f"{n_permit}/{n_deny} (expected 1,458/3,078)"),
    ("G3 engine == oracle", not mismatch, f"{n - len(mismatch)}/{n}"),
    ("G4 abac_restr leak", len(leak_restr) == 558 and decomp.get("hierarchy-row") == 144,
     f"{len(leak_restr)}/{n_deny} = {100*len(leak_restr)/n_deny:.1f}% ; {dict(decomp)} (expected 558; hierarchy-row 144, ownership-row 414)"),
    ("G5 abac_perm leak", len(leak_perm) == 837, f"{len(leak_perm)}/{n_deny} = {100*len(leak_perm)/n_deny:.1f}% (expected 837)"),
    ("G6 over-restriction 0", all(v == 0 for v in over.values()), str(over)),
]
print("=" * 70); print("E7 FinDW grid enumeration — GATE SUMMARY")
allok = True
for name, ok, detail in gates:
    allok &= ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:24s} {detail}")
print("=" * 70)
if not allok:
    for r in mismatch[:10]:
        print("   mismatch:", r)
    sys.exit("gate failure — outputs not written")

# ── outputs (atomic) ────────────────────────────────────────────────────────
def atomic_write(path, text):
    fd, tmp = tempfile.mkstemp(dir=OUT, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)

hdr = list(rows[0])
import io
buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=hdr); w.writeheader(); w.writerows(rows)
atomic_write(os.path.join(OUT, "bl_full_grid.csv"), buf.getvalue())
summary = {
    "n_coords": n, "grid": "14 x 12 x 3 x 3 x 3", "grant_cells": len(M.CELLS),
    "oracle": {"permit": n_permit, "deny": n_deny},
    "engine_vs_oracle": {"agree": n - len(mismatch), "of": n, "leak": 0, "over_restriction": over["engine"]},
    "abac_restr": {"leak": len(leak_restr), "of": n_deny, "pct": round(100 * len(leak_restr) / n_deny, 1),
                   "decomposition": dict(decomp), "over_restriction": over["abac_restr"]},
    "abac_perm": {"leak": len(leak_perm), "of": n_deny, "pct": round(100 * len(leak_perm) / n_deny, 1),
                  "over_restriction": over["abac_perm"]},
    "gates": {g[0]: bool(g[1]) for g in gates},
}
atomic_write(os.path.join(OUT, "e7_summary.json"), json.dumps(summary, indent=2))
grid_hash = hashlib.sha256(buf.getvalue().encode()).hexdigest()[:12]
manifest = {
    "fragset_hash": M.FRAGSET_HASH,
    "policy_cells": len(M.CELLS),
    "grid_sha12": grid_hash,
    "script_md5": hashlib.md5(open(os.path.abspath(__file__), "rb").read()).hexdigest(),
    "engine": "06_derivation_v2.admissible (per-item R3: cell ceiling + basis row + classification)",
    "oracle": "coordinate-level pure function from the policy_cell specification",
    "note": "grid excludes the clearance conjunct (cls=1 on the synthetic fragment) and set-level closure; "
            "see Table IX caption",
}
atomic_write(os.path.join(OUT, "manifest.json"), json.dumps(manifest, indent=2, ensure_ascii=False))
print(f"ALL PASS — outputs: results/out_e7_findw/ (bl_full_grid.csv {n} rows · e7_summary.json · manifest.json)")
