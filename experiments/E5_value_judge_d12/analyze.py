#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E5 사후 분석: 조각 하나짜리 공개 중 확정이 있는 4,617쌍을 확정의 경로별로 나눈다 (2026-11-15 저녁 이후 이들은 누출이 아니라 '허용된 값의 귀결'로 분류한다). per_table/*.leaks.csv 를 읽고 leak_causes.json 을 쓴다.
   원인 (위에서부터 먼저 해당하는 것):
     homogeneous    합이 경계값이라 집단 전체가 확정 (연체율 0%)
     label          조각의 속성이 사람 속성이 아니라(FA) 엔진의 유효 tier 검사 대상이 아님. 값은 급여
     classification 요청자가 그 속성의 tier 3 칸은 가졌지만(항목 판정) 인가가 개인 기록의 분류(2)에 못 미침.
                    엔진의 유효 tier 검사는 tier 3 칸만 보고 통과시킴
     other          그 밖
   항목 판정은 엔진의 decide_coord 로 다시 계산한다 (E5 게이트 V2에서 Cedar와 전건 일치)."""
import csv, json, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "tools"): sys.path.insert(0, str(p))
import duckdb, gen_tables as GT
from engine.decide.policy import load_policy
from engine.decide.core import decide_coord
from oracle import value_judge as VJ
src = VJ.Source()
con = duckdb.connect(str(VJ.DB), read_only=True)
FR = {r[0]: dict(attr=r[1], tier=r[2], n=r[3]) for r in con.execute("SELECT fragment_id, attr, tier, subject_count FROM report_fragment").fetchall()}
emp_org = dict(con.execute("SELECT e.emp_id, o.org_path FROM dim_employee e JOIN dim_org o USING(org_id)").fetchall())
person = {a for a, t in con.execute("SELECT attr, subject_type FROM policy_attr").fetchall() if t in ("직원", "고객")}; con.close()
TAB = ROOT / "experiments/D12_table_independence/tables"
cause, by_attr, by_n, ex = Counter(), Counter(), Counter(), {}
per_table = {}
for name, _ in GT.plan(20261115):
    pol = load_policy(TAB / name); clr = {r: pol.clearance_of(r) for r in pol.roles}; c_t = Counter()
    for r in csv.DictReader(open(OUT / "per_table" / f"{name}.leaks.csv", encoding="utf-8")):
        if r["unit"] != "fragment": continue
        f = FR[r["id"]]; role, emp = r["requester"].split(":")
        if r["mechanism"] == "homogeneous": c = "homogeneous"
        elif f["attr"] not in person: c = "label"
        else:
            col, sub = r["leaked_cells"].split(";")[0].split(":"); sub = sub if col in VJ.EMP_COLS else int(sub)
            path = src.subject_path(col, sub); org = emp_org[emp]
            orgrel = "self" if path == org else "in_subtree" if path.startswith(org + "/") else "outside"
            item = role != "STAFF" and decide_coord(pol, role, f["attr"], 3, "own" if sub == emp else "other", orgrel)[0]
            c = "classification" if item and clr.get(role, 1) < VJ.T3_CLS else "other"
        cause[c] += 1; by_attr[f"{c}|{f['attr']} t{f['tier']}"] += 1; by_n[f"{c}|n={f['n'] if f['n'] < 14 else '14+'}"] += 1; c_t[c] += 1
        ex.setdefault(c, dict(table=name, **{k: r[k] for k in ("requester", "id", "leaked_cells")}))
    per_table[name] = dict(c_t)
res = dict(total=sum(cause.values()), cause=dict(cause), by_attr=dict(sorted(by_attr.items())), by_group_size=dict(sorted(by_n.items())), example=ex, per_table=per_table)
json.dump(res, open(OUT / "leak_causes.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in res.items() if k != "per_table"}, ensure_ascii=False, indent=1))
