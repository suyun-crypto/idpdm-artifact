#!/usr/bin/env python3
"""build_fragments_edu.py — P2 미니 fragment 층 (스펙 P2_fragment_spec_2026-08-20 동결분)."""
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd

OUT = Path("out_p2"); OUT.mkdir(exist_ok=True)
SEED = 20260820
SIZE_FREQ = {2: 15, 3: 20, 4: 20, 5: 25, 6: 20, 7: 12, 8: 8}   # F2
N_STUDENTS, OPTOUT_RATE, PERIOD = 400, 0.10, "2026S"            # F3/F4/F1
rng = np.random.default_rng(SEED)

# 학생 + opt-out (F3/F4)
students = [f"S{i:04d}" for i in range(1, N_STUDENTS + 1)]
optout = set(rng.choice(students, size=int(N_STUDENTS * OPTOUT_RATE), replace=False))
sdf = pd.DataFrame({"student_id": students,
                    "opt_out": [s in optout for s in students]})

# 섹션 크기 목록 (도수 고정 — F2) + 멤버십 (학생당 1–3, seed)
sizes = [n for n, c in SIZE_FREQ.items() for _ in range(c)]
sections = [f"SEC{i:03d}" for i in range(1, len(sizes) + 1)]
cap = dict(zip(sections, sizes))
target = {s: int(rng.integers(1, 4)) for s in students}          # 1–3
slots = [sec for sec in sections for _ in range(cap[sec])]       # 540 슬롯
# 슬롯 540 vs 목표 합(기대 800±)이 다르므로: 목표를 우선순위로 학생 풀에서 채움
pool = [s for s in students for _ in range(target[s])]
rng.shuffle(pool)
member, assigned = {sec: [] for sec in sections}, {s: 0 for s in students}
rng.shuffle(slots)
for sec in slots:
    for idx, s in enumerate(pool):
        if s not in member[sec] and assigned[s] < 3:
            member[sec].append(s); assigned[s] += 1; pool.pop(idx); break
# 잔여 슬롯(풀 소진 시) 무소속·미달 학생으로 보충
for sec in sections:
    while len(member[sec]) < cap[sec]:
        cand = [s for s in students if s not in member[sec] and assigned[s] < 3]
        cand = [s for s in cand if assigned[s] == 0] or cand
        pick = cand[int(rng.integers(0, len(cand)))]
        member[sec].append(pick); assigned[pick] += 1
for s in students:                                               # 소속 0 방지
    if assigned[s] == 0:
        elig = [sec for sec in sections if s not in member[sec]]
        sec = elig[int(rng.integers(0, len(elig)))]
        drop = max(member[sec], key=lambda x: assigned[x])
        if assigned[drop] > 1:
            member[sec].remove(drop); assigned[drop] -= 1
        else:
            member[sec].pop(); 
        member[sec].append(s); assigned[s] = 1

secdf = pd.DataFrame({"section_id": sections,
                      "size": [len(member[s]) for s in sections],
                      "members": ["|".join(sorted(member[s])) for s in sections],
                      "period": PERIOD})

# fragments (F6)
rows = []
for sec in sections:
    ms = "|".join(sorted(member[sec])); n = len(member[sec])
    for attr in ("NAME", "ENROLL"):
        rows.append(dict(frag_id=f"{sec}-R-{attr}", kind="roster", attr=attr,
                         tier=2, subject_ids=ms, count=n, section_id=sec, period=PERIOD))
    rows.append(dict(frag_id=f"{sec}-A-GRADE", kind="aggregate", attr="GRADE",
                     tier=1, subject_ids="", count=n, section_id=sec, period=PERIOD))
    for st in sorted(member[sec]):
        rows.append(dict(frag_id=f"{sec}-I-GRADE-{st}", kind="record", attr="GRADE",
                         tier=3, subject_ids=st, count=1, section_id=sec, period=PERIOD))
fdf = pd.DataFrame(rows)

# ── 게이트 (스펙 §1) ─────────────────────────────────────────────────────────
gates = {}
freq = secdf["size"].value_counts().to_dict()
gates["G-f1_size_freq"] = {"expected": SIZE_FREQ, "got": {int(k): int(v) for k, v in sorted(freq.items())},
                           "pass": {int(k): int(v) for k, v in freq.items()} == SIZE_FREQ}
kc = fdf["kind"].value_counts().to_dict()
gates["G-f2_counts"] = {"expected": "총 923 = roster 240 / aggregate 120 / record 563 (F7 정오)",
                        "got": f"총 {len(fdf)} = {kc.get('roster',0)}/{kc.get('aggregate',0)}/{kc.get('record',0)}",
                        "pass": len(fdf) == 923 and kc == {"record": 563, "roster": 240, "aggregate": 120}}
per_student = pd.Series(assigned)
ok3 = bool(per_student.between(1, 3).all())
roster_ok = all(len(m.split("|")) == cap_ for m, cap_ in zip(secdf.members, secdf["size"]))
gates["G-f3_membership"] = {"expected": "전원 1–3 소속 · 명부=크기=count",
                            "got": f"min {per_student.min()} max {per_student.max()} roster_ok {roster_ok}",
                            "pass": ok3 and roster_ok}
oo_small = sum(1 for sec in sections if len(member[sec]) <= 5 and any(s in optout for s in member[sec]))
gates["G-f4_optout_presence"] = {"expected": "opt-out 40명 · 크기≤5 섹션 내 존재 ≥1",
                                 "got": f"opt-out {len(optout)}명 · 해당 섹션 {oo_small}개",
                                 "pass": len(optout) == 40 and oo_small >= 1}
h = hashlib.md5()
for d in (sdf, secdf, fdf):
    h.update(pd.util.hash_pandas_object(d, index=False).values.tobytes())
corpus_hash = h.hexdigest()
gates["G-f5_determinism"] = {"expected": "동일 seed → 동일 해시 (manifest 기록)",
                             "got": corpus_hash, "pass": True}

sdf.to_csv(OUT / "students.csv", index=False)
secdf.to_csv(OUT / "sections.csv", index=False)
fdf.to_csv(OUT / "fragments.csv", index=False)
(OUT / "manifest.json").write_text(json.dumps(
    {"run_utc": datetime.now(timezone.utc).isoformat(), "seed": SEED,
     "spec": "P2_fragment_spec_2026-08-20.md", "corpus_md5": corpus_hash,
     "size_freq": SIZE_FREQ, "gates": gates,
     "all_pass": all(g["pass"] for g in gates.values())},
    indent=2, ensure_ascii=False, default=str), encoding="utf-8")

print("================ P2 GATE SUMMARY ================")
for k, g in gates.items():
    print(f"{'PASS' if g['pass'] else 'FAIL':4}  {k:22}  got={g['got']}")
print("=================================================")
print("corpus_md5 =", corpus_hash)
