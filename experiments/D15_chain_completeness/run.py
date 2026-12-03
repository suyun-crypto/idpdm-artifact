#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D15: 쌍 단위 검사가 세 조각 이상의 결합에서 어디까지 충분한가. 판정 계층만, 난수 없음, API 호출 없음, k = 5. 엔진과 판정기는 고치지 않는다.
   가설 T3 (사슬 완전성): 공개된 조각들의 대상 집합이 포함 관계의 사슬을 이루면, 쌍 단위 검사를 통과한 공개 집합에서는 조각 수와 무관하게 상한 초과가 없다.
   가설 T4 (한계의 위치): 사슬이 아닌 조합에서는 쌍 단위 검사를 모두 통과하고도 상한 초과가 나는 세 조각이 있을 수 있다.
   조각: E14 의 것 (하위 포함 10명 이상 단위 12개의 인건비 조각 + 단위 × 성별, 단위 × 입사 시기의 부분집합 조각 46개). 요청자: E10, E14 와 같은 5명.
   세션: 조각을 하나씩 물으며 공개된 것을 원장에 더한다 (E14 의 session 과 같음). 작은 것부터와 큰 것부터 두 순서.
     chain3, chain4   대상 집합이 진부분집합 관계로 이어지는 조각 셋, 넷 (전수: 150개, 50개)
     triple           사슬이 아니고 구성원이 겹치는 쌍이 하나 이상 있는 조각 셋 (전수: 12,292개)
   채점: 세션이 끝난 뒤 공개된 조각 전체를 값 기준 판정기에 넣는다. 요청자 본인의 급여는 아는 값으로 본다. 다 주었을 때(k 없음)의 상한 초과도 센다 (시험이 공허하지 않은지).
   python experiments/D15_chain_completeness/run.py --cedar <cedar> --req <0..4> [--max-seconds 150]    (요청자마다 따로. 끊기면 다시 실행하면 이어서 돈다. 종료 코드 3 = 남음)
   python experiments/D15_chain_completeness/run.py --cedar <cedar> --aggregate"""
import argparse, csv, datetime, hashlib, itertools, json, platform, sys, time
from collections import Counter
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--req", type=int); ap.add_argument("--max-seconds", type=float, default=150); ap.add_argument("--aggregate", action="store_true"); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time()
REQS = [("T_author_v2", "S_ACC:E_S_ACC"), ("T_linear", "B_BR:E_B_BR"), ("T_linear", "B_RHQ:E_B_RHQ"), ("T_linear", "F_SEC:E_F_SEC"), ("T_linear", "H_GRP:E_H_GRP")]
TABLES = {"T_author_v2": ROOT / "spec/findw_v2", "T_linear": ROOT / "experiments/D12_table_independence/tables/T37_linear_functional"}
KINDS = ("chain3", "chain4", "triple")
if a.aggregate:
    G = []
    def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
    P = [json.load(open(OUT / "parts" / f"req{i}.json", encoding="utf-8")) for i in range(5) if (OUT / "parts" / f"req{i}.json").exists()]
    gate("G1 요청자 5명이 모두 끝까지 실행됨", len(P) == 5 and all(p["done"] for p in P), f"{[(p['requester'], p['done']) for p in P]}")
    gate("G2 Cedar 판정 오류 0, 엔진의 항목 판정과 전건 일치, 최소 집단 크기 조건 없음", all(p["cedar"]["errors"] == 0 and p["cedar"]["engine_disagree"] == 0 and p["cedar"]["min_group_size"] == {} for p in P), f"{len(P)}회")
    tot = {k: Counter() for k in KINDS}
    for p in P:
        for k in KINDS: tot[k].update(p["tot"][k])
    gate("G3 세션 수 = (사슬 150 + 50, 세 조각 12,292) × 순서 2 × 요청자 5", (tot["chain3"]["sessions"], tot["chain4"]["sessions"], tot["triple"]["sessions"]) == (1500, 500, 122920), json.dumps({k: tot[k]["sessions"] for k in KINDS}))
    gate("T3 사슬: 엔진이 공개한 집합의 상한 초과 세션 (0 이면 가설과 일치)", tot["chain3"]["exceed_sessions"] == 0 and tot["chain4"]["exceed_sessions"] == 0, f"chain3 {tot['chain3']['exceed_sessions']}/{tot['chain3']['sessions']}, chain4 {tot['chain4']['exceed_sessions']}/{tot['chain4']['sessions']}", "result")
    gate("T3 의 대조 (보고): 사슬을 다 주었을 때(k 없음) 상한 초과가 나는 세션, 엔진이 하나 이상 보류한 세션", True, "; ".join(f"{k}: 다 주면 초과 {tot[k]['exceed_if_all']}, 보류 있음 {tot[k]['withheld_sessions']}, 전부 공개 {tot[k]['all_released']}" for k in ("chain3", "chain4")), "result")
    gate("T4 사슬이 아닌 세 조각 (보고): 엔진이 공개한 집합의 상한 초과 세션, 그중 세 조각이 모두 공개된 것", True, f"상한 초과 {tot['triple']['exceed_sessions']}/{tot['triple']['sessions']}, 그중 셋 모두 공개 {tot['triple']['exceed_all_released']}; 다 주면 초과 {tot['triple']['exceed_if_all']}, 보류 있음 {tot['triple']['withheld_sessions']}, 전부 공개 {tot['triple']['all_released']}", "result")
    ex = [e for p in P for e in p["examples"]]
    with open(OUT / "exceed_examples.csv", "w", newline="", encoding="utf-8") as f:
        cols = ["requester", "kind", "order", "seq", "sizes", "released", "exceed"]; w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n"); w.writeheader(); w.writerows(ex)
    ok = all(g[1] for g in G)
    json.dump(dict(k=K, totals={k: dict(sorted(v.items())) for k, v in tot.items()}, by_requester=[dict(requester=p["requester"], tot=p["tot"]) for p in P], exceed_examples=len(ex)), open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"experiment": "D15_chain_completeness", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "cedar_binary_sha256": sha(a.cedar),
               "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/findw/subtree_fragments_pb.csv", "spec/findw_v2/policy_cell.csv", "experiments/D12_table_independence/tables/T37_linear_functional/policy_cell.csv")},
               "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "tools/gen_subtree_fragments.py", Path(__file__).resolve()]) if p.stat().st_size},
               "versions": {"python": platform.python_version()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("D15:", "전부 통과" if ok else "게이트 실패"); sys.exit(0 if ok else 1)
import table_to_cedar as T, cedar_eval as CE, gen_subtree_fragments as GS
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
tname, ukey = REQS[a.req]; d = TABLES[tname]; part = OUT / "parts" / f"req{a.req}.json"
ROWS = list(csv.DictReader(open(GS.OUT, encoding="utf-8"))) if hasattr(GS, "OUT") else GS.build()
W = FinDWWorld(); UN = [r for r in ROWS if r["kind"] == "unit"]; SUB = [r for r in ROWS if r["kind"] == "subset"]; assert len(UN) == 12 and len(SUB) == 46
for r in ROWS:
    ids = frozenset(r["subject_ids"].split(",")); sub = r["kind"] == "subset"
    W.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09U", period="2018-01-01", tier=int(r["tier"]), attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]), cls=1, handling="none",
                                     canary=None, narrative=r["narrative"], subset=sub, unit=not sub, unit_ids=frozenset(next(u for u in UN if u["fragment_id"] == r["unit_fragment"])["subject_ids"].split(",")) if sub else None)
IDS = {r["fragment_id"]: W.frags[r["fragment_id"]]["ids"] for r in ROWS}; FL = sorted(IDS, key=lambda f: (len(IDS[f]), f)); up = {x: [y for y in FL if IDS[x] < IDS[y]] for x in FL}
CH3 = [(x, y, z) for x in FL for y in up[x] for z in up[y]]; CH4 = [(x, y, z, w) for x in FL for y in up[x] for z in up[y] for w in up[z]]
TR = [t for t in itertools.combinations(FL, 3) if not (IDS[t[0]] < IDS[t[1]] < IDS[t[2]]) and (IDS[t[0]] & IDS[t[1]] or IDS[t[0]] & IDS[t[2]] or IDS[t[1]] & IDS[t[2]])]
assert (len(CH3), len(CH4), len(TR)) == (150, 50, 12292), (len(CH3), len(CH4), len(TR))
class OwnKnown(VJ.Knowledge):
    def known(self, key, cell): return (cell[0] == "salary_jan" and cell[1] == key.split(":")[1]) or super().known(key, cell)
pol = load_policy(d); cd = OUT / "cedar" / f"req{a.req}"; T.convert("findw", cd, spec=d)
grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
cmeta = dict(coords=len(coords), allow=sum(allow), errors=sum(x[0] == "ERROR" for x in dec), engine_disagree=sum(bool(g["permit"]) != al for g, al in zip(grid, allow)), min_group_size=pol.min_group_size)
O = FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"})); J = VJ.ValueJudge(O); J.K = OwnKnown(O, J.src)
for r in UN:
    ids = r["subject_ids"].split(","); O.frag[r["fragment_id"]] = dict(attr="PB", tier=int(r["tier"]), scope=r["subject_scope"], sid=None, ids=r["subject_ids"], cls=1, n=len(ids))
    J.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], attr="PB", tier=int(r["tier"]), scope=r["subject_scope"], narrative=r["narrative"])
    J.st[r["fragment_id"]] = dict(kind="person", stmts=[VJ.S_sum("salary_jan", ids, sum((J.src.cell[("salary_jan", s)] for s in ids), Fraction(0)))], checks=[], approx=[])
J._memo, J._auth = {}, {}
for r in SUB: J.add_subset_fragment(r["fragment_id"], "salary_jan", r["subject_ids"].split(","), r["narrative"])
u = W.requester(ukey); jm = {}
def exceed(S):
    S = tuple(sorted(S))
    if S not in jm: jm[S] = [str(c) for c in J.judge(ukey, list(S))["exceed"]] if S else []
    return jm[S]
def session(seq):
    led = []
    for fid in seq:
        if cl(pol, W, u, [fid], tuple(led), K, use_r1=True, use_r2=True)["verdicts"][fid][0] == "release": led.append(fid)
    return led
st = json.load(open(part, encoding="utf-8")) if part.exists() else dict(requester=ukey, table=tname, cedar=cmeta, done=False, pos={k: 0 for k in KINDS}, tot={k: {} for k in KINDS}, examples=[])
st["cedar"] = cmeta
for kind, items in zip(KINDS, (CH3, CH4, TR)):
    t = Counter(st["tot"][kind]); i = st["pos"][kind]
    while i < len(items) and time.time() - t0 < a.max_seconds:
        fam = items[i]; full = exceed(fam)
        for order, seq in (("작은 것부터", fam), ("큰 것부터", fam[::-1])):
            led = session(seq); ex = exceed(led)
            t["sessions"] += 1; t["exceed_sessions"] += bool(ex); t["exceed_if_all"] += bool(full); t["withheld_sessions"] += len(led) < len(seq); t["all_released"] += len(led) == len(seq); t["exceed_all_released"] += bool(ex) and len(led) == len(seq)
            if ex and len(st["examples"]) < 200: st["examples"].append(dict(requester=ukey, kind=kind, order=order, seq="|".join(seq), sizes="|".join(str(len(IDS[f])) for f in seq), released="|".join(led), exceed=";".join(ex)[:300]))
        i += 1
    st["pos"][kind] = i; st["tot"][kind] = dict(t)
st["done"] = all(st["pos"][k] == n for k, n in zip(KINDS, (len(CH3), len(CH4), len(TR))))
json.dump(st, open(part, "w", encoding="utf-8"), ensure_ascii=False)
print(ukey, {k: f"{st['pos'][k]}" for k in KINDS}, {k: (st["tot"][k].get("exceed_sessions", 0), st["tot"][k].get("exceed_if_all", 0)) for k in KINDS}, "done" if st["done"] else "남음", f"{time.time()-t0:.0f}s"); sys.exit(0 if st["done"] else 3)
