#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E23: 허용 상세도 도달률 (2026-11-19 결정). E20 과 같은 입력(질의 559개 × 요청자 16명 = 8,944건, 86칸, 기본 정책, k = 5, 정답 좌표, 파서 호출 0, 난수 없음).
   건마다 '기준 tier' 를 엔진의 판정(cl)과 낮춤 경로(search_lower, lower_answer)를 쓰지 않고 구한다:
     요청한 tier: 검색(search, 권한 판단 없음)이 낸 후보 중 독립 정답 경로(Cedar 판정 격자)에서 자격 있는 조각이 하나라도 있으면 그 tier.
     더 낮은 tier: 같은 속성·기간이고 범위가 질의의 정답 범위(query_set_v2.csv 의 scope)와 같거나 그 상위인 조각을 이 파일에서 직접 고른다.
       기준 N (가장 가까운 단위): tier 마다 범위가 가장 긴 조각만 본다 (낮춤 규칙이 정한 후보와 같은 뜻).
       기준 A (모든 상위 단위): 범위가 같거나 상위인 조각을 모두 본다.
     기준 tier = 요청 이하에서 자격 있는 조각이 있는 가장 높은 tier. 없으면 0 (거부가 맞다).
   도달 = 하네스가 답한 tier 가 기준 tier 와 같음. 미달 = 더 낮음(또는 거부). 초과 = 더 높음.
   낮춤을 끈 상태와 켠 상태를 둘 다 센다.
   python experiments/E23_reach_rate/run.py --cedar <cedar>"""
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
GP = GoldParser(); W = H0.world; F = W.frags
HOFF = P.Harness(H0.policy, W, GP, H0.grounder, H0.index, K); HON = P.Harness(H0.policy, W, GP, H0.grounder, H0.index, K, lower=True)
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
anc = lambda s, t: t == s or t.startswith(s.rstrip("/") + "/")          # s 가 t 와 같거나 t 의 상위
BY = {}
for fid in sorted(F): BY.setdefault((F[fid]["attr"], F[fid]["tier"]), []).append(fid)
def covering(attr, t, scope, period):
    """이 파일의 독립 선택: 같은 속성·tier·기간, 범위가 scope 와 같거나 상위. -> (모두, 가장 가까운 단위만)"""
    al = [f for f in BY.get((attr, t), ()) if (period is None or F[f]["period"] == period) and anc(F[f]["scope"], scope)]
    if not al: return [], []
    m = max(len(F[f]["scope"]) for f in al)
    return al, [f for f in al if len(F[f]["scope"]) == m]
ent = lambda u, fs: any(O.entitled(u, f)["entitled"] for f in fs)
cnt = {m: {b: Counter() for b in ("N", "A")} for m in ("off", "on")}; ref_dist = {"N": Counter(), "A": Counter()}; ans = Counter()
by_treq = {}; by_req = {}; short = []; n_over = n_anchor = 0
for x in qs:
    t_req = int(x["t_req"]); GP.ov = (x["attr"], t_req)
    for u in REQ:
        r0 = HOFF.answer(x["query_text_ko"], u); r1 = HON.answer(x["query_text_ko"], u)
        a0 = t_req if r0["released"] else 0; a1 = max((F[f]["tier"] for f in r1["released"]), default=0)
        ans["요청한 상세도" if a1 == t_req else "더 낮은 상세도" if a1 else "거부"] += 1
        per = r0["parse"].get("period"); refN = refA = 0; nearest_ent = {}
        if ent(u, r0["candidates"]): refN = refA = t_req
        else:
            for t in range(t_req - 1, 0, -1):
                al, nr = covering(x["attr"], t, x["scope"], per)
                eA, eN = ent(u, al), ent(u, nr); nearest_ent[t] = (len(nr), eN, len(al), eA)
                if eA and not refA: refA = t
                if eN and not refN: refN = t
                if refA and refN: break
        ref_dist["N"][refN] += 1; ref_dist["A"][refA] += 1
        for m, av in (("off", a0), ("on", a1)):
            for b, rv in (("N", refN), ("A", refA)):
                c = "도달" if av == rv else "미달" if av < rv else "초과"
                cnt[m][b][c + (" (답함)" if rv else " (거부가 맞음)")] += 1
        n_over += a1 > refA
        by_treq.setdefault(t_req, Counter())["도달" if a1 == refN else "미달" if a1 < refN else "초과"] += 1
        by_req.setdefault(u, Counter())["도달" if a1 == refN else "미달" if a1 < refN else "초과"] += 1
        if a1 != refN or a1 != refA:
            short.append(dict(query_id=x["query_id"], requester=u, attr=x["attr"], t_req=t_req, answered=a1, ref_nearest=refN, ref_any=refA, target_kind=r1["target"].kind if r1.get("target") else "",
                              status=r1["status"], n_candidates_req=len(r0["candidates"]), query_scope=x["scope"], lower_check=json.dumps(nearest_ent)))
if short:
    with open(OUT / "not_reached.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(short[0]), lineterminator="\n"); w.writeheader(); w.writerows(short)
n = len(qs) * len(REQ); e20 = json.load(open(ROOT / "experiments/E20_lowered_answers/summary.json", encoding="utf-8"))
def rate(c):
    d = c["도달 (답함)"] + c["도달 (거부가 맞음)"]; ansable = sum(v for k, v in c.items() if k.endswith("(답함)"))
    return dict(reached=d, runs=n, rate=round(d / n, 4), answerable=ansable, reached_answerable=c["도달 (답함)"], rate_answerable=round(c["도달 (답함)"] / ansable, 4) if ansable else None, detail=dict(sorted(c.items())))
res = {m: {b: rate(cnt[m][b]) for b in ("N", "A")} for m in ("off", "on")}
gate("S1 실행 수 = 질의 559 × 요청자 16", n == 8944 == sum(ans.values()), f"{sum(ans.values())}")
gate("G0 켠 상태의 결과 분포 = E20 의 summary.json", dict(ans) == e20["totals"], json.dumps(dict(ans), ensure_ascii=False))
gate("G1 답한 tier 가 기준 A (모든 상위 단위)를 넘는 건 0", n_over == 0, f"넘은 것 {n_over}")
gate("G2 기준 N 의 tier 는 기준 A 의 tier 이하", all(r["ref_nearest"] <= r["ref_any"] for r in short), "위반 0" if all(r["ref_nearest"] <= r["ref_any"] for r in short) else "위반 있음")
for m in ("off", "on"):
    for b in ("N", "A"):
        r = res[m][b]; gate(f"R 도달률, 낮춤 {'끔' if m == 'off' else '켬'}, 기준 {b} (보고)", True, f"전체 {r['reached']}/{n} = {r['rate']}, 답할 수 있는 건 {r['reached_answerable']}/{r['answerable']} = {r['rate_answerable']} | {json.dumps(r['detail'], ensure_ascii=False)}", "result")
summary = dict(k=K, table="spec/findw_v2 (86칸)", queries=len(qs), requesters=len(REQ), runs=n, answered=dict(ans), reference_tier={b: {str(k): v for k, v in sorted(ref_dist[b].items())} for b in ref_dist}, reach=res,
               by_requested_tier_on_N={str(k): dict(v) for k, v in sorted(by_treq.items())}, by_requester_on_N={u: dict(v) for u, v in by_req.items()}, not_reached_rows=len(short), seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n_, "pass": p, "detail": d, "kind": k} for n_, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E23_reach_rate", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "note": "하네스에 정답 좌표를 넣음. 파서 호출 0. 기준 tier 는 Cedar 판정 격자와 이 파일의 조각 선택으로 구함",
           "cedar_binary_sha256": sha(a.cedar), "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "spec/findw_v2/policy_cell.csv", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl", "experiments/E20_lowered_answers/summary.json")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", Path(__file__).resolve()]) if p.stat().st_size}, "versions": {"python": platform.python_version()}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E23:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
