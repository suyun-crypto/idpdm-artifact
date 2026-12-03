#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""legacy에서 파생 표를 뽑아 spec/, data/ 에 둔다. 판정 코드는 가져오지 않는다(데이터만).
   - spec/findw/policy_attr.csv, policy_clearance.csv   ← legacy DB
   - spec/edudw/policy_cell.csv, policy_attr.csv         ← legacy/src/edu/policy_cell_edu.py 의 GRANTS, ATTRS
   - data/findw/findw_artifact.duckdb, data/edudw/*.csv, data/queries/template/*, data/org/dim_org.csv  ← 사본
   - spec/findw/policy_cell.csv(05.diagnosis 이관본)가 legacy DB의 policy_cell 과 같은지 단언
   MIGRATION_MANIFEST.csv 에 'derived' 행으로 덧붙인다."""
import csv, hashlib, runpy, shutil, sys
from pathlib import Path
import duckdb
ROOT = Path(__file__).resolve().parents[1]; L = ROOT / "legacy"
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
out = []
def wcsv(path, header, rows, src, note):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(header); w.writerows(rows)
    out.append(["derived", src, path.relative_to(ROOT).as_posix(), sha(path), path.stat().st_size, note])
def cp(src, dst, note):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or sha(dst) != sha(src): shutil.copyfile(src, dst)
    assert sha(dst) == sha(src)
    out.append(["copy", src.relative_to(ROOT).as_posix(), dst.relative_to(ROOT).as_posix(), sha(dst), dst.stat().st_size, note])
con = duckdb.connect(str(L / "data/findw_artifact.duckdb"), read_only=True)
db = "legacy/data/findw_artifact.duckdb"
wcsv(ROOT / "spec/findw/policy_attr.csv", ["attr", "attr_name", "subject_type", "source"],
     con.execute("SELECT attr, attr_name, subject_type, source FROM policy_attr ORDER BY attr").fetchall(), db + "#policy_attr", "속성 12종과 주체 유형")
wcsv(ROOT / "spec/findw/policy_clearance.csv", ["role", "clearance", "clause", "rationale"],
     con.execute("SELECT role_id, clearance, clause, rationale FROM policy_clearance ORDER BY role_id").fetchall(), db + "#policy_clearance", "역할별 인가 수준")
wcsv(ROOT / "data/org/dim_org.csv", ["org_id", "org_name", "org_level", "parent_id", "org_path", "district_id"],
     con.execute("SELECT org_id, org_name, org_level, parent_id, org_path, district_id FROM dim_org ORDER BY org_id").fetchall(), db + "#dim_org", "조직 노드 115개")
dbcells = {(r[0], r[1]): (r[3], int(r[2])) for r in con.execute("SELECT role_id, attr, max_tier, basis FROM policy_cell").fetchall()}
csvcells = {(r["role"], r["attr"]): (r["basis"], int(r["max_tier"])) for r in csv.DictReader(open(ROOT / "spec/findw/policy_cell.csv", encoding="utf-8"))}
assert dbcells == csvcells and len(csvcells) == 85, "spec/findw/policy_cell.csv 가 legacy DB의 policy_cell 과 다르다"
print("[PASS] FinDW 권한표 CSV = legacy DB policy_cell (85칸)")
P = runpy.run_path(str(L / "src/edu/policy_cell_edu.py"))
src = "legacy/src/edu/policy_cell_edu.py"
wcsv(ROOT / "spec/edudw/policy_cell.csv", ["role", "attr", "basis", "max_tier", "exception_kind", "clause"],
     [[r, a, b, t, "", c] for (r, a), (t, b, c) in sorted(P["GRANTS"].items())], src + "#GRANTS", "EduDW 권한표 77칸")
wcsv(ROOT / "spec/edudw/policy_attr.csv", ["attr", "attr_name", "subject_type", "source"],
     [[a[0], a[1], "student", f"{a[2]}; {a[3]}"] for a in P["ATTRS"]], src + "#ATTRS", "EduDW 속성 12종 (주체는 모두 학생)")
assert len(P["GRANTS"]) == 77
cp(L / "data/findw_artifact.duckdb", ROOT / "data/findw/findw_artifact.duckdb", "FinDW 조각 2,600개와 조직·직원 (읽기 전용으로 사용)")
for fn in ("students.csv", "sections.csv", "fragments.csv"):
    cp(L / "results/edu/out_p2" / fn, ROOT / "data/edudw" / fn, "EduDW 합성 코퍼스 (seed 20260820)")
cp(L / "data/query_set_v2.csv", ROOT / "data/queries/template/query_set_v2.csv", "기존 템플릿 질의 559개 (정답 열은 엔진이 만든 저장본)")
cp(L / "results/parser_out.jsonl", ROOT / "data/queries/template/parser_out_legacy.jsonl", "저장된 파서 출력 559건")
mf = ROOT / "MIGRATION_MANIFEST.csv"
rows = [r for r in csv.reader(open(mf, encoding="utf-8"))]
keep = [r for r in rows if r[0] not in ("derived", "copy")]
with open(mf, "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(keep + out)
print(f"파생·사본 {len(out)}건 기록")
