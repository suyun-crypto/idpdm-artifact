#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""조각이 조직 단위 집계인지 표시한다 (2026-11-16 결정: 조직 단위의 값은 R2-join 의 익명 소수 집계로 보지 않는다). 난수 없음. 기존 조각 DB는 고치지 않는다.
   기준: tier 1·2 의 사람 속성 조각에서, 조각의 대상 수(subject_count)가 그 범위 노드의 전체 주체 수와 같으면 조직 단위 집계(unit=1), 다르면 아니다(unit=0).
         전체 주체 수는 원본에서 센다: 직원 속성(PB, FA, ER, PH, AL)은 그 노드 소속 직원 수 (tier 1 은 전 직원),
         고객 속성은 그 지점의 고객(CP)·계좌(AB)·대출(LN, RM)·거래(TA) 수 (tier 1 은 전행).
   조각의 문장과 카나리아 표시는 읽지 않는다. tier 3, 지역 통계(RS), 스키마(SC) 조각은 파일에 넣지 않는다 (파일에 없는 조각은 조직 단위가 아닌 것으로 본다).
   python tools/gen_fragment_unit.py  →  data/findw/fragment_unit.csv"""
import csv, sqlite3
from collections import Counter
from pathlib import Path
import duckdb
ROOT = Path(__file__).resolve().parents[1]; OUT = ROOT / "data/findw/fragment_unit.csv"
EMP = ("PB", "FA", "ER", "PH", "AL"); CUST = {"CP": "client", "AB": "account", "LN": "loan", "RM": "loan", "TA": "trans"}


def build(out=OUT):
    con = duckdb.connect(str(ROOT / "data/findw/findw_artifact.duckdb"), read_only=True)
    dist = dict(con.execute("SELECT org_path, district_id FROM dim_org").fetchall())
    emp = Counter(p for (p,) in con.execute("SELECT o.org_path FROM dim_employee e JOIN dim_org o USING(org_id)").fetchall())
    frs = con.execute("SELECT fragment_id, attr, tier, subject_scope, subject_count FROM report_fragment WHERE tier <= 2 ORDER BY fragment_id").fetchall(); con.close()
    s = sqlite3.connect(f"file:{ROOT / 'data/raw/bird_financial/financial.sqlite'}?mode=ro", uri=True)
    cnt = {"client": dict(s.execute("SELECT district_id, count(*) FROM client GROUP BY 1")), "account": dict(s.execute("SELECT district_id, count(*) FROM account GROUP BY 1")),
           "loan": dict(s.execute("SELECT a.district_id, count(*) FROM loan l JOIN account a USING(account_id) GROUP BY 1")),
           "trans": dict(s.execute("SELECT a.district_id, count(*) FROM trans t JOIN account a USING(account_id) GROUP BY 1"))}; s.close()
    rows = []
    for fid, attr, tier, scope, n in frs:
        if attr in EMP: full = emp[scope] if tier == 2 else sum(emp.values())
        elif attr in CUST: full = cnt[CUST[attr]].get(dist.get(scope), 0) if tier == 2 else sum(cnt[CUST[attr]].values())
        else: continue
        rows.append(dict(fragment_id=fid, attr=attr, tier=tier, subject_count=n, node_total=full, unit=int(n == full)))
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
    return rows


if __name__ == "__main__":
    r = build(); print(len(r), sum(x["unit"] for x in r), [x["fragment_id"] for x in r if not x["unit"]])
