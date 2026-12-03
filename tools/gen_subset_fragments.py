#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""조직의 부분집합 집계 조각을 만든다 (급여, 2018-01). 조직 × 성별, 조직 × 입사 시기(1989년 이전 / 1990년 이후).
   조직 단위 조각과 겹치는 집계가 있어야 다중 질문 공격을 시험할 수 있다. 기존 조각 DB는 고치지 않고 CSV 로 따로 둔다. 난수 없음.
   조직 전체와 같은 부분집합(예: 전원 남성)은 만들지 않는다.
   python tools/gen_subset_fragments.py  →  data/findw/subset_fragments_pb.csv"""
import csv, sys
from pathlib import Path
import duckdb
ROOT = Path(__file__).resolve().parents[1]; OUT = ROOT / "data/findw/subset_fragments_pb.csv"; CUT = "1990-01-01"


def build(out=OUT):
    con = duckdb.connect(str(ROOT / "data/findw/findw_artifact.duckdb"), read_only=True)
    rows = con.execute(f"""SELECT o.org_path, o.org_name, e.emp_id, e.gender, CASE WHEN e.hire_date < DATE '{CUT}' THEN 'early' ELSE 'late' END, p.base_salary
        FROM dim_employee e JOIN dim_org o USING(org_id) JOIN fact_payroll p USING(emp_id) WHERE p.pay_month = DATE '2018-01-01' ORDER BY o.org_path, e.emp_id""").fetchall()
    con.close()
    org = {}
    for path, name, emp, g, band, sal in rows: org.setdefault((path, name), []).append((emp, g, band, sal))
    label = {("gender", "M"): "남성 직원", ("gender", "F"): "여성 직원", ("hire", "early"): "1989년 이전 입사자", ("hire", "late"): "1990년 이후 입사자"}
    out_rows = []
    for (path, name), mem in sorted(org.items()):
        for dim, idx in (("gender", 1), ("hire", 2)):
            for val in sorted({m[idx] for m in mem}):
                sub = [m for m in mem if m[idx] == val]
                if len(sub) == len(mem): continue
                s = sum(m[3] for m in sub)
                out_rows.append(dict(fragment_id=f"G09S-{len(out_rows):05d}", period="2018-01-01", tier=2, attr="PB", subject_scope=path, dim=dim, val=val, subject_count=len(sub),
                                     org_count=len(mem), subject_ids=",".join(m[0] for m in sub), value=s, narrative=f"{name} {label[(dim, val)]} 인건비 {s:,.0f} ({len(sub)}명)"))
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(out_rows)
    return len(out_rows)


if __name__ == "__main__":
    print(build())
