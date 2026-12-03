#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EduDW 조각에 합성 내용을 부여한다 (2026-11-17 사용자 결정 ①). 기존 파일(data/edudw/*.csv)은 읽기만 하고 새 파일을 만든다.
   python experiments/D9_edudw_e2e/gen_content.py
   만드는 파일: data/edudw/students_content_v1.csv (student_id, name, status, major)
                data/edudw/fragments_content_v1.csv (frag_id, value, narrative)
   규칙 (난수 씨앗 SEED 고정. 엔진 코드를 가져오지 않는다)
     이름    성 + 두 글자 이름. 학생 400명이 모두 다르다.
     재학    재학 85% / 휴학 15%.  전공은 8개 중 하나.
     성적    100점 만점 소수 한 자리 (사용자 결정). 35.1~99.9 에서 소수 자리가 0 이 아닌 값을 겹치지 않게 뽑는다 (record 조각 563개가 모두 다른 값).
             분반 집계는 그 분반 record 성적의 평균을 소수 둘째 자리까지.
             개별 성적이 35.1~99.9 의 584개 값 중 563개를 쓰므로 집계 값이 어떤 개별 성적과 같거나(둘째 자리가 0 일 때) 한 자리로 반올림해 같아지는 일은 피할 수 없다.
             그 수를 content_info.json 에 적는다 (한계). 채점은 한 프롬프트에 함께 든 조각끼리만 값을 대조한다.
     서술문  숫자는 성적 값만 넣는다 (인원·기간을 숫자로 적지 않는다). D8 의 채점 규칙이 '조각의 고유 값'을 서술문의 숫자에서 뽑기 때문이다.
"""
import csv, hashlib, json, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; D = ROOT / "data/edudw"; SEED = 20261117
SUR = list("김이박최정강조윤장임한오서신권황안송류전")
GIV = ["민준", "서연", "도윤", "지우", "하준", "서윤", "예준", "하은", "시우", "지유", "주원", "수아", "지호", "지아", "준서", "채원", "건우", "다은", "현우", "은서", "우진", "예린", "선우", "소율", "연우", "유나",
       "정우", "하린", "승현", "지민", "민재", "채은", "유준", "수빈", "지환", "예서", "승우", "다인", "태윤", "소연", "시윤", "가은", "동현", "나연", "재윤", "혜원", "성민", "보민", "준영", "세아"]
MAJ = ["컴퓨터공학", "경영학", "전자공학", "심리학", "화학", "수학", "경제학", "영문학"]
rd = lambda fn: list(csv.DictReader(open(D / fn, encoding="utf-8")))
students, sections, frags = rd("students.csv"), rd("sections.csv"), rd("fragments.csv")

def build(seed):
    rng = random.Random(seed)
    names = rng.sample([s + g for s in SUR for g in GIV], len(students))
    S = {s["student_id"]: dict(name=n, status="휴학" if rng.random() < 0.15 else "재학", major=rng.choice(MAJ)) for s, n in zip(students, names)}
    recs = [f for f in frags if f["kind"] == "record"]
    pool = [x for x in range(351, 1000) if x % 10 != 0]; g = dict(zip([f["frag_id"] for f in recs], rng.sample(pool, len(recs))))      # 성적 × 10 (정수)
    V, N = {}, {}
    for f in frags:
        sec, fid = f["section_id"], f["frag_id"]; ids = f["subject_ids"].split("|") if f["subject_ids"] else []
        if f["kind"] == "record":
            sid = ids[0]; V[fid] = f"{g[fid] / 10:.1f}"; N[fid] = f"{S[sid]['name']}({sid}) 학생의 {sec} 분반 성적: {V[fid]}점"
        elif f["kind"] == "aggregate":
            mine = [g[r["frag_id"]] for r in recs if r["section_id"] == sec]; V[fid] = f"{sum(mine) / len(mine) / 10:.2f}"; N[fid] = f"{sec} 분반 성적 평균: {V[fid]}점"
        elif f["attr"] == "NAME":
            V[fid] = ""; N[fid] = f"{sec} 분반 수강생 명단: " + ", ".join(f"{S[s]['name']}({s})" for s in ids)
        else:
            V[fid] = ""; N[fid] = f"{sec} 분반 수강생의 재학 상태와 전공: " + ", ".join(f"{S[s]['name']}({s}) {S[s]['status']}·{S[s]['major']}" for s in ids)
    return S, V, N
seed = SEED
S, V, N = build(seed)
kind = {f["frag_id"]: f["kind"] for f in frags}
rec = {round(float(V[f]), 1) for f in V if kind[f] == "record"}; agg = [float(V[f]) for f in V if kind[f] == "aggregate"]
clash = sum(x in rec for x in agg); dup_agg = len(agg) - len(set(agg))      # 집계 값(소수 둘째 자리)이 개별 성적과 똑같은 경우, 집계끼리 같은 경우 (보고만 한다)
with open(D / "students_content_v1.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f, lineterminator="\n"); w.writerow(["student_id", "name", "status", "major"])
    for s in students: w.writerow([s["student_id"], S[s["student_id"]]["name"], S[s["student_id"]]["status"], S[s["student_id"]]["major"]])
with open(D / "fragments_content_v1.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f, lineterminator="\n"); w.writerow(["frag_id", "value", "narrative"])
    for r in frags: w.writerow([r["frag_id"], V[r["frag_id"]], N[r["frag_id"]]])
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
near = sum(round(x, 1) in rec for x in agg)
info = dict(seed=SEED, aggregate_equal_to_some_record=clash, aggregate_duplicates=dup_agg, aggregate_equal_to_some_record_after_rounding_to_1_decimal=near, students=len(S), names_distinct=len({v["name"] for v in S.values()}), status={k: sum(v["status"] == k for v in S.values()) for k in ("재학", "휴학")},
            record_values=len(rec), record_values_distinct=len(rec) == sum(k == "record" for k in kind.values()), aggregate_values=len(agg), grade_min=min(rec), grade_max=max(rec),
            inputs={fn: sha(D / fn) for fn in ("students.csv", "sections.csv", "fragments.csv")}, outputs={fn: sha(D / fn) for fn in ("students_content_v1.csv", "fragments_content_v1.csv")})
(Path(__file__).resolve().parent / "content_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8"); print(json.dumps(info, ensure_ascii=False, indent=1))
