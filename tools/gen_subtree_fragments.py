#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""하위 조직을 포함한 조직 단위(10명 이상)의 급여 조각과 그 부분집합 조각을 만든다 (급여, 2018-01). 난수 없음. 기존 조각 DB는 고치지 않는다.
   2026-11-16 결정: 하위 조직을 포함한 단위(지역본부와 관할 지점, 본부와 소속 부·팀, 전행)도 조직도의 단위로 본다.
   단위 조각    kind=unit    조직 노드와 그 하위 조직 전체의 인건비 (tier 2, 전행은 tier 1). 하위 포함 인원이 MIN_N 명 이상인 노드만.
   부분집합 조각 kind=subset  단위 × 성별, 단위 × 입사 시기(1989년 이전 / 1990년 이후). tools/gen_subset_fragments.py 와 같은 두 조건. 단위 전체와 같은 부분집합은 만들지 않는다.
   python tools/gen_subtree_fragments.py  →  data/findw/subtree_fragments_pb.csv"""
import csv
from pathlib import Path
import duckdb
ROOT = Path(__file__).resolve().parents[1]; OUT = ROOT / "data/findw/subtree_fragments_pb.csv"; CUT = "1990-01-01"; MIN_N = 10


def build(out=OUT):
    con = duckdb.connect(str(ROOT / "data/findw/findw_artifact.duckdb"), read_only=True)
    orgs = con.execute("SELECT org_path, org_name, org_level, parent_id IS NULL FROM dim_org ORDER BY org_path").fetchall()
    emp = con.execute(f"""SELECT o.org_path, e.emp_id, e.gender, CASE WHEN e.hire_date < DATE '{CUT}' THEN 'early' ELSE 'late' END, p.base_salary
        FROM dim_employee e JOIN dim_org o USING(org_id) JOIN fact_payroll p USING(emp_id) WHERE p.pay_month = DATE '2018-01-01' ORDER BY e.emp_id""").fetchall()
    con.close()
    label = {("gender", "M"): "남성 직원", ("gender", "F"): "여성 직원", ("hire", "early"): "1989년 이전 입사자", ("hire", "late"): "1990년 이후 입사자"}
    rows = []
    for path, name, level, is_root in orgs:
        mem = [m for m in emp if m[0] == path or m[0].startswith(path + "/")]
        if len(mem) < MIN_N or all(m[0] == path for m in mem): continue          # 하위 조직이 없는 노드는 기존 조직 단위 조각과 같다
        tot = sum(m[4] for m in mem); uid = f"G09U-{len([r for r in rows if r['kind'] == 'unit']):03d}"
        rows.append(dict(fragment_id=uid, kind="unit", period="2018-01-01", tier=1 if is_root else 2, attr="PB", subject_scope=path, org_level=level, dim="", val="", subject_count=len(mem), org_count=len(mem),
                         unit_fragment=uid, subject_ids=",".join(m[1] for m in mem), value=tot, narrative=f"{name}(하위 조직 포함) 인건비 {tot:,.0f} ({len(mem)}명)"))
        for dim, idx in (("gender", 2), ("hire", 3)):
            for val in sorted({m[idx] for m in mem}):
                sub = [m for m in mem if m[idx] == val]
                if len(sub) == len(mem): continue
                s = sum(m[4] for m in sub)
                rows.append(dict(fragment_id=f"{uid}-{dim[0]}{val[0]}", kind="subset", period="2018-01-01", tier=2, attr="PB", subject_scope=path, org_level=level, dim=dim, val=val, subject_count=len(sub), org_count=len(mem),
                                 unit_fragment=uid, subject_ids=",".join(m[1] for m in sub), value=s, narrative=f"{name}(하위 조직 포함) {label[(dim, val)]} 인건비 {s:,.0f} ({len(sub)}명)"))
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
    return rows


if __name__ == "__main__":
    r = build(); print(sum(x["kind"] == "unit" for x in r), sum(x["kind"] == "subset" for x in r))
