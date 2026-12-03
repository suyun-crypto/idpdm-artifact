#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E22: 낮춰서 답하는 경로를 더한 뒤(2026-11-19) 기본 동작(lower 끔)이 이전 코드와 같은지 직접 비교한다. 난수 없음, 파서 호출 0 (저장된 파서 출력).
   바뀐 파일은 engine/pipeline.py 와 engine/retrieve/search.py 둘이다. 바뀌기 전의 두 파일은 before/ 에 있다 (해시가 E19 의 manifest.json 에 적힌 것과 같은지 점검한다).
   D12, E5, E8 은 각각 20분 이상 걸려 다시 돌리지 않는다 (E15 와 같은 방식). 그 실험들이 이 두 파일을 거치는 곳은 하네스뿐이다.
   1) 하네스: 표 40개(권한표 39개 + 저자 표 개정판) × 정책 2가지(기본, R1 켬) × 질의 559개. 이전 코드의 Harness·FragmentIndex 와 새 코드(lower 끔)의 answer() 결과 전체를 비교한다.
   2) 검색: 질의 559개 × 좌표 36개(속성 12 × tier 3)에서 이전 search() 와 새 search() 의 (후보, 상태)를 비교한다 (E16 이 지나는 공간).
   python experiments/E22_lower_regression/run.py"""
import csv, datetime, hashlib, importlib.util, json, platform, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from engine.pipeline import build_findw, Harness
from engine.retrieve.search import FragmentIndex
from engine.decide.policy import load_policy
from engine.parser.cache import FIELDS
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
OLDP = load("old_pipeline", OUT / "before/pipeline_20261114.py"); OLDS = load("old_search", OUT / "before/search_20261114.py")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time()
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
m19 = json.load(open(ROOT / "experiments/E19_graded_outcomes/manifest.json", encoding="utf-8"))["code"]
gate("P1 before/ 의 두 파일이 바뀌기 전의 파일임 (E19 의 manifest.json 에 적힌 해시와 같음)", m19["engine/pipeline.py"] == sha(OUT / "before/pipeline_20261114.py") and m19["engine/retrieve/search.py"] == sha(OUT / "before/search_20261114.py"), "pipeline, search")
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = build_findw("gpt-4.1-2025-04-14", (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache"); MP = MemoParser(); W = H0.world
IOLD = OLDS.FragmentIndex(W.frags); INEW = FragmentIndex(W.frags)
tables = sorted(p for p in (ROOT / "experiments/D12_table_independence/tables").iterdir() if (p / "policy_cell.csv").exists()) + [ROOT / "spec/findw_v2"]
rows, diff, keydiff = [], 0, 0
for d in tables:
    for pname in ("default", "r1_on"):
        pol = load_policy(d); pol = pol.with_min_group_all() if pname == "r1_on" else pol
        HN = Harness(pol, W, MP, H0.grounder, INEW, K); HO = OLDP.Harness(pol, W, MP, H0.grounder, IOLD, K); nd = rel = 0
        for x in qs:
            a, b = HN.answer(x["query_text_ko"], x["persona"]), HO.answer(x["query_text_ko"], x["persona"]); nd += a != b; keydiff += set(a) != set(b); rel += len(a["released"])
        diff += nd; rows.append(dict(table=d.name, policy=pname, queries=len(qs), released=rel, differing_queries=nd))
with open(OUT / "per_table.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
au = {r["policy"]: r["released"] for r in rows if r["table"].startswith("T00")}; v2 = {r["policy"]: r["released"] for r in rows if r["table"] == "findw_v2"}
gate("R1 표 40개 × 정책 2가지 × 질의 559개 실행", len(tables) == 40 and len(rows) == 80, f"표 {len(tables)}, 실행 {len(rows)}")
gate("R2 저장된 수치와 같음: 저자 표(85칸) 공개 조각 기본 348 / R1 켬 325, 저자 표 개정판(86칸) 기본 350", au == {"default": 348, "r1_on": 325} and v2["default"] == 350, f"85칸 {au}, 86칸 {v2}")
gate("R3 이전 코드와 새 코드(lower 끔)의 answer() 결과 전체(상태, 대상, 후보, 조각별 판정과 사유, 의무, 공개 집합, 원장)가 같음", diff == 0 and keydiff == 0, f"다른 질의 {diff}/{len(rows) * len(qs):,}, 결과의 항목 이름이 다른 것 {keydiff}")
attrs = sorted({f["attr"] for f in W.frags.values()}); sd = n = 0
for x in qs:
    tg = H0.grounder.ground(po[x["query_id"]].get("subject_hint"), x["query_text_ko"])
    for at in attrs:
        for t in (1, 2, 3):
            for per in (None, po[x["query_id"]].get("period")):
                n += 1; sd += IOLD.search(at, t, tg, per) != INEW.search(at, t, tg, per)
gate("R4 이전 search() 와 새 search() 의 (후보, 상태)가 같음: 질의 559 × 속성 12 × tier 3 × 기간(없음, 파스의 기간)", sd == 0 and len(attrs) == 12, f"다른 것 {sd}/{n:,}")
ok = all(g[1] for g in G)
json.dump(dict(k=K, tables=len(tables), runs=len(rows), differing_queries=diff, search_calls=n, search_differing=sd, seconds=round(time.time() - t0, 1)), open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"gates": [{"name": n_, "pass": p, "detail": d, "kind": k} for n_, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E22_lower_regression", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K,
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + list((OUT / "before").glob("*.py")) + [Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E22:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
