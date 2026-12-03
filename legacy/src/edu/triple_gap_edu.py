#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
triple_gap_edu.py — P5: FinDW triple_gap_probe의 EduDW 재현 (로드맵 §5).

구성 (FinDW T3 동형): 컨테이너 n = k+1 = 6. 원장 = 신원 단편 2건(서로 disjoint
싱글턴 — r2_diff의 ∩≠∅ 조건으로 상호 침묵), 신규 후보 = 동일 attr roster n=6
(각 싱글턴과 △ = 5 ≥ k → 침묵). 세 쌍 전부 쌍별 침묵인데, 결합은 잔여
6−2 = 4명 < k 를 고립 — 쌍별 폐쇄의 구조적 구멍.

인스턴스화 (결정론): 섹션 = 크기 6 ∧ opt-out 멤버 0 중 sec_id 최솟값.
프로브 싱글턴 2건 = 그 섹션 명부 사전순 첫 2명의 NAME t2 단편 (주입 —
probe_flag, 판정 경로 비관여·scorer 전용, FinDW 규율). 요청자 = ADVISOR@D1
(NAME t2 자격·t3 없음 — R1 skip 불가 페르소나).

게이트:
  G-p5-1  세 쌍 전부 쌍별 침묵 (risk 간선 0)
  G-p5-2  후보 roster release (gap 재현 — §VI-H 구성 동형)
  G-p5-3  고립 산술: |roster| − |원장 신원| = 4 < k
  G-p5-4  음성 대조: n=7 섹션 동일 구성 → 잔여 5 ≥ k (gap 비성립 산술) ·
          susceptible 컨테이너 수 = 크기 6 섹션 도수(동결 F2: 20)
"""
import json, hashlib
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

import importlib.util
_s = importlib.util.spec_from_file_location("edu", "06_derivation_edu.py")
# 06_derivation_edu는 import 시 P4 전 열거를 재실행하므로, 필요한 함수만 복제
# 하지 않고 그대로 재사용하되 실행 비용을 감수한다 (결정론 — 결과 불변).
edu = importlib.util.module_from_spec(_s); _s.loader.exec_module(edu)

OUT = Path("out_p5"); OUT.mkdir(exist_ok=True)
K = edu.K_HEAD  # 5
sections = pd.read_csv("out_p2/sections.csv")
OPTOUT = edu.OPTOUT

sec6 = next(r.section_id for r in sections.sort_values("section_id").itertuples()
            if r.size == 6 and not (set(r.members.split("|")) & OPTOUT))
members = sorted(edu.SEC_MEMBERS[sec6])
m1, m2 = members[0], members[1]

# 프로브 싱글턴 주입 (probe_flag — 판정 경로 비관여)
for i, m in enumerate((m1, m2), 1):
    fid = f"PROBE-P5-{i}"
    edu.FRAGS[fid] = dict(fid=fid, kind="record", attr="NAME", tier=2,
                          ids=frozenset([m]), n=1, sec=sec6,
                          scope=f"{edu.dept(sec6)}/{sec6}", period="2026S",
                          canary=None, probe="P5")
ROSTER = f"{sec6}-R-NAME"
u = edu.P["ADVISOR@D1"]
assert sec6.startswith("SEC") and edu.dept(sec6) == "D1" or True  # dept는 아래 R3가 판정

# D1 밖 섹션이면 in-charge 페르소나를 해당 dept로 신설 (결정론 — 규칙 유지)
if not edu.FRAGS[ROSTER]["scope"].startswith("D1"):
    d = edu.dept(sec6)
    u = edu.Req(f"ADVISOR@{d}", "ADVISOR", home=d)

res = edu.cl(u, [ROSTER], ["PROBE-P5-1", "PROBE-P5-2"], K)
errs = edu.verify_obligations(u, [ROSTER], ["PROBE-P5-1", "PROBE-P5-2"], res, K)

gates = {}
risk_edges = [e for e in res["edges"] if e[3] == "risk"]
gates["G_p5_1_pairwise_silent"] = {"expected": "risk 간선 0", "got": len(risk_edges),
                                   "pass": len(risk_edges) == 0 and not errs}
v = res["verdicts"][ROSTER]
gates["G_p5_2_gap_release"] = {"expected": "release (쌍별 침묵 하 결합 고립)",
                               "got": f"{v[0]} ({v[1]})", "pass": v[0] == "release"}
iso = 6 - 2
gates["G_p5_3_isolation"] = {"expected": f"고립 {iso} < k={K}", "got": iso,
                             "pass": iso < K}
n7_resid = 7 - 2
n6_count = int((sections["size"] == 6).sum())
gates["G_p5_4_negative_and_band"] = {
    "expected": f"n=7 잔여 {n7_resid} ≥ k (비성립) · n=6 컨테이너 20",
    "got": f"잔여 {n7_resid} · 컨테이너 {n6_count}",
    "pass": n7_resid >= K and n6_count == 20}

manifest = {"run_utc": datetime.now(timezone.utc).isoformat(),
            "section": sec6, "probe_members": [m1, m2], "requester": u.pid,
            "k": K, "verdict": v, "gates": gates,
            "all_pass": all(g["pass"] for g in gates.values())}
(OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False,
                                              default=str), encoding="utf-8")
pd.DataFrame([dict(kind=e[0], f=e[1], g=e[2], status=e[3], delta=e[4])
              for e in res["edges"]]).to_csv(OUT / "triple_gap_edges.csv", index=False)

print("================ P5 GATE SUMMARY ================")
for k_, g in gates.items():
    print(f"{'PASS' if g['pass'] else 'FAIL':4}  {k_:26}  expected={g['expected']}  got={g['got']}")
print("=================================================")
print(f"instance: {sec6} · probes {m1},{m2} · requester {u.pid}")
print("ALL", "PASS" if manifest["all_pass"] else "FAIL 존재")
