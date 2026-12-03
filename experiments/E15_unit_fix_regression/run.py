#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E15: R2-join 의 조직 단위 제외(2026-11-16)가 권한표 39개의 하네스 결과를 바꾸는지 직접 비교한다. 난수 없음, 파서 호출 0 (저장된 파서 출력).
   D12, E5, E8 은 각각 20분 이상 걸려 다시 돌리지 않았다. 그 실험들에서 이 변경이 닿을 수 있는 곳은 하네스(후보가 둘 이상이거나 원장이 있는 cl 호출)뿐이다.
   조각 하나짜리 판정에는 R2-join 이 적용되지 않는다. 그래서 하네스만 떼어, 조직 단위 표시가 있는 세계와 표시를 뗀 세계(변경 전 동작)에서 질의 559개의 판정을 비교한다.
   표 39개 × 정책 2가지(기본, R1 켬) × 질의 559개.
   python experiments/E15_unit_fix_regression/run.py"""
import csv, datetime, hashlib, json, platform, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from engine.pipeline import build_findw, Harness
from engine.decide.policy import load_policy
from engine.parser.cache import FIELDS
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time()
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = build_findw("gpt-4.1-2025-04-14", (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache"); MP = MemoParser(); W = H0.world
units = [fid for fid, f in W.frags.items() if f.get("unit")]
tables = sorted(p for p in (ROOT / "experiments/D12_table_independence/tables").iterdir() if (p / "policy_cell.csv").exists()) + [ROOT / "spec/findw_v2"]
def run_all(H):
    out = {}
    for x in qs:
        r = H.answer(x["query_text_ko"], x["persona"]); out[x["query_id"]] = (r["status"], tuple(sorted(r["released"])), tuple(sorted((f, v[0], v[1]) for f, v in r["verdicts"].items())), len(r["candidates"]))
    return out
rows, diff, multi = [], 0, 0
for d in tables:
    for pname in ("default", "r1_on"):
        pol = load_policy(d); pol = pol.with_min_group_all() if pname == "r1_on" else pol
        H = Harness(pol, W, MP, H0.grounder, H0.index, K)
        new = run_all(H)
        for f in units: del W.frags[f]["unit"]
        old = run_all(H)
        for f in units: W.frags[f]["unit"] = True
        nd = sum(new[q] != old[q] for q in new); diff += nd; m = sum(v[3] >= 2 for v in new.values()); multi += m
        rows.append(dict(table=d.name, policy=pname, queries=len(new), multi_candidate_queries=m, released=sum(len(v[1]) for v in new.values()), differing_queries=nd))
with open(OUT / "per_table.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
au = {r["policy"]: r["released"] for r in rows if r["table"].startswith("T00")}; v2 = {r["policy"]: r["released"] for r in rows if r["table"] == "findw_v2"}
gate("R1 표 40개(권한표 39개 + 저자 표 개정판) × 정책 2가지 × 질의 559개 실행", len(tables) == 40 and len(rows) == 80 and all(r["queries"] == 559 for r in rows), f"표 {len(tables)}, 실행 {len(rows)}, 조직 단위 표시 조각 {len(units)}개")
gate("R2 저장된 수치와 같음: 저자 표(85칸) 공개 조각 기본 348 / R1 켬 325, 저자 표 개정판(86칸) 기본 350", au == {"default": 348, "r1_on": 325} and v2["default"] == 350, f"85칸 {au}, 86칸 {v2}")
gate("R3 조직 단위 표시가 있을 때와 없을 때 질의의 판정(상태, 공개 집합, 조각별 판정과 사유)이 모두 같음", diff == 0, f"다른 질의 {diff}/{sum(r['queries'] for r in rows):,}; 후보가 둘 이상인 질의 {multi:,}건")
ok = all(g[1] for g in G)
json.dump(dict(k=K, tables=len(tables), runs=len(rows), unit_fragments=len(units), differing_queries=diff, multi_candidate_queries=multi, seconds=round(time.time() - t0, 1)), open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E15_unit_fix_regression", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": {"parser": "gpt-4.1-2025-04-14", "source": "저장된 파서 출력, 호출 0"},
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/findw/fragment_unit.csv", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "tools/gen_fragment_unit.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E15:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
