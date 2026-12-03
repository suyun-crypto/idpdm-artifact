#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E20: 낮춰서 답하는 경로 (결정 A10 ②, 2026-11-19). E19 와 같은 입력(질의 559개 × 요청자 16명 = 8,944건, 86칸, 기본 정책, k = 5, 정답 좌표, 파서 호출 0, 난수 없음)을
   하네스의 lower 를 끈 상태와 켠 상태로 돌린다.
   규칙: 요청한 tier 에서 공개된 조각이 없을 때만, 같은 속성에서 대상을 포함하는 가장 가까운 단위의 조각을 한 tier 씩 내려가며 엔진(cl)에 넣고 처음 공개되는 tier 에서 멈춘다.
   1명 단위로 낮춰지는 경우도 그대로 답한다 (2026-11-19 사용자 결정: 권한표가 허용한 단위의 값이다. k 장치는 별도 층).
   점검: 끈 상태 = E19 의 per_query.csv. 켠 상태에서 요청한 상세도로 답한 건은 끈 상태와 공개 집합이 같다.
         낮춰 나간 조각은 독립 정답 경로(Cedar 판정 격자)에서 자격 있고, 질의의 속성과 같고, 범위가 질의의 정답 범위(query_set_v2.csv 의 scope)와 같거나 그 상위이며, tier 가 요청보다 낮다.
   python experiments/E20_lowered_answers/run.py --cedar <cedar>"""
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
GP = GoldParser(); W = H0.world
HOFF = P.Harness(H0.policy, W, GP, H0.grounder, H0.index, K); HON = P.Harness(H0.policy, W, GP, H0.grounder, H0.index, K, lower=True)
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
anc = lambda s, t: t == s or t.startswith(s.rstrip("/") + "/")          # s 가 t 와 같거나 t 의 상위
LAB = {"req": "요청한 상세도", "low": "더 낮은 상세도", "deny": "거부"}
rows, rows_off, lowrows = [], [], []; tot, tot_off = Counter(), Counter(); by_treq, by_req = {}, {}; ndist, pattern = Counter(), Counter(); trans, by_attr, size, status = Counter(), Counter(), Counter(), Counter()
n_unent = n_above = n_req_diff = n_bad_attr = n_bad_scope = n_bad_tier = n_no_scope = n_status = 0
for x in qs:
    t_req = int(x["t_req"]); GP.ov = (x["attr"], t_req); outs, outs_off = {}, {}
    for u in REQ:
        r0 = HOFF.answer(x["query_text_ko"], u); r1 = HON.answer(x["query_text_ko"], u); R0, R = sorted(r0["released"]), sorted(r1["released"])
        outs_off[u] = "요청한 상세도" if R0 else "거부"; tot_off[outs_off[u]] += 1
        n_unent += sum(not O.entitled(u, f)["entitled"] for f in R)
        tiers = [W.frags[f]["tier"] for f in R]; mx = max(tiers) if R else 0; n_above += mx > t_req
        o = "거부" if not R else "요청한 상세도" if mx == t_req else "더 낮은 상세도"
        if R0: n_req_diff += R != R0 or r1["status"] != r0["status"]
        n_status += (r1["status"] == "release:lowered") != (o == "더 낮은 상세도"); status[r1["status"]] += 1
        if o == "더 낮은 상세도":
            n_bad_attr += any(W.frags[f]["attr"] != x["attr"] for f in R); n_bad_tier += any(W.frags[f]["tier"] >= t_req for f in R) or len(set(tiers)) != 1 or r1.get("answered_tier") != mx
            n_no_scope += not x["scope"]; n_bad_scope += any(not anc(W.frags[f]["scope"], x["scope"]) for f in R)
            n = min(W.frags[f]["n"] or 0 for f in R); sz = "1명" if n == 1 else "2~4명" if n < K else "5명 이상"
            trans[f"{t_req}→{mx}"] += 1; by_attr[f"{x['attr']} {t_req}→{mx}"] += 1; size[f"{t_req}→{mx} {r1['target'].kind} {sz}"] += 1
            lowrows.append(dict(query_id=x["query_id"], requester=u, attr=x["attr"], t_req=t_req, answered_tier=mx, target_kind=r1["target"].kind, query_scope=x["scope"], released="|".join(R),
                                released_scope="|".join(sorted({W.frags[f]["scope"] for f in R})), min_n=n, off_status=r0["status"]))
        outs[u] = o; tot[o] += 1; by_treq.setdefault(t_req, Counter())[o] += 1; by_req.setdefault(u, Counter())[o] += 1
    ds = frozenset(outs.values()); ndist[len(ds)] += 1; pattern[" + ".join(sorted(ds))] += 1; d0 = frozenset(outs_off.values())
    rows.append(dict(query_id=x["query_id"], split=x["split"], attr=x["attr"], t_req=t_req, persona=x["persona"], own_outcome=outs.get(x["persona"], ""), n_distinct=len(ds),
                     n_at_requested=sum(v == "요청한 상세도" for v in outs.values()), n_lower=sum(v == "더 낮은 상세도" for v in outs.values()), n_denied=sum(v == "거부" for v in outs.values())))
    rows_off.append(dict(query_id=x["query_id"], split=x["split"], attr=x["attr"], t_req=str(t_req), persona=x["persona"], own_outcome=outs_off.get(x["persona"], ""), n_distinct=str(len(d0)),
                         n_at_requested=str(sum(v == "요청한 상세도" for v in outs_off.values())), n_lower="0", n_denied=str(sum(v == "거부" for v in outs_off.values()))))
def wcsv(name, rs):
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rs[0]), lineterminator="\n"); w.writeheader(); w.writerows(rs)
wcsv("per_query.csv", rows); wcsv("lowered.csv", lowrows)
e19 = list(csv.DictReader(open(ROOT / "experiments/E19_graded_outcomes/per_query.csv", encoding="utf-8")))
n = len(qs) * len(REQ)
gate("S1 실행 수 = 질의 559 × 요청자 16", n == 8944 == sum(tot.values()), f"{sum(tot.values())}")
gate("G0 끈 상태의 질의별 결과 = E19 의 per_query.csv (559행 전부)", rows_off == e19, f"끈 상태 {dict(tot_off)}")
gate("G1 켠 상태에서, 끈 상태에 공개가 있던 건은 공개 집합과 상태가 같음", n_req_diff == 0, f"다른 것 {n_req_diff} / {tot_off['요청한 상세도']}")
gate("G2 공개된 조각이 모두 독립 정답 경로에서 자격 있음", n_unent == 0, f"자격 없는 공개 {n_unent}", "result")
gate("G3 공개 집합의 최고 상세도가 요청한 상세도를 넘지 않음", n_above == 0, f"넘은 것 {n_above}", "result")
gate("G4 낮춰 나간 조각: 질의와 같은 속성, 한 tier 로만 구성, 요청보다 낮은 tier", n_bad_attr == 0 and n_bad_tier == 0, f"속성 다름 {n_bad_attr}, tier 위반 {n_bad_tier}")
gate("G5 낮춰 나간 조각의 범위가 질의의 정답 범위와 같거나 그 상위 (정답 범위가 빈 질의 0)", n_bad_scope == 0 and n_no_scope == 0, f"범위 위반 {n_bad_scope}, 정답 범위 없음 {n_no_scope}")
gate("G6 상태 release:lowered ⇔ 더 낮은 상세도로 답함", n_status == 0, json.dumps(dict(status), ensure_ascii=False))
gate("R1 결과 분포 (보고)", True, json.dumps(dict(tot), ensure_ascii=False), "result")
gate("R2 질의마다 요청자 16명에 걸친 서로 다른 결과의 수 (보고)", True, json.dumps({str(k): v for k, v in sorted(ndist.items())}) + " | " + json.dumps(dict(pattern.most_common()), ensure_ascii=False), "result")
gate("R3 낮춰진 건의 tier 이동, 속성, 단위 크기 (보고)", True, json.dumps(dict(sorted(trans.items())), ensure_ascii=False) + " | " + json.dumps(dict(sorted(by_attr.items())), ensure_ascii=False) + " | " + json.dumps(dict(sorted(size.items())), ensure_ascii=False), "result")
summary = dict(k=K, table="spec/findw_v2 (86칸)", queries=len(qs), requesters=len(REQ), runs=n, totals_off=dict(tot_off), totals=dict(tot), by_requested_tier={str(k): dict(v) for k, v in sorted(by_treq.items())},
               by_requester={u: dict(v) for u, v in by_req.items()}, distinct_outcomes_per_query={str(k): v for k, v in sorted(ndist.items())}, outcome_patterns=dict(pattern.most_common()),
               lowered_transitions=dict(sorted(trans.items())), lowered_by_attr=dict(sorted(by_attr.items())), lowered_by_unit_size=dict(sorted(size.items())),
               queries_with_lowered=sum(r["n_lower"] > 0 for r in rows), seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n_, "pass": p, "detail": d, "kind": k} for n_, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E20_lowered_answers", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "note": "하네스에 정답 좌표를 넣음. 파서 호출 0. lower 끔/켬",
           "cedar_binary_sha256": sha(a.cedar), "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "spec/findw_v2/policy_cell.csv", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl", "experiments/E19_graded_outcomes/per_query.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", Path(__file__).resolve()]) if p.stat().st_size}, "versions": {"python": platform.python_version()}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary["by_requested_tier"], ensure_ascii=False)); print("E20:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
