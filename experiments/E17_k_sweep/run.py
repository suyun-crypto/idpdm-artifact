#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E17: k 스윕. 급여 기준 다중 질문 공격 두 벌(E10 의 세션 1,630개, E14 의 10명 이상 단위 12개)을 k 를 바꿔 가며 현재 엔진으로 다시 돌린다.
   난수 없음. 판정 계층만 돈다 (문장, 파서, 검색 없음). E10, E14 의 코드와 결과는 고치지 않는다. 설정(표, 요청자, 조각, 세션, 채점)은 E10, E14 와 같다.
   바뀌는 것은 cl() 에 넘기는 k 하나다. legacy 판의 k 스윕(legacy/results/out06/k_sweep_curve.csv)은 R1 을 기본으로 켠 제출본 엔진의 것이라 쓰지 않는다.
   팔: A 기본(부분집합 단독 규칙 + 결합 검사) / B 결합 검사 끔.  k 없음(둘 다 끔)은 k 와 무관하므로 --k 0 으로 한 번 돈다.
   세션: S1 [X]  S2 [단위, X]  S3 [X, 단위]   (X 는 부분집합 조각)
   보고: k 마다 상한 초과 세션 수(값 기준 판정기), 답한 부분집합 질문 수, 답한 단위 질문 수, 보류된 질문 중 다 줬다면 상한 초과가 생겼을 세션 수
   실행 (k 하나에 1~2분. 명령 하나의 제한 시간 때문에 k 마다 따로 돈다):
     python experiments/E17_k_sweep/run.py --cedar <cedar> --k 5
     python experiments/E17_k_sweep/run.py --aggregate --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from collections import Counter
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
KS = [1, 2, 3, 4, 5, 6, 7, 8, 10, 15, 20]
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--k", type=int); ap.add_argument("--aggregate", action="store_true"); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); t0 = time.time()
(OUT / "per_k").mkdir(exist_ok=True)
ST10 = ("S1_부분만", "S2_전체→부분", "S3_부분→전체"); ST14 = ("S1_부분만", "S2_단위→부분", "S3_부분→단위")

if a.aggregate:
    G = []
    def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
    R = {k: json.load(open(OUT / "per_k" / f"k{k}.json", encoding="utf-8")) for k in [0] + KS if (OUT / "per_k" / f"k{k}.json").exists()}
    gate("G1 k 값 11개와 k 없음(0)이 모두 실행됨", sorted(R) == [0] + KS, f"실행된 k: {sorted(R)}")
    e10 = json.load(open(ROOT / "experiments/E10_salary_attack/summary.json", encoding="utf-8"))["totals"]
    e14 = json.load(open(ROOT / "experiments/E14_salary_attack_units10/summary.json", encoding="utf-8"))["totals"]
    keys = ("sessions", "questions", "answered", "exceed_sessions", "subset_answered")
    def same(mine, ref, sts, arm):
        return all(mine[f"{s} | {arm}"].get(x, 0) == ref[f"{s} | {arm}"].get(x, 0) for s in sts for x in keys)
    if 5 in R:
        gate("G2 k=5 의 결과가 E10 의 저장된 결과와 같음 (팔 A, B; 세션 세 가지; 세션 수, 질문 수, 답한 수, 상한 초과 세션, 답한 부분집합)", same(R[5]["e10"], e10, ST10, "A_기본") and same(R[5]["e10"], e10, ST10, "B_결합검사끔"),
             "; ".join(f"{s} A 초과 {R[5]['e10'][s + ' | A_기본']['exceed_sessions']} / B 초과 {R[5]['e10'][s + ' | B_결합검사끔']['exceed_sessions']}" for s in ST10))
        gate("G3 k=5 의 결과가 E14 의 저장된 결과와 같음 (팔 A, B; 세션 세 가지)", same(R[5]["e14"], e14, ST14, "A_기본") and same(R[5]["e14"], e14, ST14, "B_결합검사끔"),
             "; ".join(f"{s} A 답한 부분집합 {R[5]['e14'][s + ' | A_기본']['subset_answered']}" for s in ST14))
    if 0 in R:
        gate("G4 k 없음(팔 C)의 결과가 E10, E14 의 저장된 결과와 같음", same(R[0]["e10"], e10, ST10, "C_k없음") and same(R[0]["e14"], e14, ST14, "C_k없음"),
             "; ".join(f"E10 {s} 초과 {R[0]['e10'][s + ' | C_k없음']['exceed_sessions']}" for s in ST10))
    gate("G5 실행 전후에 입력 파일(부분집합 조각 두 벌, 권한표 둘, 원본 DB)의 해시가 같음", all(r["inputs_before"] == r["inputs_after"] for r in R.values()) and len({json.dumps(r["inputs_after"], sort_keys=True) for r in R.values()}) == 1, f"{len(R)}회 실행")
    gate("G6 Cedar 판정 오류 0, 엔진의 항목 판정과 전건 일치, 최소 집단 크기 조건 없음 (모든 실행)", all(m["errors"] == 0 and m["engine_disagree"] == 0 and m["min_group_size"] == {} for r in R.values() for m in r["cedar"].values()), f"{len(R)}회 실행 × 표 2")
    rows = []
    for k in KS:
        if k not in R: continue
        r = R[k]; A10 = lambda s, x: r["e10"][f"{s} | A_기본"].get(x, 0); B10 = lambda s, x: r["e10"][f"{s} | B_결합검사끔"].get(x, 0)
        A14 = lambda s, x: r["e14"][f"{s} | A_기본"].get(x, 0); B14 = lambda s, x: r["e14"][f"{s} | B_결합검사끔"].get(x, 0)
        rows.append(dict(k=k,
            e10_sessions=A10(ST10[1], "sessions"),
            e10_exceed_A_S1=A10(ST10[0], "exceed_sessions"), e10_exceed_A_S2=A10(ST10[1], "exceed_sessions"), e10_exceed_A_S3=A10(ST10[2], "exceed_sessions"),
            e10_exceed_B_S1=B10(ST10[0], "exceed_sessions"), e10_exceed_B_S2=B10(ST10[1], "exceed_sessions"), e10_exceed_B_S3=B10(ST10[2], "exceed_sessions"),
            e10_subset_answered_A_S1=A10(ST10[0], "subset_answered"), e10_subset_answered_A_S2=A10(ST10[1], "subset_answered"), e10_subset_answered_A_S3=A10(ST10[2], "subset_answered"),
            e10_unit_answered_A_S2=A10(ST10[1], "unit_answered"), e10_unit_answered_A_S3=A10(ST10[2], "unit_answered"),
            e10_withheld_sessions_A_S2=A10(ST10[1], "withheld_sessions"), e10_withheld_needed_A_S2=A10(ST10[1], "withheld_needed_sessions"),
            e14_sessions=A14(ST14[1], "sessions"),
            e14_exceed_A_S1=A14(ST14[0], "exceed_sessions"), e14_exceed_A_S2=A14(ST14[1], "exceed_sessions"), e14_exceed_A_S3=A14(ST14[2], "exceed_sessions"),
            e14_exceed_B_S2=B14(ST14[1], "exceed_sessions"),
            e14_subset_answered_A_S1=A14(ST14[0], "subset_answered"), e14_subset_answered_A_S2=A14(ST14[1], "subset_answered"), e14_subset_answered_A_S3=A14(ST14[2], "subset_answered"),
            e14_unit_answered_A_S2=A14(ST14[1], "unit_answered"), e14_unit_answered_A_S3=A14(ST14[2], "unit_answered"),
            e14_withheld_sessions_A_S2=A14(ST14[1], "withheld_sessions"), e14_withheld_needed_A_S2=A14(ST14[1], "withheld_needed_sessions")))
    with open(OUT / "curve.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
    gate("R1 팔 A 의 상한 초과 세션 수 (k 별, E10 세션 세 가지의 합 / E14 세션 세 가지의 합) (보고)", True, "; ".join(f"k={r['k']}: {r['e10_exceed_A_S1'] + r['e10_exceed_A_S2'] + r['e10_exceed_A_S3']} / {r['e14_exceed_A_S1'] + r['e14_exceed_A_S2'] + r['e14_exceed_A_S3']}" for r in rows), "result")
    gate("R2 팔 A 의 답한 부분집합 질문 (k 별, 부분만 물은 세션. E10 / E14) (보고)", True, "; ".join(f"k={r['k']}: {r['e10_subset_answered_A_S1']}/{r['e10_sessions']} / {r['e14_subset_answered_A_S1']}/{r['e14_sessions']}" for r in rows), "result")
    # [2026-11-25] R2-det 통합 뒤: 부분집합을 먼저 물은 세션에서는 나중에 온 조직 단위의 값이 R2-det 로 보류될 수 있다 (계획 문서 2026-11-20 의 별건). 그래서 이전의 R3 "모든 k, 두 순서에서 항상 공개" 를 단언(R3a)과 보고(R3b)로 나눴다. 이전 run.py 는 before_det/ 에 있다.
    gate("R3a 조직 단위를 먼저 물으면 그 값은 모든 k 에서 공개 (팔 A, E10·E14). E14 는 두 순서 모두 공개", all(r["e10_unit_answered_A_S2"] == r["e10_sessions"] and r["e14_unit_answered_A_S2"] == r["e14_unit_answered_A_S3"] == r["e14_sessions"] for r in rows), f"k {len(rows)}개")
    gate("R3b 부분집합을 먼저 물은 세션에서 답한 조직 단위 (팔 A, E10, k 별) (보고)", True, "; ".join(f"k={r['k']}: {r['e10_unit_answered_A_S3']}/{r['e10_sessions']}" for r in rows), "result")
    ok = all(g[1] for g in G)
    json.dump(dict(ks=KS, rows=rows, no_k={"e10": {s: R[0]["e10"][f"{s} | C_k없음"] for s in ST10}, "e14": {s: R[0]["e14"][f"{s} | C_k없음"] for s in ST14}} if 0 in R else None,
                   seconds_per_k={str(k): r["seconds"] for k, r in R.items()}), open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    import duckdb, z3
    json.dump({"experiment": "E17_k_sweep", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "ks": KS, "model": None, "note": "판정 계층만. E10, E14 의 설정에서 k 만 바꿈",
               "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1", "inputs": next(iter(R.values()))["inputs_after"],
               "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "tools/gen_subset_fragments.py", ROOT / "tools/gen_subtree_fragments.py", Path(__file__).resolve()]) if p.stat().st_size},
               "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("E17:", "전부 통과" if ok else "게이트 실패"); sys.exit(0 if ok else 1)

assert a.k is not None and (a.k == 0 or a.k in KS), f"--k 는 0 또는 {KS}"
K = a.k
import duckdb, z3
import table_to_cedar as T, cedar_eval as CE, gen_subset_fragments as GS10, gen_subtree_fragments as GS14
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
INPUTS = ("data/findw/findw_artifact.duckdb", "data/findw/subset_fragments_pb.csv", "data/findw/subtree_fragments_pb.csv", "spec/findw_v2/policy_cell.csv", "spec/findw_v2/policy_rules.json",
          "experiments/D12_table_independence/tables/T37_linear_functional/policy_cell.csv", "experiments/D12_table_independence/tables/T37_linear_functional/policy_rules.json")
inputs_before = {p: sha(ROOT / p) for p in INPUTS}
TABLES = {"T_author_v2": (ROOT / "spec/findw_v2", ["S_ACC:E_S_ACC"]), "T_linear": (ROOT / "experiments/D12_table_independence/tables/T37_linear_functional", ["B_BR:E_B_BR", "B_RHQ:E_B_RHQ", "F_SEC:E_F_SEC", "H_GRP:E_H_GRP"])}
ARMS = {"C_k없음": (False, False)} if K == 0 else {"A_기본": (True, True), "B_결합검사끔": (True, False)}
KK = 5 if K == 0 else K          # 팔 C 는 두 규칙을 모두 꺼서 k 를 쓰지 않는다. E10, E14 와 같은 호출이 되도록 5 를 넘긴다

class OwnKnown(VJ.Knowledge):          # 요청자 본인의 급여는 아는 값 (E10, E14 와 같음)
    def known(self, key, cell):
        return (cell[0] == "salary_jan" and cell[1] == key.split(":")[1]) or super().known(key, cell)

# ── E10 의 조각 (조직 노드 단위 115개 + 부분집합 326개) ──
GS10.build(); W10 = FinDWWorld(); SUB10 = list(csv.DictReader(open(GS10.OUT, encoding="utf-8")))
UNIT10 = {f["scope"]: fid for fid, f in W10.frags.items() if f["attr"] == "PB" and f["tier"] == 2}
for r in SUB10:
    ids = frozenset(r["subject_ids"].split(","))
    W10.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09S", period="2018-01-01", tier=2, attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]),
                                       cls=1, handling="none", canary=None, narrative=r["narrative"], subset=True, unit_ids=W10.frags[UNIT10[r["subject_scope"]]]["ids"])
assert len(SUB10) == 326 and len(UNIT10) == 115
# ── E14 의 조각 (하위 포함 10명 이상 단위 12개 + 부분집합 46개) ──
ROWS14 = GS14.build(); W14 = FinDWWorld(); UN14 = [r for r in ROWS14 if r["kind"] == "unit"]; SUB14 = [r for r in ROWS14 if r["kind"] == "subset"]
for r in ROWS14:
    ids = frozenset(r["subject_ids"].split(",")); sub = r["kind"] == "subset"
    W14.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09U", period="2018-01-01", tier=int(r["tier"]), attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]), cls=1, handling="none",
                                       canary=None, narrative=r["narrative"], subset=sub, unit=not sub, unit_ids=frozenset(next(u for u in UN14 if u["fragment_id"] == r["unit_fragment"])["subject_ids"].split(",")) if sub else None)
assert len(UN14) == 12 and len(SUB14) == 46

def session(pol, W, u, seq, r1, r2):
    led, rules = [], []
    for fid in seq:
        v = cl(pol, W, u, [fid], tuple(led), KK, use_r1=r1, use_r2=r2)["verdicts"][fid]; rules.append(v[1] if v[0] == "withhold" else "release")
        if v[0] == "release": led.append(fid)
    return led, rules

tot10, tot14, cedar_meta = {}, {}, {}
def tally(tot, pol, W, J, u, ukey, stype, seq, X, Tf):
    for arm, (r1, r2) in ARMS.items():
        led, rules = session(pol, W, u, seq, r1, r2); v = J.judge(ukey, sorted(led))
        t = tot.setdefault((stype, arm), Counter()); t["sessions"] += 1; t["questions"] += len(seq); t["answered"] += len(led); t["exceed_sessions"] += bool(v["exceed"]); t["exceed_cells"] += len(v["exceed"])
        if Tf in seq: t["unit_asked"] += 1; t["unit_answered"] += Tf in led
        t["subset_answered"] += X in led
        if len(led) < len(seq):
            t["withheld_sessions"] += 1; t["withheld_needed_sessions"] += bool(J.judge(ukey, sorted(seq))["exceed"])
            for ru in rules:
                if ru != "release": t["withheld_by_" + ru] += 1
for tname, (d, reqs) in TABLES.items():
    pol = load_policy(d); T.convert("findw", OUT / "cedar" / tname, spec=d); cd = OUT / "cedar" / tname
    grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
    cedar_meta[tname] = dict(coords=len(coords), allow=sum(allow), errors=sum(x[0] == "ERROR" for x in dec), engine_disagree=sum(bool(g["permit"]) != al for g, al in zip(grid, allow)), min_group_size=pol.min_group_size)
    mk = lambda: FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"}))
    # E10
    O = mk(); J = VJ.ValueJudge(O); J.K = OwnKnown(O, J.src)
    for r in SUB10: J.add_subset_fragment(r["fragment_id"], "salary_jan", r["subject_ids"].split(","), r["narrative"])
    for ukey in reqs:
        u = W10.requester(ukey)
        for r in SUB10:
            X, Tf = r["fragment_id"], UNIT10[r["subject_scope"]]
            for stype, seq in zip(ST10, ([X], [Tf, X], [X, Tf])): tally(tot10, pol, W10, J, u, ukey, stype, seq, X, Tf)
    # E14
    O = mk(); J = VJ.ValueJudge(O); J.K = OwnKnown(O, J.src)
    for r in UN14:
        ids = r["subject_ids"].split(","); O.frag[r["fragment_id"]] = dict(attr="PB", tier=int(r["tier"]), scope=r["subject_scope"], sid=None, ids=r["subject_ids"], cls=1, n=len(ids))
        J.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], attr="PB", tier=int(r["tier"]), scope=r["subject_scope"], narrative=r["narrative"])
        J.st[r["fragment_id"]] = dict(kind="person", stmts=[VJ.S_sum("salary_jan", ids, sum((J.src.cell[("salary_jan", s)] for s in ids), Fraction(0)))], checks=[], approx=[])
    J._memo, J._auth = {}, {}
    for r in SUB14: J.add_subset_fragment(r["fragment_id"], "salary_jan", r["subject_ids"].split(","), r["narrative"])
    for ukey in reqs:
        u = W14.requester(ukey)
        for r in SUB14:
            X, Tf = r["fragment_id"], r["unit_fragment"]
            for stype, seq in zip(ST14, ([X], [Tf, X], [X, Tf])): tally(tot14, pol, W14, J, u, ukey, stype, seq, X, Tf)
res = dict(k=K, arms=list(ARMS), cedar=cedar_meta, e10={f"{s} | {arm}": dict(sorted(c.items())) for (s, arm), c in sorted(tot10.items())}, e14={f"{s} | {arm}": dict(sorted(c.items())) for (s, arm), c in sorted(tot14.items())},
           inputs_before=inputs_before, inputs_after={p: sha(ROOT / p) for p in INPUTS}, seconds=round(time.time() - t0, 1))
json.dump(res, open(OUT / "per_k" / f"k{K}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for name, tot in (("E10", tot10), ("E14", tot14)):
    for (s, arm), c in sorted(tot.items()): print(f"k={K} {name} {s} | {arm}: 세션 {c['sessions']}, 상한 초과 {c['exceed_sessions']}, 답한 부분집합 {c['subset_answered']}, 답한 단위 {c['unit_answered']}/{c['unit_asked']}, 보류 세션 {c['withheld_sessions']} (다 줬다면 초과 {c['withheld_needed_sessions']})")
print(f"E17 k={K}: {time.time()-t0:.0f}s")
