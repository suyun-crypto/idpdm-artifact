#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BIRD-ACL(financial)의 GRANT 문을 권한표 형식으로 옮긴다. 판단을 넣지 않는 기계적 변환이다.
   역할 = PostgreSQL 사용자, 속성 = 열 하나(테이블.열), 칸 = GRANT 된 (역할, 열), 상한 = tier 3, 근거 = functional(조건 없음).
   테이블 단위 GRANT 는 그 테이블의 모든 열로 편다. 분류, 표 밖 규칙, 최소 집단 크기 없음.
   python tools/bird_acl_to_table.py  →  spec/bird_acl/"""
import csv, json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; SRC = ROOT / "data/external/bird_acl"


def parse(policy_sql, ddl_sql):
    cols = {}
    for t, body in re.findall(r'CREATE TABLE "(\w+)" \((.*?)\);', ddl_sql, flags=re.S):
        cols[t] = re.findall(r'"(\w+)"', body)
    cells, grants = [], []
    for line in policy_sql.splitlines():
        line = line.strip()
        m = re.match(r'GRANT SELECT(?: \((.*?)\))? ON "(\w+)" TO "(\w+)";$', line)
        if not m:
            assert re.match(r'GRANT USAGE ON SCHEMA \w+ TO "\w+";$', line) or not line, f"해석 못 한 줄: {line}"
            continue
        cs = re.findall(r'"(\w+)"', m[1]) if m[1] else cols[m[2]]
        assert set(cs) <= set(cols[m[2]]), line
        grants.append(line)
        clause = line.replace('"', "").rstrip(";")      # 근거 칸에는 따옴표를 뺀 GRANT 문을 적는다 (Cedar 주석 문자열에 그대로 들어간다)
        cells += [(m[3], f"{m[2]}.{c}", clause) for c in cs]
    return cols, cells, grants


def build(out=ROOT / "spec/bird_acl"):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    cols, cells, grants = parse((SRC / "financial_policy.sql").read_text(encoding="utf-8"), (SRC / "financial_schema_ddl.sql").read_text(encoding="utf-8"))
    assert len(set((r, a) for r, a, _ in cells)) == len(cells), "중복 칸"
    with open(out / "policy_cell.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["role", "attr", "basis", "max_tier", "exception_kind", "clause"])
        for r, a, g in sorted(cells): w.writerow([r, a, "functional", 3, "", g])
    with open(out / "policy_attr.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["attr", "attr_name", "subject_type", "source"])
        for t in cols:
            for c in cols[t]: w.writerow([f"{t}.{c}", f"{t}.{c}", "열", f"{t}.{c}"])
    roles = sorted({r for r, _, _ in cells})
    rules = {"name": "bird_acl", "_comment": "BIRD-ACL financial 의 GRANT 문에서 tools/bird_acl_to_table.py 가 생성. 손으로 고치지 않는다.",
             "roles": roles, "basis_kinds": {"functional": "role_scoped"}, "person_subject_types": [], "min_group_size": {},
             "subject_denied": [], "self_readable": [], "self_denied": [], "optout_attrs": [], "own_basis_requires_self_readable": False, "self_cls_exempt": False,
             "axes": {"tiers": [1, 2, 3], "srel": {"none": {}}, "orgrel": {"outside": {"in_org": False}}}}
    (out / "policy_rules.json").write_text(json.dumps(rules, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dict(tables=len(cols), columns=sum(map(len, cols.values())), cells=len(cells), grants=len(grants), roles=roles, cells_by_role={r: sum(x[0] == r for x in cells) for r in roles})


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False))
