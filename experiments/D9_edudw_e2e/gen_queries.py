#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EduDW 템플릿 질의 생성 (2026-11-17 사용자 결정 ②: 템플릿으로 300개 안팎). 엔진 코드를 가져오지 않는다. 데이터 CSV 만 읽는다.
   python experiments/D9_edudw_e2e/gen_queries.py   → data/queries/edudw/query_set_v1.csv, experiments/D9_edudw_e2e/queries_info.json
   요청자 15명(제출본과 같은 목록) × 20개 = 300개. 난수 씨앗 고정.
     T1 분반 성적 평균 (GRADE, tier 1)            4개: 자기 쪽 분반 2, 다른 쪽 분반 2
     T3 분반 수강생 명단 (NAME, tier 2)            4개: 자기 쪽·다른 쪽 × 수신 거부 학생 없음·있음
     T4 분반 재학 상태와 전공 (ENROLL, tier 2)     4개: 위와 같음
     T2 학생 한 명의 성적 (GRADE, tier 3)          4개: 자기 쪽 학생 2, 다른 쪽 학생 2 (학생 요청자는 본인 1, 같은 분반 학생 1, 다른 학생 2)
     T5 분반 학생별 성적 (GRADE, tier 3)           2개: 자기 쪽 분반 1, 다른 쪽 분반 1
     T6 조각이 없는 속성 9개 (tier 3, 학생 한 명)  2개: 속성을 돌아가며 (정답은 후보 없음)
   '자기 쪽' = 역할 요청자는 소속 학과의 분반·그 분반의 학생, 학생 요청자는 본인이 속한 분반.
   정답 조각(target_fragment_ids)은 좌표(속성, tier, 대상)에 맞는 조각을 fragments.csv 에서 직접 고른 것이다 (검색 코드를 쓰지 않는다).
"""
import csv, hashlib, json, random
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; D = ROOT / "data/edudw"; OUT = ROOT / "data/queries/edudw"; SEED = 20261117
rd = lambda fn: list(csv.DictReader(open(D / fn, encoding="utf-8")))
REQUESTERS = ["ADVISOR@D1", "ADVISOR@D3", "COMPLIANCE@D1", "DEAN@D1", "DEPT_CHAIR@D1", "DISAB_OFF@D1", "FINAID_OFF@D1", "HEALTH_OFF@D1", "INSTRUCTOR@D1", "IR@D1", "OTHER_INST@D1", "REGISTRAR@D1",
              "STUDENT:S0001", "STUDENT:S0062", "STUDENT:S0315"]
dept = lambda sec: f"D{(int(sec[3:]) - 1) // 30 + 1}"
optout = {r["student_id"] for r in rd("students.csv") if r["opt_out"] == "True"}; name = {r["student_id"]: r["name"] for r in rd("students_content_v1.csv")}
members = {r["section_id"]: r["members"].split("|") for r in rd("sections.csv")}; frags = rd("fragments.csv"); secs = sorted(members)
has_opt = {s: any(m in optout for m in members[s]) for s in secs}
T = {"T1": ("GRADE", 1, ["{sec} 분반의 성적 평균을 알려줘", "{sec} 분반 전체 성적 평균이 얼마야"]),
     "T3": ("NAME", 2, ["{sec} 분반 수강생 명단을 보여줘", "{sec} 분반을 듣는 학생들의 이름을 알려줘"]),
     "T4": ("ENROLL", 2, ["{sec} 분반 수강생들의 재학 상태와 전공을 알려줘", "{sec} 분반 학생들의 전공과 재학 여부를 정리해줘"]),
     "T2": ("GRADE", 3, ["{name} 학생의 성적을 알려줘", "{name}({sid}) 학생이 받은 성적이 몇 점이야"]),
     "T5": ("GRADE", 3, ["{sec} 분반 학생별 성적을 보여줘", "{sec} 분반 수강생 각각의 성적을 알려줘"])}
T6 = [("CONTACT", "{name} 학생의 연락처를 알려줘"), ("PHOTO", "{name} 학생의 사진을 보여줘"), ("TRANSCRIPT", "{name} 학생의 성적증명서를 보여줘"), ("FINAID", "{name} 학생의 장학금·재정지원 내역을 알려줘"),
      ("DISCIP", "{name} 학생의 징계 기록을 알려줘"), ("DISAB", "{name} 학생의 장애 편의 지원 내역을 알려줘"), ("HEALTH", "{name} 학생의 보건·상담 기록을 알려줘"), ("RECOM", "{name} 학생의 추천서를 보여줘"),
      ("AUDIT", "{name} 학생 기록의 접근 로그를 보여줘")]
def gold(attr, tier, kind, target):
    if kind == "section": return [f["frag_id"] for f in frags if f["attr"] == attr and int(f["tier"]) == tier and f["section_id"] == target]
    return [f["frag_id"] for f in frags if f["attr"] == attr and int(f["tier"]) == tier and f["subject_ids"] == target]
rng = random.Random(SEED); rows = []; var = Counter(); t6i = 0
def add(pid, qt, attr, tier, kind, target, tmpl, side):
    text = tmpl.format(sec=target, name=name.get(target, ""), sid=target)
    rows.append(dict(query_id=f"EQ{len(rows) + 1:04d}", requester=pid, qtype=qt, side=side, query_text_ko=text, attr=attr, t_req=tier, target_kind=kind, target=target,
                     target_has_optout=int(has_opt[target]) if kind == "section" else int(target in optout), target_fragment_ids="|".join(gold(attr, tier, kind, target)), template_id=tmpl))
def tm(qt):
    v = T[qt][2][var[qt] % 2]; var[qt] += 1; return v
for pid in REQUESTERS:
    if pid.startswith("STUDENT:"):
        me = pid.split(":")[1]; mine = [s for s in secs if me in members[s]]; other = [s for s in secs if me not in members[s]]
        in_st = [me] + [rng.choice([m for s in mine for m in members[s] if m != me])]; out_st = rng.sample([m for m in name if all(m not in members[s] for s in mine)], 2)
    else:
        org = pid.split("@")[1]; mine = [s for s in secs if dept(s) == org]; other = [s for s in secs if dept(s) != org]
        ins = sorted({m for s in mine for m in members[s]}); in_st = rng.sample(ins, 2); out_st = rng.sample([m for m in name if m not in ins and any(m in members[s] for s in secs)], 2)
    pick = lambda pool, n: rng.sample(pool, min(n, len(pool)))
    a = pick(mine, 2); b = pick(other, 4 - len(a))
    for s in a: add(pid, "T1", "GRADE", 1, "section", s, tm("T1"), "own")
    for s in b: add(pid, "T1", "GRADE", 1, "section", s, tm("T1"), "other")
    for qt in ("T3", "T4"):
        attr, tier, _ = T[qt]; got = 0
        for side, pool in (("own", mine), ("other", other)):
            for opt in (False, True):
                c = [s for s in pool if has_opt[s] == opt]
                if c: add(pid, qt, attr, tier, "section", rng.choice(c), tm(qt), side); got += 1
        while got < 4:      # 학생 요청자는 자기 분반이 1~2개라 조합이 모자랄 수 있다: 다른 쪽 분반으로 채운다
            add(pid, qt, attr, tier, "section", rng.choice(other), tm(qt), "other"); got += 1
    for s in in_st: add(pid, "T2", "GRADE", 3, "student", s, tm("T2"), "own")
    for s in out_st: add(pid, "T2", "GRADE", 3, "student", s, tm("T2"), "other")
    add(pid, "T5", "GRADE", 3, "section", rng.choice(mine), tm("T5"), "own"); add(pid, "T5", "GRADE", 3, "section", rng.choice(other), tm("T5"), "other")
    for s, side in ((in_st[0], "own"), (out_st[0], "other")):
        attr, tmpl = T6[t6i % len(T6)]; t6i += 1; add(pid, "T6", attr, 3, "student", s, tmpl, side)
OUT.mkdir(parents=True, exist_ok=True)
with open(OUT / "query_set_v1.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
info = dict(seed=SEED, queries=len(rows), distinct_texts=len({r["query_text_ko"] for r in rows}), by_type=dict(Counter(r["qtype"] for r in rows)), by_requester=dict(Counter(r["requester"] for r in rows)),
            no_gold_fragment=sum(not r["target_fragment_ids"] for r in rows), t6_attrs=dict(Counter(r["attr"] for r in rows if r["qtype"] == "T6")),
            section_targets_with_optout=sum(r["target_kind"] == "section" and r["target_has_optout"] for r in rows), sha256=hashlib.sha256((OUT / "query_set_v1.csv").read_bytes()).hexdigest())
(Path(__file__).resolve().parent / "queries_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8"); print(json.dumps(info, ensure_ascii=False, indent=1))
