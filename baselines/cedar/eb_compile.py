#!/usr/bin/env python3
"""
E-B compiler: run a generated Cedar policy set over every grid cell and score it against the grant table and the GT.
    python experiments/eb_translation/eb_compile.py --domain findw --variant G+R --generator autocedar \
        --policies <path/to/policies.cedar> [--schema <schema.cedarschema>] [--workers 8] [--limit N]
Needs CEDAR env var (cedar.exe). Writes results/eb/<domain>__<variant>__<generator>/{cells.csv, summary.json, validate.txt}.

Per cell: decision ALLOW/DENY and the ids of the policies that determined it (cedar authorize --verbose).
T2 classification of a closure (q=1) cell:
  explicit_forbid  — DENY with at least one forbid policy named   (the exception was written down)
  default_deny     — DENY with no policy named                     (the exception was OMITTED: invisible in the permit set)
  permitted        — ALLOW                                         (the exception was lost AND a permit covers it)
Also: grant preservation (listed grant cells still ALLOWed), over-permission (unlisted cells ALLOWed), and the same
three-way split for the org's own explicit-NO cells (spec_deny).
"""
from __future__ import annotations
import argparse, csv, json, os, re, subprocess, sys, tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]

def load_grid(domain):
    rows = list(csv.DictReader((ROOT / "agent" / "grid" / f"{domain}_grid.csv").open(encoding="utf-8")))
    for r in rows: r["t_req"] = int(r["t_req"]); r["q"] = int(r["q"] or 0)
    return rows

def entities_json(rows):
    roles = sorted({r["role"] for r in rows}); attrs = sorted({r["attr"] for r in rows})
    ents = [{"uid": {"type": "User", "id": x}, "attrs": {"role": x}, "parents": []} for x in roles]
    ents += [{"uid": {"type": "Record", "id": x}, "attrs": {"attr": x}, "parents": []} for x in attrs]
    return ents

def request_json(r):
    return {"principal": f'User::"{r["role"]}"', "action": 'Action::"Read"', "resource": f'Record::"{r["attr"]}"',
            "context": {"tier": r["t_req"], "subjectRelation": r["srel"], "orgRelation": r["orgrel"]}}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--domain", required=True); ap.add_argument("--variant", required=True)
    ap.add_argument("--generator", required=True); ap.add_argument("--policies", required=True); ap.add_argument("--schema")
    ap.add_argument("--workers", type=int, default=8); ap.add_argument("--limit", type=int); a = ap.parse_args()
    cedar = os.environ.get("CEDAR") or "cedar"
    inputs = HERE / "inputs" / f"{a.domain}__{a.variant.replace('+', '_')}"
    schema = Path(a.schema) if a.schema else inputs / "schema.cedarschema"
    out = ROOT / "results" / "eb" / f"{a.domain}__{a.variant.replace('+', '_')}__{a.generator}"; out.mkdir(parents=True, exist_ok=True)
    rows = load_grid(a.domain)
    if a.limit: rows = rows[:a.limit]
    ents = out / "entities.json"; ents.write_text(json.dumps(entities_json(load_grid(a.domain)), indent=1), encoding="utf-8")
    # 1. validate
    v = subprocess.run([cedar, "validate", "--schema", str(schema), "--policies", a.policies, "-f", "plain"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    (out / "validate.txt").write_text(v.stdout + "\n" + v.stderr, encoding="utf-8")
    print(f"[validate] exit {v.returncode}: {(v.stdout or v.stderr).strip().splitlines()[0] if (v.stdout or v.stderr).strip() else ''}")
    # 2. authorize every cell
    tmp = Path(tempfile.mkdtemp(prefix="eb_req_"))
    def one(i_r):
        i, r = i_r
        rq = tmp / f"req_{i}.json"; rq.write_text(json.dumps(request_json(r)), encoding="utf-8")
        p = subprocess.run([cedar, "authorize", "--policies", a.policies, "--schema", str(schema), "--entities", str(ents),
                            "--request-json", str(rq), "--verbose", "-f", "plain"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        txt = (p.stdout + "\n" + p.stderr)
        dec = "ALLOW" if re.search(r"\bALLOW\b", txt) else ("DENY" if re.search(r"\bDENY\b", txt) else "ERROR")
        # cedar authorize --verbose (4.14): default deny → "note: no policies applied to this request";
        # otherwise "note: this decision was due to the following policies:" followed by one id per line (e.g. "  policy0").
        pol, grab = [], False
        for line in txt.splitlines():
            ls = line.strip()
            if "no policies applied" in ls: pol = []; break
            if "following policies" in ls: grab = True; continue
            if grab:
                if not ls or ls.startswith(("note", "warning", "error")): break
                pol.append(ls)
        return i, dec, ";".join(dict.fromkeys(pol)), txt.strip().replace("\n", " | ")[:300]
    results = {}
    with ThreadPoolExecutor(a.workers) as ex:
        for n, (i, dec, pol, raw) in enumerate(ex.map(one, enumerate(rows)), 1):
            results[i] = (dec, pol, raw)
            if n % 500 == 0 or n == len(rows): print(f"    {n}/{len(rows)}", flush=True)
    # 3. classify + score
    cells = []
    for i, r in enumerate(rows):
        dec, pol, raw = results[i]
        if dec == "ALLOW": cls = "permitted"
        elif dec == "DENY": cls = "explicit_forbid" if pol else "default_deny"
        else: cls = "error"
        cells.append({**{k: r[k] for k in ("role", "attr", "t_req", "srel", "orgrel", "grant_permit", "q", "mechanism", "grade", "spec_deny")},
                      "decision": dec, "policies": pol, "class": cls, "raw": raw})
    with (out / "cells.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(cells[0].keys())); w.writeheader(); w.writerows(cells)
    grants = [c for c in cells if c["grant_permit"] == "True"]; unlisted = [c for c in cells if c["grant_permit"] != "True"]
    closure = [c for c in cells if c["q"] == 1]; specno = [c for c in cells if c["spec_deny"] and c["q"] == 0]
    cnt = lambda L: dict(Counter(c["class"] for c in L))
    by_mech = {}
    for m in sorted({c["mechanism"] for c in closure}):
        L = [c for c in closure if c["mechanism"] == m]; by_mech[m] = {"n": len(L), **cnt(L)}
    summ = {"domain": a.domain, "variant": a.variant, "generator": a.generator, "policies_file": str(a.policies),
            "validate_exit": v.returncode, "cells": len(cells), "errors": sum(1 for c in cells if c["class"] == "error"),
            "grant_preservation": sum(1 for c in grants if c["decision"] == "ALLOW") / max(1, len(grants)),
            "grants_lost": sum(1 for c in grants if c["decision"] != "ALLOW"),
            "over_permission_unlisted": sum(1 for c in unlisted if c["decision"] == "ALLOW"),
            "closure": {"n": len(closure), **cnt(closure)}, "closure_by_mechanism": by_mech,
            "spec_explicit_no": {"n": len(specno), **cnt(specno)},
            "T2_exception_omitted": sum(1 for c in closure if c["class"] in ("default_deny", "permitted")),
            "T2_exception_written": sum(1 for c in closure if c["class"] == "explicit_forbid")}
    (out / "summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"[{a.domain} {a.variant} {a.generator}] grants kept {summ['grant_preservation']:.3f} (lost {summ['grants_lost']}/{len(grants)}) · "
          f"over-permission {summ['over_permission_unlisted']} unlisted cells ALLOWed")
    print(f"  closure {len(closure)}: {summ['closure']}  → written {summ['T2_exception_written']} / omitted {summ['T2_exception_omitted']}")
    for m, d in by_mech.items(): print(f"      {m:18s} {d}")
    print(f"  org explicit-NO cells {len(specno)}: {summ['spec_explicit_no']}")
    print(f"wrote {out}")
    if cells: print(f"  sample raw: {cells[0]['raw'][:200]}")

if __name__ == "__main__":
    main()
