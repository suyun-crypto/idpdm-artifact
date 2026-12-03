#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D17 (2026-11-25): D16 의 사본에 통합 엔진의 팔을 더했다. cl(use_det=True) 한 번의 판정이 D16 의 exceed 팔(엔진 밖 검사)과 세션마다 같은 공개 집합을 내는지 대조한다.
   D16 의 규칙 없는 세션과 엔진 밖 검사는 cl(use_det=False) 로 그대로 돌린다. 엔진의 K(u), A(u) 를 값 기준 판정기의 것과도 대조한다. 아래는 D16 의 설명이다.
   D16: 조직 단위 결정 가능성 검사(unit determinacy)를 D15 의 둘째 벌(run_small_units.py, k = 3)의 세션에 적용한다.
   판정 계층만, 난수 없음, API 호출 없음. D15 의 파일과 engine/, oracle/ 은 고치지 않는다 (읽기만 한다).

   세션 생성: D15 run_small_units.py 의 조각 적재, 조합(FAM), session(), exceed() 를 그대로 옮겼다 (아래 "D15 그대로" 구간).
              run_small_units.py 는 최상위에서 인자를 읽고 D15 폴더에 파일을 쓰므로 import 하지 않는다. 옮긴 것이 같은지는
              집계 단계에서 D15 의 small_k3_summary.json(전 항목)과 small_k3_exceed_examples.csv(80행 전부)와 대조한다.

   규칙 (속성군 PB, 기간 2018-01-01. 이 벌의 조각은 모두 이 속성·기간의 합계 집계다. 적재 뒤 단언으로 확인한다):
     열 = 요청자가 모르는 칸 (salary_jan, 주체). 아는 칸 K(u) 는 D15 가 채점에 쓴 것과 같은 OwnKnown.known() 이다.
     행 = 공개된 합계 집계의 지시 벡터에서 K(u) 의 칸을 뺀 것.
     조각을 물은 순서대로, 쌍 단위 검사(cl)가 공개로 판정한 조각의 행을 더해 본다.
     더한 뒤의 행공간에 단위 벡터가 있으면 그 조각을 보류하고 행렬과 원장에 넣지 않는다. 없으면 넣는다.
     연산은 fractions.Fraction 의 정확 연산이다. 기약 행 사다리꼴(RREF)을 유지하며, 단위 벡터가 행공간에 있다 ⇔ RREF 의 어떤 행이 그 단위 벡터다.
   두 가지로 센다:
     literal   위 정의 그대로. 어떤 칸이든 결정되면 보류한다.
     exceed    결정된 칸이 '허용된 값의 귀결'(자격 있는 조직 단위 조각 하나만으로 확정되는 칸, 값 기준 판정기의 authorized())이면 보류하지 않는다.
               값 기준 판정기가 상한 초과로 세지 않는 칸이다. literal 과의 차이를 보기 위한 참고 팔이다.

   python experiments/D16_unit_determinacy/run.py --cedar <cedar> --req <0..4> [--max-seconds 150]     종료 코드 3 = 남음 (다시 실행하면 이어서 돈다)
     --fresh 는 그 요청자의 parts 파일을 무시하고 처음부터 다시 센다. 한 번에 하나씩만 돌린다 (동시에 돌리면 시간 측정이 섞인다).
   python experiments/D16_unit_determinacy/run.py --cedar <cedar> --aggregate"""
import argparse, csv, datetime, hashlib, itertools, json, platform, statistics, sys, time
from collections import Counter
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent; D15 = ROOT / "experiments/D15_chain_completeness"
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--req", type=int); ap.add_argument("--max-seconds", type=float, default=150); ap.add_argument("--aggregate", action="store_true"); ap.add_argument("--fresh", action="store_true"); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
K = 3; t0 = time.time(); KINDS = ("chain3", "chain4", "nonchain3", "nonchain4"); MODES = ("literal", "exceed")
D15KEYS = ("sessions", "exceed_sessions", "exceed_if_all", "withheld_sessions", "all_released", "exceed_all_released", "released_ge3", "exceed_released_ge3", "subsets_released_ge2", "exceed_subsets_ge2")
REQS = [("T_author_v2", "S_ACC:E_S_ACC"), ("T_linear", "B_BR:E_B_BR"), ("T_linear", "B_RHQ:E_B_RHQ"), ("T_linear", "F_SEC:E_F_SEC"), ("T_linear", "H_GRP:E_H_GRP")]
TABLES = {"T_author_v2": ROOT / "spec/findw_v2", "T_linear": ROOT / "experiments/D12_table_independence/tables/T37_linear_functional"}
pp = lambda i: OUT / "parts" / f"req{i}.json"

# ── 집계 ─────────────────────────────────────────────────────────────────────
if a.aggregate:
    G = []
    def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
    P = [json.load(open(pp(i), encoding="utf-8")) for i in range(5) if pp(i).exists()]
    ref = json.load(open(D15 / "small_k3_summary.json", encoding="utf-8")); refex = list(csv.DictReader(open(D15 / "small_k3_exceed_examples.csv", encoding="utf-8")))
    gate("G1 요청자 5명이 모두 끝까지 실행됨", len(P) == 5 and all(p["done"] for p in P), f"{[(p['requester'], p['done']) for p in P]}")
    gate("G2 Cedar 판정 오류 0, 엔진의 항목 판정과 전건 일치", all(p["cedar"]["errors"] == 0 and p["cedar"]["engine_disagree"] == 0 for p in P), f"{len(P)}회")
    gate("G3 조합 수가 D15 small_k3_summary.json 과 같음", all(p["families"] == ref["families"] for p in P), json.dumps(P[0]["families"] if P else None))
    base = {k: Counter() for k in KINDS}; tot = {m: {k: Counter() for k in KINDS} for m in MODES}
    for p in P:
        for k in KINDS:
            base[k].update(p["base"][k])
            for m in MODES: tot[m][k].update(p["rule"][m][k])
    bad = [(k, x, base[k][x], ref["totals"][k][x]) for k in KINDS for x in D15KEYS if base[k][x] != ref["totals"][k][x]]
    badr = [(p["requester"], k, x) for p in P for r in ref["by_requester"] if r["requester"] == p["requester"] for k in KINDS for x in D15KEYS if p["base"][k].get(x, 0) != r["tot"][k].get(x, 0)]
    gate("G4 규칙 없는 세션의 집계가 D15 와 전 항목 같음 (합계와 요청자별)", not bad and not badr, f"다른 항목 {len(bad)} + {len(badr)}; 상한 초과 세션 nonchain3 {base['nonchain3']['exceed_sessions']}, nonchain4 {base['nonchain4']['exceed_sessions']}")
    ex = [e for p in P for e in p["examples"]]; cols = ["requester", "kind", "order", "seq", "sizes", "released", "exceed"]
    key = lambda e: tuple(e[c] for c in cols)
    gate("G5 규칙 없는 세션의 상한 초과 80건이 D15 small_k3_exceed_examples.csv 와 행 단위로 같음", len(ex) == 80 and sorted(map(key, ex)) == sorted(map(key, refex)), f"D16 {len(ex)}행, D15 {len(refex)}행")
    gate("G6 규칙 적용 뒤 행렬에 단위 벡터가 남은 세션 0 (literal: 모든 칸, exceed: 허용된 값의 귀결이 아닌 칸)", all(tot[m][k]["matrix_unit_left"] == 0 for m in MODES for k in KINDS), "구현 점검")
    gate("G7 80건의 행렬 판정: 규칙 없는 공개 집합의 행공간에 단위 벡터가 있음 (값 기준 판정기의 상한 초과와 같은 세션)", all(e["base_matrix_det"] for e in ex) and sum(base[k]["matrix_exceed_sessions"] for k in KINDS) == 80 and all(base[k]["matrix_judge_mismatch"] == 0 for k in KINDS),
         f"행렬로 본 상한 초과 세션 {sum(base[k]['matrix_exceed_sessions'] for k in KINDS)}, 판정기와 다른 세션 {sum(base[k]['matrix_judge_mismatch'] for k in KINDS)}")
    res = {}
    for m in MODES:
        nc = Counter(); ch = Counter()
        for k in ("nonchain3", "nonchain4"): nc.update(tot[m][k])
        for k in ("chain3", "chain4"): ch.update(tot[m][k])
        times = sorted(t for p in P for t in p["times"][m]); tt = sorted(t for p in P for t in p["times_total"][m])
        res[m] = dict(
            a_blocked={k: f"{tot[m][k]['blocked_of_base_exceed']}/{base[k]['exceed_sessions']}" for k in ("nonchain3", "nonchain4")},
            a_blocked_total=nc["blocked_of_base_exceed"], a_base_exceed_total=base["nonchain3"]["exceed_sessions"] + base["nonchain4"]["exceed_sessions"],
            a_exceed_sessions_after_rule={k: tot[m][k]["exceed_sessions"] for k in KINDS},
            b_nonchain=dict(sessions=nc["sessions"], pairwise_allowed_aggregates=nc["pair_allowed"], rule_withheld_aggregates=nc["rule_withheld"], rule_withheld_sessions=nc["rule_withheld_sessions"],
                            released_instead_aggregates=nc["released_instead"], released_instead_sessions=nc["released_instead_sessions"], released_aggregates_without_rule=nc["base_released"], released_aggregates_with_rule=nc["released"],
                            withheld_by_type={x[3:]: nc[x] for x in sorted(nc) if x.startswith("wt:")}, withheld_single_statement=nc["withheld_single"],
                            by_kind={k: {x: tot[m][k][x] for x in ("sessions", "pair_allowed", "rule_withheld", "rule_withheld_sessions", "released_instead", "base_released", "released")} for k in ("nonchain3", "nonchain4")}),
            c_chain=dict(sessions=ch["sessions"], pairwise_allowed_aggregates=ch["pair_allowed"], rule_withheld_aggregates=ch["rule_withheld"], rule_withheld_sessions=ch["rule_withheld_sessions"],
                         withheld_by_type={x[3:]: ch[x] for x in sorted(ch) if x.startswith("wt:")}, withheld_single_statement=ch["withheld_single"],
                         by_kind={k: {x: tot[m][k][x] for x in ("sessions", "pair_allowed", "rule_withheld", "rule_withheld_sessions", "released_instead", "base_released", "released")} for k in ("chain3", "chain4")}),
            d_time_ms=dict(n=len(times), rule_only=dict(median=statistics.median(times) * 1e3, p95=times[int(0.95 * len(times))] * 1e3, max=times[-1] * 1e3),
                           pairwise_plus_rule=dict(median=statistics.median(tt) * 1e3, p95=tt[int(0.95 * len(tt))] * 1e3, max=tt[-1] * 1e3)) if times else None)
        r = res[m]
        gate(f"(a) [{m}] 80건 중 규칙 적용 뒤 상한 초과가 0이 된 세션", True, f"{r['a_blocked_total']}/{r['a_base_exceed_total']} ({r['a_blocked']}); 규칙 적용 뒤 상한 초과 세션(전체 세션, 값 기준 판정기) {r['a_exceed_sessions_after_rule']}", "result")
        b = r["b_nonchain"]
        gate(f"(b) [{m}] 비중첩: 쌍 단위 검사가 허용한 집계 중 추가 보류", True, f"집계 {b['rule_withheld_aggregates']}/{b['pairwise_allowed_aggregates']}, 세션 {b['rule_withheld_sessions']}/{b['sessions']}; 유형 {b['withheld_by_type']}, 조각 하나만으로 결정 {b['withheld_single_statement']}; 보류 덕에 대신 공개된 집계 {b['released_instead_aggregates']}", "result")
        c = r["c_chain"]
        gate(f"(c) [{m}] 중첩: 추가 보류", True, f"집계 {c['rule_withheld_aggregates']}/{c['pairwise_allowed_aggregates']}, 세션 {c['rule_withheld_sessions']}/{c['sessions']}; 유형 {c['withheld_by_type']}, 조각 하나만으로 결정 {c['withheld_single_statement']}", "result")
        if r["d_time_ms"]: gate(f"(d) [{m}] 세션당 판정 시간 ms", True, json.dumps(r["d_time_ms"]), "result")
    IK = ("integ_sessions", "integ_mismatch_vs_d16_exceed_arm", "integ_exceed_sessions", "integ_released", "integ_withheld_vs_base")
    it = {x: sum(base[k][x] for k in KINDS) for x in IK}; nses = sum(base[k]["sessions"] for k in KINDS)
    gate("I1 엔진의 K(u): 조각의 모르는 칸이 값 기준 판정기의 것과 전 조각 같음", all(p["ka"]["cols_mismatch"] == 0 for p in P), f"{[(p['requester'], p['ka']['cols_mismatch'], p['ka']['fragments']) for p in P]}")
    gate("I2 엔진의 A(u): 세션에 나오는 주체에서 값 기준 판정기의 '허용된 값의 귀결'과 같음", all(not p["ka"]["auth_diff_in_session_subjects"] for p in P), f"{[(p['requester'], p['ka']['auth_engine'], p['ka']['auth_judge'], len(p['ka']['auth_diff_in_session_subjects'])) for p in P]}")
    gate("I3 통합 엔진(cl, use_det)의 공개 집합이 D16 exceed 팔과 모든 세션에서 같음", it["integ_sessions"] == nses and it["integ_mismatch_vs_d16_exceed_arm"] == 0, f"세션 {it['integ_sessions']}/{nses}, 다른 세션 {it['integ_mismatch_vs_d16_exceed_arm']}")
    gate("I4 통합 엔진의 상한 초과 세션 0 (값 기준 판정기)", it["integ_exceed_sessions"] == 0, f"{it['integ_exceed_sessions']}")
    gate("(i) 통합 엔진: 쌍 단위 검사만의 공개 대비 추가 보류된 집계", True, f"{it['integ_withheld_vs_base']} (공개 {it['integ_released']})", "result")
    wex = [e for p in P for e in p["withheld_examples"]]
    with open(OUT / "withheld_examples.csv", "w", newline="", encoding="utf-8") as f:
        wc = ["requester", "mode", "kind", "order", "seq", "sizes", "pairwise_released", "rule_withheld", "determined", "released"]; w = csv.DictWriter(f, fieldnames=wc, lineterminator="\n"); w.writeheader(); w.writerows(wex)
    with open(OUT / "base_exceed_sessions.csv", "w", newline="", encoding="utf-8") as f:
        bc = cols + ["base_matrix_det"] + [f"{m}_{x}" for m in MODES for x in ("released", "withheld", "exceed")]; w = csv.DictWriter(f, fieldnames=bc, lineterminator="\n"); w.writeheader(); w.writerows(ex)
    ok = all(g[1] for g in G)
    json.dump(dict(k=K, complete=ok, families=P[0]["families"] if P else None, rule="unit determinacy over (PB, 2018-01-01), exact rational RREF", results=res,
                   base_totals={k: dict(sorted(v.items())) for k, v in base.items()}, rule_totals={m: {k: dict(sorted(v.items())) for k, v in tot[m].items()} for m in MODES},
                   by_requester=[dict(requester=p["requester"], known_cells=p["known_cells"], base=p["base"], rule=p["rule"]) for p in P], base_exceed_examples=len(ex)),
              open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"experiment": "D17_det_integrated", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "cedar_binary_sha256": sha(a.cedar),
               "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/findw/subset_fragments_pb.csv", "data/findw/subtree_fragments_pb.csv", "spec/findw_v2/policy_cell.csv", "experiments/D12_table_independence/tables/T37_linear_functional/policy_cell.csv",
                                                      "experiments/D15_chain_completeness/small_k3_summary.json", "experiments/D15_chain_completeness/small_k3_exceed_examples.csv")},
               "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "tools/gen_subset_fragments.py", ROOT / "tools/gen_subtree_fragments.py", D15 / "run_small_units.py", Path(__file__).resolve()]) if p.stat().st_size},
               "versions": {"python": platform.python_version()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("D17:", "전부 통과" if ok else "게이트 실패"); sys.exit(0 if ok else 1)

# ── D15 그대로 (run_small_units.py 의 조각 적재, 조합, 판정기 준비, session, exceed. 바꾼 것은 Cedar 출력 폴더뿐) ──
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
pol = load_policy(d); cd = OUT / "cedar" / f"req{a.req}"; T.convert("findw", cd, spec=d)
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
        if cl(pol, W, u, [fid], tuple(led), K, use_r1=True, use_r2=True, use_det=False)["verdicts"][fid][0] == "release": led.append(fid)
    return led
# ── D15 그대로, 끝 ───────────────────────────────────────────────────────────

# ── 규칙의 전제 확인 (데이터에서): 이 벌의 모든 조각이 같은 속성·기간의 합계 집계이고, 판정기의 진술 대상이 엔진 쪽 대상 집합과 같다 ──
ALLF = sorted({f for k in KINDS for fam in FAM[k] for f in fam})
for f in ALLF:
    w = W.frags[f]; st = J.st[f]["stmts"]
    assert w["attr"] == "PB" and str(w["period"])[:10] == "2018-01-01", (f, w["attr"], w["period"])
    assert len(st) == 1 and st[0]["type"] == "sum" and st[0]["col"] == "salary_jan" and frozenset(st[0]["subs"]) == w["ids"], f
kmemo = {}
def unknown_cols(fid):
    """조각의 지시 벡터에서 K(u) 를 뺀 것: 요청자가 모르는 주체의 정렬된 튜플."""
    if fid not in kmemo: kmemo[fid] = tuple(sorted(s for s in ID(fid) if not J.K.known(ukey, ("salary_jan", s))))
    return kmemo[fid]
AUTH = frozenset(c[1] for c in J.authorized(ukey) if c[0] == "salary_jan")      # '허용된 값의 귀결' (exceed 팔에서만 쓴다)
ONE = Fraction(1)
class RowSpace:
    """Fraction 의 기약 행 사다리꼴. rows: 피벗 열 -> {열: 계수}."""
    def __init__(self): self.rows = {}
    def with_row(self, cols):
        """행을 더한 뒤의 RREF 를 새로 만들어 돌려준다 (이미 행공간에 있으면 None)."""
        v = {c: ONE for c in cols}
        for p in [c for c in v if c in self.rows]:
            if p not in v: continue
            f = v[p]
            for c, x in self.rows[p].items():
                y = v.get(c, 0) - f * x
                if y == 0: v.pop(c, None)
                else: v[c] = y
        if not v: return None
        piv = min(v); f = v[piv]; v = {c: x / f for c, x in v.items()}; new = {}
        for p, r in self.rows.items():
            if piv in r:
                g = r[piv]; r = dict(r)
                for c, x in v.items():
                    y = r.get(c, 0) - g * x
                    if y == 0: r.pop(c, None)
                    else: r[c] = y
            new[p] = r
        new[piv] = v; R = RowSpace(); R.rows = new; return R
    def units(self): return sorted(p for p, r in self.rows.items() if len(r) == 1)
def det_of(fids):
    R = RowSpace()
    for f in fids: R = R.with_row(unknown_cols(f)) or R
    return R.units()
def rule_session(seq, mode):
    """쌍 단위 검사(cl) 뒤에 결정 가능성 검사를 둔 세션. -> 공개, 쌍 단위 검사가 허용한 것, 규칙이 보류한 것 [(조각, 결정되는 칸)], 규칙 시간, 전체 시간"""
    led, allowed, held = [], [], []; R = RowSpace(); tr = 0.0; ts = time.perf_counter()
    for fid in seq:
        if cl(pol, W, u, [fid], tuple(led), K, use_r1=True, use_r2=True, use_det=False)["verdicts"][fid][0] != "release": continue
        allowed.append(fid); t = time.perf_counter()
        R2 = R.with_row(unknown_cols(fid)); bad = []
        if R2 is not None:
            bad = R2.units() if mode == "literal" else [c for c in R2.units() if c not in AUTH]
        tr += time.perf_counter() - t
        if bad: held.append((fid, bad))
        else:
            led.append(fid)
            if R2 is not None: R = R2
    left = R.units() if mode == "literal" else [c for c in R.units() if c not in AUTH]
    return led, allowed, held, tr, time.perf_counter() - ts, left
def integ_session(seq):
    led = []
    for fid in seq:
        if cl(pol, W, u, [fid], tuple(led), K, use_r1=True, use_r2=True, use_det=True)["verdicts"][fid][0] == "release": led.append(fid)
    return led
from engine.setlevel import determinacy as DET
_ctx = DET.context(pol, W, u); _keys = {DET.det_key(W, W.frags[f]) for f in ALLF}; assert _keys == {("PB", "2018-01-01")}, _keys
_subj = {s for f in ALLF for s in ID(f)}
KA = dict(cols_mismatch=sum(_ctx.cols(W.frags[f]) != unknown_cols(f) for f in ALLF), fragments=len(ALLF),
          auth_engine=len(_ctx.auth(("PB", "2018-01-01"))), auth_judge=len(AUTH),
          auth_diff_in_session_subjects=sorted((set(_ctx.auth(("PB", "2018-01-01"))) ^ set(AUTH)) & _subj),
          auth_engine_minus_judge=len(set(_ctx.auth(("PB", "2018-01-01"))) - set(AUTH)), auth_judge_minus_engine=len(set(AUTH) - set(_ctx.auth(("PB", "2018-01-01")))))
print("K/A 대조", KA, flush=True)
SUBIDS = {r["fragment_id"] for r in SUB}; U14IDS = {r["fragment_id"] for r in UN14}; NODEIDS = set(UNIT.values()); assert set(ALLF) <= SUBIDS | U14IDS | NODEIDS
ftype = lambda f: "subset" if f in SUBIDS else "unit_subtree10" if f in U14IDS else "unit_node"      # 부분집합 조각(E10) / 하위 포함 10명 이상 단위(E14) / 조직 노드 단위

st = json.load(open(part, encoding="utf-8")) if part.exists() and not a.fresh else dict(requester=ukey, table=tname, k=K, done=False, pos={k: 0 for k in KINDS}, base={k: {} for k in KINDS}, rule={m: {k: {} for k in KINDS} for m in MODES},
                                                                        times={m: [] for m in MODES}, times_total={m: [] for m in MODES}, examples=[], withheld_examples=[])
st["cedar"] = cmeta; st["ka"] = KA; st["families"] = {k: len(v) for k, v in FAM.items()}
st["known_cells"] = dict(fragments=len(ALLF), subjects=len({s for f in ALLF for s in ID(f)}), known=sorted({s for f in ALLF for s in ID(f)} - {s for f in ALLF for s in unknown_cols(f)}), authorized_cells=len(AUTH))
for kind in KINDS:
    items = FAM[kind]; t = Counter(st["base"][kind]); rt = {m: Counter(st["rule"][m][kind]) for m in MODES}; i = st["pos"][kind]
    while i < len(items) and time.time() - t0 < a.max_seconds:
        fam = items[i]; full = exceed(fam)
        for order, seq in (("작은 것부터", fam), ("큰 것부터", fam[::-1])):
            led = session(seq); ex = exceed(led); m = sum(W.frags[f].get("subset", False) for f in led)       # D15 와 같은 집계
            t["sessions"] += 1; t["exceed_sessions"] += bool(ex); t["exceed_if_all"] += bool(full); t["withheld_sessions"] += len(led) < len(seq); t["all_released"] += len(led) == len(seq); t["exceed_all_released"] += bool(ex) and len(led) == len(seq)
            t["released_ge3"] += len(led) >= 3; t["exceed_released_ge3"] += bool(ex) and len(led) >= 3; t["subsets_released_ge2"] += m >= 2; t["exceed_subsets_ge2"] += bool(ex) and m >= 2
            bdet = [c for c in det_of(led) if c not in AUTH]; t["matrix_exceed_sessions"] += bool(bdet); t["matrix_judge_mismatch"] += sorted(str(("salary_jan", c)) for c in bdet) != sorted(ex)
            row = dict(requester=ukey, kind=kind, order=order, seq="|".join(seq), sizes="|".join(str(len(ID(f))) for f in seq), released="|".join(led), exceed=";".join(ex)[:300], base_matrix_det="|".join(bdet)) if ex else None
            for mode in MODES:
                led2, allowed, held, tr, tt, left = rule_session(seq, mode); ex2 = exceed(led2); c = rt[mode]
                c["sessions"] += 1; c["exceed_sessions"] += bool(ex2); c["blocked_of_base_exceed"] += bool(ex) and not ex2; c["matrix_unit_left"] += bool(left)
                c["pair_allowed"] += len(allowed); c["rule_withheld"] += len(held); c["rule_withheld_sessions"] += bool(held); c["released"] += len(led2); c["base_released"] += len(led)
                inst = [f for f in led2 if f not in led]; c["released_instead"] += len(inst); c["released_instead_sessions"] += bool(inst)
                for f, _ in held: c["wt:" + ftype(f)] += 1; c["withheld_single"] += len(unknown_cols(f)) == 1
                st["times"][mode].append(round(tr, 7)); st["times_total"][mode].append(round(tt, 7))
                if mode == "exceed": ledx = led2
                if row: row[f"{mode}_released"] = "|".join(led2); row[f"{mode}_withheld"] = "|".join(f for f, _ in held); row[f"{mode}_exceed"] = ";".join(ex2)[:300]
                if held and len(st["withheld_examples"]) < 400 and sum(e["mode"] == mode and e["kind"] == kind for e in st["withheld_examples"]) < 25:
                    st["withheld_examples"].append(dict(requester=ukey, mode=mode, kind=kind, order=order, seq="|".join(seq), sizes="|".join(str(len(ID(f))) for f in seq), pairwise_released="|".join(allowed), rule_withheld="|".join(f for f, _ in held), determined=";".join(",".join(b) for _, b in held), released="|".join(led2)))
            led3 = integ_session(seq); ex3 = exceed(led3)
            t["integ_sessions"] += 1; t["integ_mismatch_vs_d16_exceed_arm"] += led3 != ledx; t["integ_exceed_sessions"] += bool(ex3); t["integ_released"] += len(led3); t["integ_withheld_vs_base"] += len([f for f in led if f not in led3])
            if led3 != ledx and len(st.setdefault("integ_mismatch_examples", [])) < 50: st["integ_mismatch_examples"].append(dict(kind=kind, order=order, seq="|".join(seq), d16="|".join(ledx), integ="|".join(led3)))
            if row: st["examples"].append(row)
        i += 1
    st["pos"][kind] = i; st["base"][kind] = dict(t)
    for m in MODES: st["rule"][m][kind] = dict(rt[m])
st["done"] = all(st["pos"][k] == len(FAM[k]) for k in KINDS)
json.dump(st, open(part, "w", encoding="utf-8"), ensure_ascii=False)
print(ukey, "k", K, st["pos"], {k: (st["base"][k].get("exceed_sessions", 0), {m: (st["rule"][m][k].get("exceed_sessions", 0), st["rule"][m][k].get("rule_withheld", 0)) for m in MODES}) for k in KINDS}, "done" if st["done"] else "남음", f"{time.time()-t0:.0f}s"); sys.exit(0 if st["done"] else 3)
