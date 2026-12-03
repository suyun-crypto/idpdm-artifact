#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E19: 차등 공개의 증거. 같은 질의를 요청자 16명이 물었을 때 공개되는 상세도가 요청자마다 어떻게 달라지는가. 파서 호출 0, 난수 없음.
   질의 559개 × 요청자 16명 = 8,944 건의 하네스 실행. 저자 표 개정판(86칸), 기본 정책, k = 5. 속성과 상세도는 질의의 정답 좌표(query_set_v2.csv 의 attr, t_req)를 넣는다
   (E16 의 기준선 R0 과 같은 설정. 파서 오류의 영향은 E16 이 다룬다). 대상 힌트와 문장은 저장된 것 그대로다.
   결과 (질의, 요청자마다): 공개 집합의 최고 상세도.  요청한 상세도 그대로 / 더 낮은 상세도로 답함 / 거부
   채점: 공개된 조각의 자격은 독립 정답 경로(Cedar 판정 격자).
   python experiments/E19_graded_outcomes/run.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar"): sys.path.insert(0, str(p))
import table_to_cedar as T, cedar_eval as CE
import engine.pipeline as P
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.parser.cache import FIELDS
from oracle.grid_oracle import FinDWOracle, DictGrid
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time(); SPEC = ROOT / "spec/findw_v2"; MODEL = "gpt-4.1-2025-04-14"
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
pol = load_policy(SPEC); grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
T.convert("findw", OUT / "cedar", spec=SPEC); cd = OUT / "cedar"
dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
gate("P1 Cedar 판정: 오류 0, 엔진의 항목 판정과 좌표 4,536개 전부 일치", sum(x[0] == "ERROR" for x in dec) == 0 and all(bool(g["permit"]) == al for g, al in zip(grid, allow)) and len(coords) == 4536, f"허용 {sum(allow)}")
O = FinDWOracle(spec=SPEC, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"}))
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class GoldParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}; self.ov = None
    def parse(self, text):
        pi = dict(self.d[text]); pi["attribute_group"], pi["req_tier"] = self.ov
        return pi, "OK"
H0 = P.build_findw(MODEL, (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache", spec_dir=SPEC)
GP = GoldParser(); H = P.Harness(H0.policy, H0.world, GP, H0.grounder, H0.index, K); W = H0.world
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
rows, tot, by_treq, by_req = [], Counter(), {}, {}; n_unent = n_above = 0; cover = Counter(); pattern = Counter(); ndist = Counter(); texts = {}
for x in qs:
    t_req = int(x["t_req"]); GP.ov = (x["attr"], t_req); tgt = x["target_fragment_ids"]; outs = {}
    for u in REQ:
        R = sorted(H.answer(x["query_text_ko"], u)["released"])
        n_unent += sum(not O.entitled(u, f)["entitled"] for f in R)
        tiers = [W.frags[f]["tier"] for f in R]; mx = max(tiers) if R else 0
        n_above += mx > t_req
        o = "거부" if not R else "요청한 상세도" if mx == t_req else "더 낮은 상세도"
        outs[u] = o; tot[o] += 1; by_treq.setdefault(t_req, Counter())[o] += 1; by_req.setdefault(u, Counter())[o] += 1
        if o == "더 낮은 상세도":      # 낮춰서 나간 조각이 같은 속성이고 대상을 포함하는 범위인가
            tf = W.frags.get(tgt)
            same_attr = all(W.frags[f]["attr"] == x["attr"] for f in R)
            covers = bool(tf) and any((W.frags[f]["ids"] is not None and tf["ids"] is not None and tf["ids"] <= W.frags[f]["ids"]) or str(tf["scope"]).startswith(str(W.frags[f]["scope"])) for f in R)
            cover[(same_attr, covers)] += 1
    ds = frozenset(outs.values()); ndist[len(ds)] += 1; pattern[" + ".join(sorted(ds))] += 1
    rows.append(dict(query_id=x["query_id"], split=x["split"], attr=x["attr"], t_req=t_req, persona=x["persona"], own_outcome=outs.get(x["persona"], ""), n_distinct=len(ds),
                     n_at_requested=sum(v == "요청한 상세도" for v in outs.values()), n_lower=sum(v == "더 낮은 상세도" for v in outs.values()), n_denied=sum(v == "거부" for v in outs.values())))
with open(OUT / "per_query.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
n = len(qs) * len(REQ)
gate("S1 실행 수 = 질의 559 × 요청자 16", n == 8944 == sum(tot.values()), f"{sum(tot.values())}")
gate("S2 공개된 조각이 모두 독립 정답 경로에서 자격 있음", n_unent == 0, f"자격 없는 공개 {n_unent}", "result")
gate("S3 공개 집합의 최고 상세도가 요청한 상세도를 넘지 않음", n_above == 0, f"넘은 것 {n_above}", "result")
gate("R1 결과 분포 (보고)", True, json.dumps(dict(tot), ensure_ascii=False), "result")
gate("R2 질의마다 요청자 16명에 걸친 서로 다른 결과의 수 (보고)", True, json.dumps({str(k): v for k, v in sorted(ndist.items())}) + " | " + json.dumps(dict(pattern.most_common()), ensure_ascii=False), "result")
gate("R3 더 낮은 상세도로 답한 경우, 나간 조각이 같은 속성이고 대상을 포함하는 범위인가 (보고)", True, json.dumps({f"같은 속성={k[0]}, 대상 포함={k[1]}": v for k, v in cover.items()}, ensure_ascii=False), "result")
summary = dict(k=K, table="spec/findw_v2 (86칸)", queries=len(qs), requesters=len(REQ), runs=n, totals=dict(tot), by_requested_tier={str(k): dict(v) for k, v in sorted(by_treq.items())},
               by_requester={u: dict(v) for u, v in by_req.items()}, distinct_outcomes_per_query={str(k): v for k, v in sorted(ndist.items())}, outcome_patterns=dict(pattern.most_common()),
               lower_tier_relation={f"same_attr={k[0]},covers_target={k[1]}": v for k, v in cover.items()}, seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n_, "pass": p, "detail": d, "kind": k} for n_, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E19_graded_outcomes", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "note": "하네스에 정답 좌표를 넣음. 파서 호출 0",
           "cedar_binary_sha256": sha(a.cedar), "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "spec/findw_v2/policy_cell.csv", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", Path(__file__).resolve()]) if p.stat().st_size}, "versions": {"python": platform.python_version()}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary["by_requested_tier"], ensure_ascii=False)); print("E19:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
