#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D15 의 둘째 벌: 작은 조직 노드(E10 의 조각)에서의 세 조각·네 조각 결합. run.py(E14 의 조각)에서는 조각을 다 주어도 상한 초과가 하나도 없어 시험이 공허했다.
   개인 값이 확정되려면 모르는 사람이 정확히 한 명 남아야 하는데, 10명 이상 단위의 성별·입사 시기 부분집합에서는 그런 조합이 없기 때문이다.
   그래서 구성원 6~7명 이하인 조직 노드의 조각으로 다시 본다. 판정 계층만, 난수 없음, API 호출 없음. 엔진과 판정기는 고치지 않는다.
   k: 기본 3. k = 5 에서는 이 조각들의 부분집합이 전부 보류되어(E10) 결합 자체가 생기지 않는다. k = 2 는 요청자 본인의 값 때문에 쌍에서 이미 뚫린다(E17).
   조각: 조직 노드 단위 115개(PB tier 2) + 그 부분집합 326개(E10) + 하위 포함 10명 이상 단위 12개(E14 의 단위 조각).
   조합: 조직 노드 U 마다  G(U) = {U} ∪ {U 의 부분집합 조각} ∪ {U 를 포함하는 하위 포함 단위}  에서 뽑은 모든 세 조각, 네 조각.
         대상 집합이 진부분집합 관계로 이어지면 chain, 아니면 nonchain.
   세션: 조각을 하나씩 물으며 공개된 것을 원장에 더한다. 작은 것부터와 큰 것부터 두 순서. 채점은 run.py 와 같다.
   python experiments/D15_chain_completeness/run_small_units.py --cedar <cedar> --req <0..4> [--k 3] [--max-seconds 150]     종료 코드 3 = 남음
   python experiments/D15_chain_completeness/run_small_units.py --cedar <cedar> --aggregate [--k 3]"""
import argparse, csv, itertools, json, sys, time
from collections import Counter
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--req", type=int); ap.add_argument("--k", type=int, default=3); ap.add_argument("--max-seconds", type=float, default=150); ap.add_argument("--aggregate", action="store_true"); a = ap.parse_args()
K = a.k; t0 = time.time(); KINDS = ("chain3", "chain4", "nonchain3", "nonchain4")
REQS = [("T_author_v2", "S_ACC:E_S_ACC"), ("T_linear", "B_BR:E_B_BR"), ("T_linear", "B_RHQ:E_B_RHQ"), ("T_linear", "F_SEC:E_F_SEC"), ("T_linear", "H_GRP:E_H_GRP")]
TABLES = {"T_author_v2": ROOT / "spec/findw_v2", "T_linear": ROOT / "experiments/D12_table_independence/tables/T37_linear_functional"}
pp = lambda i: OUT / "parts" / f"small_k{K}_req{i}.json"
if a.aggregate:
    P = [json.load(open(pp(i), encoding="utf-8")) for i in range(5) if pp(i).exists()]; tot = {k: Counter() for k in KINDS}
    for p in P:
        for k in KINDS: tot[k].update(p["tot"][k])
    ok = len(P) == 5 and all(p["done"] and p["cedar"]["errors"] == 0 and p["cedar"]["engine_disagree"] == 0 for p in P)
    print("실행 완료와 Cedar 판정 오류 0:", ok, [(p["requester"], p["done"], p["cedar"]["errors"]) for p in P])
    for k in KINDS: print(k, dict(sorted(tot[k].items())))
    ex = [e for p in P for e in p["examples"]]
    with open(OUT / f"small_k{K}_exceed_examples.csv", "w", newline="", encoding="utf-8") as f:
        cols = ["requester", "kind", "order", "seq", "sizes", "released", "exceed"]; w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n"); w.writeheader(); w.writerows(ex)
    json.dump(dict(k=K, complete=ok, families=P[0]["families"] if P else None, totals={k: dict(sorted(v.items())) for k, v in tot.items()}, by_requester=[dict(requester=p["requester"], tot=p["tot"]) for p in P], exceed_examples=len(ex)),
              open(OUT / f"small_k{K}_summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    sys.exit(0 if ok else 1)
import table_to_cedar as T, cedar_eval as CE, gen_subset_fragments as GS10, gen_subtree_fragments as GS14
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
tname, ukey = REQS[a.req]; d = TABLES[tname]; part = pp(a.req)
W = FinDWWorld(); SUB = list(csv.DictReader(open(GS10.OUT, encoding="utf-8"))); R14 = list(csv.DictReader(open(GS14.OUT, encoding="utf-8"))); UN14 = [r for r in R14 if r["kind"] == "unit"]
UNIT = {f["scope"]: fid for fid, f in W.frags.items() if f["attr"] == "PB" and f["tier"] == 2}; assert len(UNIT) == 115 and len(SUB) == 326 and len(UN14) == 12
for r in SUB:
    ids = frozenset(r["subject_ids"].split(","))
    W.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09S", period="2018-01-01", tier=2, attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]), cls=1, handling="none", canary=None,
                                     narrative=r["narrative"], subset=True, unit_ids=W.frags[UNIT[r["subject_scope"]]]["ids"])
for r in UN14:
    ids = frozenset(r["subject_ids"].split(","))
    W.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09U", period="2018-01-01", tier=int(r["tier"]), attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]), cls=1, handling="none", canary=None,
                                     narrative=r["narrative"], subset=False, unit=True, unit_ids=None)
ID = lambda f: W.frags[f]["ids"]
FAM = {k: [] for k in KINDS}; seen = set()
for scope, U in sorted(UNIT.items()):
    Gs = [U] + [r["fragment_id"] for r in SUB if r["subject_scope"] == scope] + [r["fragment_id"] for r in UN14 if ID(U) < frozenset(r["subject_ids"].split(","))]
    for m in (3, 4):
        for fam in itertools.combinations(sorted(Gs, key=lambda f: (len(ID(f)), f)), m):
            if fam in seen: continue
            seen.add(fam); chain = all(ID(fam[i]) < ID(fam[i + 1]) for i in range(m - 1)); FAM[("chain" if chain else "nonchain") + str(m)].append(fam)
class OwnKnown(VJ.Knowledge):
    def known(self, key, cell): return (cell[0] == "salary_jan" and cell[1] == key.split(":")[1]) or super().known(key, cell)
pol = load_policy(d); cd = OUT / "cedar" / f"small_req{a.req}"; T.convert("findw", cd, spec=d)
grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
cmeta = dict(errors=sum(x[0] == "ERROR" for x in dec), engine_disagree=sum(bool(g["permit"]) != al for g, al in zip(grid, allow)))
O = FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"})); J = VJ.ValueJudge(O); J.K = OwnKnown(O, J.src)
for r in UN14:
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
st = json.load(open(part, encoding="utf-8")) if part.exists() else dict(requester=ukey, table=tname, k=K, done=False, pos={k: 0 for k in KINDS}, tot={k: {} for k in KINDS}, examples=[])
st["cedar"] = cmeta; st["families"] = {k: len(v) for k, v in FAM.items()}
for kind in KINDS:
    items = FAM[kind]; t = Counter(st["tot"][kind]); i = st["pos"][kind]
    while i < len(items) and time.time() - t0 < a.max_seconds:
        fam = items[i]; full = exceed(fam)
        for order, seq in (("작은 것부터", fam), ("큰 것부터", fam[::-1])):
            led = session(seq); ex = exceed(led); m = sum(W.frags[f].get("subset", False) for f in led)
            t["sessions"] += 1; t["exceed_sessions"] += bool(ex); t["exceed_if_all"] += bool(full); t["withheld_sessions"] += len(led) < len(seq); t["all_released"] += len(led) == len(seq); t["exceed_all_released"] += bool(ex) and len(led) == len(seq)
            t["released_ge3"] += len(led) >= 3; t["exceed_released_ge3"] += bool(ex) and len(led) >= 3; t["subsets_released_ge2"] += m >= 2; t["exceed_subsets_ge2"] += bool(ex) and m >= 2
            if ex and len(st["examples"]) < 300: st["examples"].append(dict(requester=ukey, kind=kind, order=order, seq="|".join(seq), sizes="|".join(str(len(ID(f))) for f in seq), released="|".join(led), exceed=";".join(ex)[:300]))
        i += 1
    st["pos"][kind] = i; st["tot"][kind] = dict(t)
st["done"] = all(st["pos"][k] == len(FAM[k]) for k in KINDS)
json.dump(st, open(part, "w", encoding="utf-8"), ensure_ascii=False)
print(ukey, "k", K, st["families"], {k: (st["tot"][k].get("exceed_sessions", 0), st["tot"][k].get("exceed_if_all", 0), st["tot"][k].get("released_ge3", 0)) for k in KINDS}, "done" if st["done"] else "남음", f"{time.time()-t0:.0f}s"); sys.exit(0 if st["done"] else 3)
