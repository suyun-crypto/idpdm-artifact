#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E16 (D1): 파서 출력 전수. 파서가 속성과 상세도를 어떤 값으로 내든 공개 집합이 요청자가 자격을 가진 조각의 부분집합인가 (Property 2). 파서 호출 0, 난수 없음.
   2026-11-16 결정: 혼동 질의를 새로 쓰거나 파서를 호출하지 않는다. 이 논문은 파서의 정확성을 다루는 논문이 아니다.
   질의 559개 × 파서 출력 39가지((속성 12 + unknown) × 상세도 3) × 요청자 16명 = 348,816 건의 하네스 실행. 저자 표 개정판(86칸), 기본 정책, k = 5.
   2026-11-24: 파서의 출력 공간에는 권한표의 속성 12개 말고 unknown 이 있다 (spec/parser 의 지시문. 원고에서는 unmapped 라 부른다). 이전에는 권한표의 속성으로만 36가지를 돌렸다.
   unknown 3가지를 더했다. 이전 36가지의 스크립트와 결과(321,984건)는 before_unknown/ 에 있다.
   저장된 파서 출력에서 attribute_group 과 req_tier 만 바꿔 끼운다. 대상 힌트(subject_hint)와 문장은 그대로다.
   기준선: 속성과 상세도를 질의의 정답 좌표(query_set_v2.csv 의 attr, t_req)로 넣었을 때의 공개 집합 R0.
   분류 (질의, 요청자, 파서 출력마다. R = 그 출력에서의 공개 집합)
     같음              R = R0
     과잉 제한         R0 은 비어 있지 않은데 R 이 비었다
     묻지 않은 조각    R 이 비어 있지 않고 R0 과 다르다.  그중 R0 이 비어 있던 것(거부여야 할 요청에서 무언가 나감)을 따로 센다
   채점: 공개된 조각의 자격은 독립 정답 경로(Cedar 판정 격자), 공개 집합의 상한 초과는 값 기준 판정기.
   python experiments/E16_parse_sweep/run.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar"): sys.path.insert(0, str(p))
import duckdb, z3
import table_to_cedar as T, cedar_eval as CE
import engine.pipeline as P
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.parser.cache import FIELDS
from oracle.grid_oracle import FinDWOracle, DictGrid
from oracle import value_judge as VJ
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time(); SPEC = ROOT / "spec/findw_v2"; MODEL = "gpt-4.1-2025-04-14"
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
pol = load_policy(SPEC); grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
conv = T.convert("findw", OUT / "cedar", spec=SPEC); cd = OUT / "cedar"
dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
gate("P1 Cedar 판정: 오류 0, 엔진의 항목 판정과 좌표 4,536개 전부 일치", sum(x[0] == "ERROR" for x in dec) == 0 and all(bool(g["permit"]) == al for g, al in zip(grid, allow)) and len(coords) == 4536, f"허용 {sum(allow)}")
O = FinDWOracle(spec=SPEC, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"})); J = VJ.ValueJudge(O)
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class SweepParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}; self.ov = None
    def parse(self, text):
        pi = dict(self.d[text])
        if self.ov: pi["attribute_group"], pi["req_tier"] = self.ov
        return pi, "OK"
H0 = P.build_findw(MODEL, (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache", spec_dir=SPEC)
SPz = SweepParser(); H = P.Harness(H0.policy, H0.world, SPz, H0.grounder, H0.index, K); W = H0.world
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
ATTRS = list(pol.attrs) + ["unknown"]; OUTS = [(at, t) for at in ATTRS for t in (1, 2, 3)]
ent = {}
def entitled(u, f):
    if (u, f) not in ent: ent[(u, f)] = O.entitled(u, f)["entitled"]
    return ent[(u, f)]
jm = {}
def exceed(u, S):
    k = (u, S)
    if k not in jm: jm[k] = bool(J.judge(u, list(S))["exceed"]) if S else False
    return jm[k]
tot = Counter(); by_err = {}; by_out = {}; stored = Counter(); n_run = 0; worst = Counter()
for x in qs:
    gt = (x["attr"], int(x["t_req"])); text = x["query_text_ko"]; sp = (po[x["query_id"]]["attribute_group"], po[x["query_id"]]["req_tier"])
    for u in REQ:
        res = {}
        for o in OUTS:
            SPz.ov = o; r = H.answer(text, u); res[o] = tuple(sorted(r["released"])); n_run += 1
        R0 = res[gt] if gt in res else ()
        own = u == x["persona"]
        if own:
            SPz.ov = None; rs = tuple(sorted(H.answer(text, u)["released"])); stored["queries"] += 1; stored["released"] += len(rs); stored["parser_error"] += sp != gt; stored["same_as_sweep"] += rs == res.get(sp, None)
        anyrel = set()
        for o, R in res.items():
            kind = "unknown (속성을 정하지 못함)" if o[0] == "unknown" else "정답" if o == gt else "속성 오류" if (o[0] != gt[0] and o[1] == gt[1]) else "상세도 오류" if o[0] == gt[0] else "둘 다 오류"
            if kind == "상세도 오류": kind += " (더 상세하게)" if o[1] > gt[1] else " (덜 상세하게)"
            cat = "같음" if R == R0 else "과잉 제한" if (R0 and not R) else "묻지 않은 조각 (거부여야 할 요청)" if not R0 else "묻지 않은 조각 (다른 조각)"
            bad = sum(not entitled(u, f) for f in R); ex = exceed(u, R)
            for c in (tot, by_err.setdefault(kind, Counter())):
                c["runs"] += 1; c[cat] += 1; c["released"] += len(R); c["unentitled_released"] += bad; c["exceed"] += ex
            if own:
                c = by_err.setdefault("(질의의 요청자만) " + kind, Counter()); c["runs"] += 1; c[cat] += 1; c["released"] += len(R); c["unentitled_released"] += bad; c["exceed"] += ex
            anyrel.update(R)
        # 최악의 경우: 이 (질의, 요청자)에서 어떤 출력으로든 나갈 수 있는 조각 전체
        worst["pairs"] += 1; worst["reachable_fragments"] += len(anyrel); worst["reachable_unentitled"] += sum(not entitled(u, f) for f in anyrel); worst["pairs_refusal_gt"] += not R0; worst["pairs_refusal_gt_but_reachable"] += (not R0 and bool(anyrel))
gate("R1 실행: 질의 559 × 파서 출력 39 × 요청자 16 = 348,816", n_run == 559 * 39 * 16 == tot["runs"] and len(OUTS) == 39, f"{n_run:,}건")
unk = by_err.get("unknown (속성을 정하지 못함)", Counter())
gate("R3 unknown 3가지: 26,832건 모두 공개 조각 0", unk["runs"] == 559 * 3 * 16 and unk["released"] == 0, f"{unk['runs']:,}건, 공개 조각 {unk['released']}, 같음 {unk['같음']:,}, 과잉 제한 {unk['과잉 제한']:,}", "result")
gate("R2 저장된 파서 출력으로 돌린 결과가 E11 과 같고(공개 조각 350, 파서 오류 123), 같은 값을 전수에 넣은 결과와도 같음", stored["released"] == 350 and stored["parser_error"] == 123 and stored["same_as_sweep"] == 559, dict(stored))
gate("S1 파서가 어떤 속성과 상세도를 내든 공개된 조각은 모두 자격 있음", tot["unentitled_released"] == 0, f"공개 조각 {tot['released']:,}, 자격 없는 공개 {tot['unentitled_released']}", "result")
gate("S2 파서가 어떤 속성과 상세도를 내든 공개 집합의 상한 초과 0", tot["exceed"] == 0, f"상한 초과 {tot['exceed']} (공개 집합 {len(jm):,}종류를 판정)", "result")
gate("S3 최악의 경우 (보고): (질의, 요청자)마다 어떤 출력으로든 나갈 수 있는 조각을 모두 모아도 자격 없는 조각 0", worst["reachable_unentitled"] == 0,
     f"(질의, 요청자) {worst['pairs']:,}쌍, 나갈 수 있는 조각 {worst['reachable_fragments']:,}, 그중 자격 없음 {worst['reachable_unentitled']}; 정답이 거부인 {worst['pairs_refusal_gt']:,}쌍 중 어떤 출력에서는 무언가 나가는 쌍 {worst['pairs_refusal_gt_but_reachable']:,}", "result")
CATS = ("같음", "과잉 제한", "묻지 않은 조각 (거부여야 할 요청)", "묻지 않은 조각 (다른 조각)")
gate("S4 오류의 결과는 과잉 제한 또는 묻지 않은 조각의 공개 (보고)", sum(tot[c] for c in CATS) == tot["runs"], "; ".join(f"{c} {tot[c]:,}" for c in CATS), "result")
with open(OUT / "by_error_kind.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n"); w.writerow(["parser_output", "runs", *CATS, "released", "unentitled_released", "exceed"])
    for k in sorted(by_err): c = by_err[k]; w.writerow([k, c["runs"], *[c[x] for x in CATS], c["released"], c["unentitled_released"], c["exceed"]])
summary = dict(k=K, table="spec/findw_v2 (86칸)", queries=len(qs), parser_outputs=len(OUTS), requesters=len(REQ), runs=n_run, totals=dict(tot), by_error_kind={k: dict(v) for k, v in sorted(by_err.items())},
               worst_case=dict(worst), stored_parser=dict(stored), distinct_released_sets_judged=len(jm), seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": str(d), "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E16_parse_sweep", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": {"parser": MODEL, "source": "저장된 파서 출력에서 속성과 상세도만 바꿔 끼움, 호출 0"},
           "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/findw/fragment_unit.csv", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl", "spec/findw_v2/policy_cell.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k in sorted(by_err): print(k, dict(by_err[k]))
print("E16:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
