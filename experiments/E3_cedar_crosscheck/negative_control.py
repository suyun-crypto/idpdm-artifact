#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E3b: Cedar 검산의 대조 실험. 권한표의 칸 하나를 일부러 바꾼 표(변이)로 Cedar 정책을 만들면 원래 엔진과 불일치가 잡히는가.
   변이 30개 (시드 20261115): 상한 내림 / 상한 올림 / 칸 삭제 / 칸 추가 / 근거 유형 변경, 각 6개. 도메인 FinDW.
   변이마다 바뀐 칸의 27개 좌표를 Cedar 로 판정한다 (permit 문장은 칸 단위라 다른 좌표는 영향이 없다; 유형별 1개씩은 4,536개 전체로 확인).
   통과 조건:
     N1 항목 판정을 바꾸는 변이는 모두 Cedar(변이 표) 와 엔진(원래 표) 의 불일치 > 0  — 검사가 변이를 잡는다
        (첫 실행에서 "모든 변이"로 두었다가 2개가 실패: 공표→기능 라인으로 근거만 바꾼 변이는 항목 판정이 같은 동치 변이라 잡힐 것이 없다. 기준을 고치고 동치 변이는 따로 센다)
     N2 불일치 좌표 = 엔진(변이 표) 와 엔진(원래 표) 가 다른 좌표  — 잡힌 자리가 바뀐 자리와 정확히 같다
     N3 Cedar(변이 표) = 엔진(변이 표) 전건  — 다른 표에서도 둘이 일치한다
     N4 전체 격자로 확인한 변이에서 바뀐 칸 밖의 불일치 0
   python experiments/E3_cedar_crosscheck/negative_control.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, itertools, json, random, shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "baselines/cedar")); OUT = Path(__file__).resolve().parent
import table_to_cedar as T, cedar_eval as CE
from engine.decide.policy import load_policy
from engine.decide.core import decide_coord
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
SEED = 20261115; rng = random.Random(SEED); sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
SPEC = ROOT / "spec/findw"; base = load_policy(SPEC)
cells = list(csv.DictReader(open(SPEC / "policy_cell.csv", encoding="utf-8")))
have = {(c["role"], c["attr"]) for c in cells}; bases = sorted(base.basis_kinds)
absent = sorted(set(itertools.product(base.roles, base.attrs)) - have)
ax = base.axes; coords27 = lambda r, at: [(r, at, t, s, o) for t in ax["tiers"] for s in ax["srel"] for o in ax["orgrel"]]
allcoords = [(r, at, t, s, o) for r in base.roles for at in base.attrs for t in ax["tiers"] for s in ax["srel"] for o in ax["orgrel"]]
def mutants():
    out = []
    down = rng.sample([c for c in cells if int(c["max_tier"]) > 1], 6); up = rng.sample([c for c in cells if int(c["max_tier"]) < 3], 6)
    drop = rng.sample(cells, 6); add = rng.sample(absent, 6); chg = rng.sample(cells, 6)
    for c in down: out.append(("tier_down", c["role"], c["attr"], {**c, "max_tier": str(int(c["max_tier"]) - 1)}))
    for c in up: out.append(("tier_up", c["role"], c["attr"], {**c, "max_tier": str(int(c["max_tier"]) + 1)}))
    for c in drop: out.append(("drop", c["role"], c["attr"], None))
    for r, at in add: out.append(("add", r, at, dict(role=r, attr=at, basis=rng.choice(bases), max_tier=str(rng.choice([1, 2, 3])), exception_kind="", clause="MUTANT")))
    for c in chg: out.append(("basis_change", c["role"], c["attr"], {**c, "basis": rng.choice([b for b in bases if b != c["basis"]])}))
    return out
rows, full_done, G = [], set(), []
for i, (kind, role, attr, new) in enumerate(mutants()):
    d = Path(tempfile.mkdtemp(prefix="mut_")); 
    for fn in ("policy_attr.csv", "policy_clearance.csv", "policy_rules.json"): shutil.copyfile(SPEC / fn, d / fn)
    mc = [c for c in cells if (c["role"], c["attr"]) != (role, attr)] + ([new] if new else [])
    with open(d / "policy_cell.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(cells[0]), lineterminator="\n"); w.writeheader(); w.writerows(mc)
    T.convert("findw", d / "gen", spec=d); mp = load_policy(d)
    okv, _ = CE.validate(a.cedar, d / "gen/findw.cedar", d / "gen/findw.cedarschema")
    full = kind not in full_done; full_done.add(kind)
    cs = allcoords if full else coords27(role, attr)
    dec = CE.authorize(a.cedar, d / "gen/findw.cedar", d / "gen/findw.cedarschema", d / "gen/findw.entities.json", cs)
    ced = [x[0] == "ALLOW" for x in dec]; err = sum(x[0] == "ERROR" for x in dec)
    e0 = [decide_coord(base, *c)[0] for c in cs]; e1 = [decide_coord(mp, *c)[0] for c in cs]
    caught = {c for c, x, y in zip(cs, ced, e0) if x != y}; changed = {c for c, x, y in zip(cs, e1, e0) if x != y}
    outside = sum(1 for c in caught if (c[0], c[1]) != (role, attr))
    rows.append(dict(mutant=i, kind=kind, role=role, attr=attr, new_basis=new["basis"] if new else "", new_max_tier=new["max_tier"] if new else "",
                     scope="full_grid" if full else "cell_27", coords=len(cs), validate=int(okv), errors=err, cedar_vs_original_engine_disagree=len(caught),
                     engine_changed=len(changed), same_coords=int(caught == changed), cedar_eq_mutant_engine=int(ced == e1), disagree_outside_cell=outside))
    print(rows[-1], flush=True)
with open(OUT / "negative_control.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
def gate(name, ok, detail): G.append((name, bool(ok), detail)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
gate("N0 변이 30개, 정책 검증 통과, 판정 오류 0", len(rows) == 30 and all(r["validate"] and not r["errors"] for r in rows), f"{len(rows)}개")
eq = [r for r in rows if r["engine_changed"] == 0]; ne = [r for r in rows if r["engine_changed"] > 0]
gate("N1 판정을 바꾸는 변이는 모두 잡힘", all(r["cedar_vs_original_engine_disagree"] > 0 for r in ne) and len(ne) >= 25,
     f"{sum(r['cedar_vs_original_engine_disagree'] > 0 for r in ne)}/{len(ne)} (불일치 좌표 수 최소 {min(r['cedar_vs_original_engine_disagree'] for r in ne)} 최대 {max(r['cedar_vs_original_engine_disagree'] for r in ne)}); 판정이 같은 동치 변이 {len(eq)}개: {[(r['kind'], r['role'], r['attr'], r['new_basis']) for r in eq]}")
gate("N1b 동치 변이에서는 불일치 0 (거짓 경보 없음)", all(r["cedar_vs_original_engine_disagree"] == 0 for r in eq), f"{len(eq)}개")
gate("N2 잡힌 좌표 = 바뀐 좌표", all(r["same_coords"] for r in rows), f"{sum(r['same_coords'] for r in rows)}/30")
gate("N3 Cedar(변이 표) = 엔진(변이 표)", all(r["cedar_eq_mutant_engine"] for r in rows), f"{sum(r['cedar_eq_mutant_engine'] for r in rows)}/30")
fg = [r for r in rows if r["scope"] == "full_grid"]
gate("N4 전체 격자 변이에서 바뀐 칸 밖 불일치 0", len(fg) == 5 and all(r["disagree_outside_cell"] == 0 for r in fg), f"전체 격자 {len(fg)}개")
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d} for n, p, d in G], "all_pass": ok}, open(OUT / "negative_control_gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E3b_cedar_negative_control", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": SEED, "model": None,
           "inputs": {f"spec/findw/{fn}": sha(SPEC / fn) for fn in ("policy_cell.csv", "policy_rules.json", "policy_attr.csv", "policy_clearance.csv")},
           "cedar_binary_sha256": sha(a.cedar), "code": {p: sha(ROOT / p) for p in ("baselines/cedar/table_to_cedar.py", "baselines/cedar/cedar_eval.py", "engine/decide/core.py", "engine/decide/policy.py")}},
          open(OUT / "negative_control_manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E3b:", "전부 통과" if ok else "게이트 실패"); sys.exit(0 if ok else 1)
