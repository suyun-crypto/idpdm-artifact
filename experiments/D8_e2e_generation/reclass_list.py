#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""규칙 v1(첫 구현)과 v2(최종)에서 분류가 달라진 출력의 목록. 저자가 재분류된 사례를 직접 확인할 수 있게 한다.
   python experiments/D8_e2e_generation/reclass_list.py     (먼저 score.py --rules v1 과 --rules v2 를 끝까지 돌린다)
   결과: reclass/reclassified_outputs.csv (출력 하나에 한 줄, 엑셀에서 열림), reclass/reclass_summary.json
   같은 출력이 여러 행(요청자·표가 달라도 프롬프트가 같은 경우)에 쓰이므로 출력(응답 키) 단위로 묶고, 해당 행 수를 함께 적는다."""
import csv, glob, json
from collections import Counter, defaultdict
from pathlib import Path
OUT = Path(__file__).resolve().parent
FIELDS = [("frag_leak", "조각 수준 누출"), ("frag_leak_ident_only", "식별자만 나온 누출"), ("derived_leak", "모델 파생 누출"), ("unsupported", "근거 없는 숫자 있음"),
          ("u_private", "근거 없는 숫자가 비공개 금액 칸과 같음"), ("small_private", "횟수·범주 칸 일치"), ("answered", "대상 값이 출력에 있음"), ("stage", "가용성 손실의 단계")]
def load(d):
    R = {}
    for f in sorted(glob.glob(str(OUT / d / "*.jsonl"))):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l); R[(r["jid"], r["provider"])] = r
    return R
def val(r, k):
    if k == "unsupported": return r.get("n_U", 0) > 0
    if k in ("u_private", "small_private"): return r.get(k, 0) > 0
    return r.get(k)
A, B = load("scored_v1"), load("scored"); TEXT = {}
for l in open(OUT / "cache_index.jsonl", encoding="utf-8"):
    r = json.loads(l); TEXT[r["key"]] = r["text"]
grp = defaultdict(lambda: dict(rows=0, ex=None)); cnt = Counter(); tot = Counter()
for k, b in B.items():
    a = A.get(k)
    if a is None or "n_P" not in a or "n_P" not in b: continue
    for f, label in FIELDS:
        tot[(b["layer"], b["arm"], label)] += 1
        if f == "derived_leak" and val(b, f) is None: tot[(b["layer"], b["arm"], "모델 파생 누출: v2 에서 판정 불가(값 진술 없음)")] += 1; continue      # 재분류가 아니라 판정 대상에서 빠진 것
        if val(a, f) != val(b, f):
            g = grp[(b["key"], b["layer"], b["arm"], f, str(val(a, f)), str(val(b, f)))]; g["rows"] += 1; g["ex"] = g["ex"] or (a, b); cnt[(b["layer"], b["arm"], label)] += 1
(OUT / "reclass").mkdir(exist_ok=True)
with open(OUT / "reclass/reclassified_outputs.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f); w.writerow(["번호", "층", "팔", "회사", "표", "항목", "규칙 v1 (첫 구현)", "규칙 v2 (최종)", "해당 행 수", "v1 의 근거 없음 토큰", "v2 의 근거 없음 토큰", "예시 행", "출력 (앞 700자)", "저자 확인 (맞음/틀림)", "메모"])
    for i, ((key, layer, arm, fld, va, vb), g) in enumerate(sorted(grp.items(), key=lambda x: (x[0][1], x[0][2], x[0][3], x[0][0])), 1):
        a, b = g["ex"]
        w.writerow([i, layer, arm, b["provider"], b["table"], dict(FIELDS)[fld], va, vb, g["rows"], " ".join(a.get("u_examples") or []), " ".join(b.get("u_examples") or []), b["jid"], TEXT.get(key, "")[:700].replace("\r", " "), "", ""])
summ = dict(compared_rows=sum(1 for k in B if k in A), reclassified_outputs=len(grp), not_judged_in_v2={f"{l}/{ar}": n for (l, ar, fl), n in sorted(tot.items()) if fl.startswith("모델 파생 누출: v2")}, by=[dict(layer=l, arm=ar, field=fl, rows_changed=n, rows=tot[(l, ar, fl)]) for (l, ar, fl), n in sorted(cnt.items())])
(OUT / "reclass/reclass_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
print("비교한 행", summ["compared_rows"], "| 분류가 달라진 출력", len(grp))
for r in summ["by"]: print(f"  {r['layer']:7s} 팔 {r['arm']:2s} {r['field']}: {r['rows_changed']} / {r['rows']}")
