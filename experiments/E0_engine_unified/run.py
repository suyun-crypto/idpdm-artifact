#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E0: 정책을 인자로 받는 단일 엔진의 회귀 게이트. 난수 없음.
   같은 코드(engine/decide, engine/setlevel)에 정책만 바꿔 FinDW와 EduDW를 돌리고 legacy 저장본과 전건 대조한다.
   G1 FinDW 좌표 4,536 / 허용 1,458 / legacy 엔진 열과 전건 일치
   G2 EduDW 좌표 3,888 / 허용 1,124 / legacy 코어 열과 전건 일치
   G3 FinDW 조각 판정 41,600건 (요청자 16 × 조각 2,600, k=5): 항목 판정·최종 판정·규칙이 legacy와 전건 일치
   G4 EduDW 조각 판정 41,580건 (요청자 15 × 조각 924 × k 3종): 판정·규칙이 legacy와 전건 일치
   python experiments/E0_engine_unified/run.py"""
import csv, datetime, hashlib, json, platform, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); OUT = Path(__file__).resolve().parent
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid, admissible
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from engine.worlds.edudw import EduDWWorld
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
rd = lambda p: list(csv.DictReader(open(p, encoding="utf-8-sig")))
G, inputs = [], {}
def gate(name, ok, detail): G.append((name, bool(ok), detail)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
def wcsv(fn, rows):
    with open(OUT / fn, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)

# ── G1 FinDW 좌표 ──
pf = load_policy(ROOT / "spec/findw"); inputs["spec/findw"] = pf.hashes
grid = list(enumerate_grid(pf)); wcsv("findw_grid_engine.csv", grid)
lp = ROOT / "legacy/results/out_e7_findw/bl_full_grid.csv"; inputs[str(lp.relative_to(ROOT))] = sha(lp)
leg = {(r["role"], r["attr"], int(r["t_req"]), r["srel"], r["org_rel"]): int(r["engine"]) for r in rd(lp)}
mine = {(r["role"], r["attr"], r["t_req"], r["srel"], r["orgrel"]): r["permit"] for r in grid}
diff = [k for k in leg if mine.get(k) != leg[k]]
gate("G1a FinDW 좌표 수 4,536", len(grid) == 4536 and set(mine) == set(leg), f"{len(grid)}")
gate("G1b FinDW 허용 1,458", sum(mine.values()) == 1458, f"{sum(mine.values())}")
gate("G1c FinDW legacy 엔진과 전건 일치", not diff, f"{len(leg) - len(diff)}/{len(leg)}")

# ── G2 EduDW 좌표 ──
pe = load_policy(ROOT / "spec/edudw"); inputs["spec/edudw"] = pe.hashes
egrid = list(enumerate_grid(pe)); wcsv("edudw_grid_engine.csv", egrid)
lp = ROOT / "legacy/results/edu/out_e7/bl_full_grid.csv"; inputs[str(lp.relative_to(ROOT))] = sha(lp)
eleg = {(r["role"], r["attr"], int(r["t_req"]), r["student_rel"], r["org_rel"]): int(r["core"] == "True") for r in rd(lp)}
emine = {(r["role"], r["attr"], r["t_req"], r["srel"], r["orgrel"]): r["permit"] for r in egrid}
ediff = [k for k in eleg if emine.get(k) != eleg[k]]
gate("G2a EduDW 좌표 수 3,888", len(egrid) == 3888 and set(emine) == set(eleg), f"{len(egrid)}")
gate("G2b EduDW 허용 1,124", sum(emine.values()) == 1124, f"{sum(emine.values())}")
gate("G2c EduDW legacy 코어와 전건 일치", not ediff, f"{len(eleg) - len(ediff)}/{len(eleg)}")

# ── G3 FinDW 조각 41,600 ──
wf = FinDWWorld(); inputs["data/findw/findw_artifact.duckdb"] = sha(ROOT / "data/findw/findw_artifact.duckdb")
lp = ROOT / "legacy/results/out06/cl_eval_runs.csv"; inputs[str(lp.relative_to(ROOT))] = sha(lp)
legf = rd(lp); bad = []; rules = Counter()
pf5 = pf.with_min_group_all()   # legacy 는 R1 을 항상 적용한다. 대조에는 R1 을 켠 정책을 쓴다 (기본은 끔, 2026-11-16)
ucache = {}
for r in legf:
    u = ucache.setdefault(r["requester"], wf.requester(r["requester"])); fid = r["fragment_id"]
    ok3, _ = admissible(pf, u.role, wf.facts(u, wf.frags[fid]))
    act, rule, why = cl(pf5, wf, u, [fid], (), 5)["verdicts"][fid]; rules[rule if act == "withhold" else "release:" + rule] += 1
    if ("release" if ok3 else "withhold", act, rule) != (r["peritem_r3"], r["cl_action"], r["rule"]): bad.append((r["requester"], fid, act, rule, r["cl_action"], r["rule"]))
gate("G3a FinDW 조각 판정 41,600건", len(legf) == 41600 and len(ucache) == 16 and len(wf.frags) == 2600, f"{len(legf)} (요청자 {len(ucache)} × 조각 {len(wf.frags)})")
gate("G3b FinDW 조각 판정 legacy와 전건 일치", not bad, f"{len(legf) - len(bad)}/{len(legf)}")
gate("G3c FinDW 조각 집합 해시 f8e3611da9d8e1d8", wf.fragset_hash == "f8e3611da9d8e1d8", wf.fragset_hash)

# ── G4 EduDW 조각 41,580 ──
we = EduDWWorld()
for fn in ("students.csv", "sections.csv", "fragments.csv"): inputs["data/edudw/" + fn] = sha(ROOT / "data/edudw" / fn)
lp = ROOT / "legacy/results/edu/out_p4/closure_enum.csv"; inputs[str(lp.relative_to(ROOT))] = sha(lp)
lege = rd(lp); ebad = []; r1fire = Counter(); ecache = {}; pek = pe.with_min_group_all()
for r in lege:
    u = ecache.setdefault(r["pid"], we.requester(r["pid"])); k = int(r["k"])
    act, rule, why = cl(pek, we, u, [r["fid"]], (), k)["verdicts"][r["fid"]]
    r1fire[k] += rule == "R1"
    if (act, rule) != (r["verdict"], r["rule"]): ebad.append((r["pid"], r["fid"], k, act, rule, r["verdict"], r["rule"]))
gate("G4a EduDW 조각 판정 41,580건", len(lege) == 41580 and len(ecache) == 15 and len(we.frags) == 924, f"{len(lege)} (요청자 {len(ecache)} × 조각 {len(we.frags)} × k 3)")
gate("G4b EduDW 조각 판정 legacy와 전건 일치", not ebad, f"{len(lege) - len(ebad)}/{len(lege)}")
gate("G4c EduDW R1 발화 2/236/784 (k=2/3/5)", (r1fire[2], r1fire[3], r1fire[5]) == (2, 236, 784), f"{r1fire[2]}/{r1fire[3]}/{r1fire[5]}")
# ── G5 기본 정책(R1 끔): R1 을 켠 판정과의 차이는 R1 보류가 공개로 바뀌는 것뿐 ──
d_on = d_off = 0; other = 0
for r in legf:
    u = ucache[r["requester"]]; fid = r["fragment_id"]
    a = cl(pf5, wf, u, [fid], (), 5)["verdicts"][fid]; b = cl(pf, wf, u, [fid], (), 5)["verdicts"][fid]
    d_on += a[0] == "release"; d_off += b[0] == "release"
    if a[0] != b[0] and not (a[0] == "withhold" and a[1] == "R1" and b[0] == "release"): other += 1
gate("G5 기본 정책(R1 끔): 차이는 R1 보류 65건이 공개로 바뀌는 것뿐", pf.min_group_size == {} and other == 0 and (d_on, d_off) == (7956, 8021), f"공개 {d_on:,} → {d_off:,}, 그 밖의 차이 {other}")

ok = all(g[1] for g in G)
for name, lst in (("findw_grid", diff), ("edudw_grid", ediff), ("findw_frag", bad), ("edudw_frag", ebad)):
    if lst: print("  불일치 예:", name, lst[:5])
json.dump({"gates": [{"name": n, "pass": p, "detail": d} for n, p, d in G], "all_pass": ok,
           "findw_fragment_rule_counts": dict(rules)}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
import duckdb
code = {str(p.relative_to(ROOT)): sha(p) for p in sorted((ROOT / "engine").rglob("*.py")) if p.stat().st_size}
json.dump({"experiment": "E0_engine_unified", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "seed": None, "model": None, "k": {"findw": 5, "edudw": [2, 3, 5]}, "inputs": inputs, "code": code,
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E0:", "전부 통과" if ok else "실패"); sys.exit(0 if ok else 1)
