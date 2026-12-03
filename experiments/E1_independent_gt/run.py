#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E1: 독립 정답 경로의 확인과 기존 질의 559개의 재판정. 난수 없음.
   A. 코드 비공유 확인 (정적 검사)
   B. 05.diagnosis 격자 대 새 엔진: FinDW 4,536, EduDW 3,888 전건 대조
   C. 질의 559개: 대상 조각의 정답을 독립 경로로 다시 판정해 저장본(gt_peritem_permit, gt_cl_action)과 대조
   불일치는 고치지 않고 그대로 보고한다."""
import ast, csv, datetime, hashlib, json, platform, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); OUT = Path(__file__).resolve().parent
from oracle.grid_oracle import GridOracle, FinDWOracle
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
G = []
def gate(name, ok, detail): G.append((name, bool(ok), detail)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")

# ── A. 코드 비공유 ──
def imports(p):
    mods = set()
    for n in ast.walk(ast.parse(Path(p).read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import): mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module: mods.add(n.module.split(".")[0])
    return mods
orc = {p.name: imports(p) for p in (ROOT / "oracle").glob("*.py")}
eng = {str(p.relative_to(ROOT)): imports(p) for p in (ROOT / "engine").rglob("*.py")}
prov = {p.name: imports(p) for p in (ROOT / "oracle/provenance").glob("*.py")}
gate("A1 oracle/ 가 engine·legacy 를 가져오지 않음", all(not (m & {"engine", "legacy"}) for m in orc.values()), json.dumps({k: sorted(v) for k, v in orc.items()}))
gate("A2 engine/ 이 oracle·legacy 를 가져오지 않음", all(not (m & {"oracle", "legacy"}) for m in eng.values()), f"{len(eng)}개 파일")
txt = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "oracle/provenance").glob("*.py"))
legacy_refs = [s for s in ("06_derivation", "09_decide", "e7_findw_run", "admissible") if s in txt]
gate("A3 격자 생성 코드(e4_core, build_grid)가 legacy 엔진 코드를 참조하지 않음", not legacy_refs, f"참조 {legacy_refs}; build_grid 가져오기 {sorted(prov['build_grid.py'])}")
edu_from_legacy = "results_legacy/idpdm/edu_out_e7/bl_full_grid.csv" in txt
print(f"  [INFO] EduDW 격자는 legacy 산출물(bl_full_grid.csv)을 읽어 만든 것: {edu_from_legacy}")

# ── B. 격자 대 새 엔진 ──
def eng_grid(fn): return list(csv.DictReader(open(ROOT / "experiments/E0_engine_unified" / fn, encoding="utf-8")))
gf, ge = GridOracle("findw"), GridOracle("edudw")
SM = {"own": "own", "other": "same_unit", "none": "none"}   # legacy 격자의 other = 05.diagnosis 격자의 same_unit
ef = {(r["role"], r["attr"], int(r["t_req"]), SM[r["srel"]], r["orgrel"]): r["permit"] == "1" for r in eng_grid("findw_grid_engine.csv")}
ee = {(r["role"], r["attr"], int(r["t_req"]), r["srel"], r["orgrel"]): r["permit"] == "1" for r in eng_grid("edudw_grid_engine.csv")}
df = [k for k in gf.rows if ef.get(k) != gf.rows[k]]; de = [k for k in ge.rows if ee.get(k) != ge.rows[k]]
gate("B1 FinDW 격자 4,536 / 허용 1,458", len(gf.rows) == 4536 and sum(gf.rows.values()) == 1458, f"{len(gf.rows)} / {sum(gf.rows.values())}")
gate("B2 FinDW 격자 = 새 엔진 전건", set(ef) == set(gf.rows) and not df, f"{len(gf.rows) - len(df)}/{len(gf.rows)}")
gate("B3 EduDW 격자 3,888 / 허용 1,124", len(ge.rows) == 3888 and sum(ge.rows.values()) == 1124, f"{len(ge.rows)} / {sum(ge.rows.values())}")
gate("B4 EduDW 격자 = 새 엔진 전건", set(ee) == set(ge.rows) and not de, f"{len(ge.rows) - len(de)}/{len(ge.rows)}")

# ── C. 질의 559개 재판정 ──
O = FinDWOracle()
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
rows, c = [], Counter()
for q in qs:
    fid = q["target_fragment_ids"]; assert "|" not in fid and "," not in fid and fid in O.frag, (q["query_id"], fid)
    e = O.entitled(q["persona"], fid); role, attr, tier, srel, orgrel = e["coord"]
    stored_item, stored_cl = q["gt_peritem_permit"] == "1", q["gt_cl_action"] == "release"
    coord_ok = (attr == q["attr"] and tier == int(q["t_req"]))
    c["n"] += 1; c["coord_matches_query_cols"] += coord_ok
    if e["covered_by_grid"]:
        c["grid_covered"] += 1; c["layer1_eq_stored_item"] += e["layer1"] == stored_item
        if e["layer1"] != stored_item: c["layer1_ne_cls_explains"] += (e["layer1"] and not e["cls_ok"] and not stored_item)
    else: c["grid_uncovered(STAFF)"] += 1
    c["full_eq_stored_item"] += e["entitled"] == stored_item
    c["stored_cl_release"] += stored_cl; c["full_entitled"] += e["entitled"]
    c["cl_release_but_not_entitled"] += stored_cl and not e["entitled"]
    c["entitled_but_cl_withhold"] += e["entitled"] and not stored_cl
    rows.append(dict(query_id=q["query_id"], persona=q["persona"], fragment=fid, role=role, attr=attr, tier=tier, srel=srel, orgrel=orgrel,
                     grid_permit="" if e["layer1"] is None else int(e["layer1"]), cls_ok=int(e["cls_ok"]), indep_entitled=int(e["entitled"]),
                     stored_peritem=int(stored_item), stored_cl_action=q["gt_cl_action"], stored_cl_rule=q["gt_cl_rule"]))
with open(OUT / "requery_559.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
div = Counter(r["stored_cl_rule"] for r in rows if r["indep_entitled"] and r["stored_cl_action"] == "withhold")
gate("C1 질의 559개, 대상 조각 1개씩", c["n"] == 559, str(c["n"]))
gate("C2 대상 조각의 속성·tier = 질의의 속성·tier 열", c["coord_matches_query_cols"] == 559, f"{c['coord_matches_query_cols']}/559")
gate("C3 독립 판정(격자+분류+일반 직원) = 저장된 항목별 정답", c["full_eq_stored_item"] == 559, f"{c['full_eq_stored_item']}/559")
gate("C4 저장된 최종 정답이 공개인데 독립 판정이 무자격인 질의 0", c["cl_release_but_not_entitled"] == 0, str(c["cl_release_but_not_entitled"]))
gate("C5 자격은 있으나 저장된 최종 정답이 보류인 질의 = 9 (R1 6, R2-diff 3)", c["entitled_but_cl_withhold"] == 9 and dict(div) == {"R1": 6, "R2-diff": 3}, f"{c['entitled_but_cl_withhold']} {dict(div)}")
print("  집계:", dict(c))
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d} for n, p, d in G], "all_pass": ok, "counts": dict(c),
           "edudw_grid_is_copy_of_legacy_output": edu_from_legacy}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E1_independent_gt", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "model": None,
           "inputs": {p: sha(ROOT / p) for p in ("oracle/grid/findw_grid.csv", "oracle/grid/edudw_grid.csv", "data/queries/template/query_set_v2.csv",
                      "data/findw/findw_artifact.duckdb", "spec/findw/policy_cell.csv", "spec/findw/policy_clearance.csv", "spec/findw/policy_rules.json",
                      "experiments/E0_engine_unified/findw_grid_engine.csv", "experiments/E0_engine_unified/edudw_grid_engine.csv")},
           "code": {"oracle/grid_oracle.py": sha(ROOT / "oracle/grid_oracle.py")}, "versions": {"python": platform.python_version()}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E1:", "전부 통과" if ok else "게이트 실패 있음"); sys.exit(0 if ok else 1)
