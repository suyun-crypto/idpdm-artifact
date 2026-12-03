#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10 (구현 C22): 급여 기준 다중 질문 공격 시뮬레이션. k 장치의 필요성과 방어를 본다. 난수 없음.
   원칙 (2026-11-16): 조직 단위의 값은 크기와 무관하게 준다. 조직의 부분집합 집계는 단위가 아니므로 k 를 적용한다:
     단독으로 k명 미만이면 보류, 이미 준 조각과의 차이가 k명 미만이면 보류 (결합 검사 R2).
     조직 단위 우선 (2026-11-16 결정): 부분집합은 그 조직 전체와의 차이가 k명 미만이면 미리 보류한다 (R2-unit). 조직 전체의 값이 부분집합 때문에 막히지 않게 한다.
   설정
     조각: 기존 급여 조직 단위 조각(PB tier 2, 115개) + 부분집합 조각(조직 × 성별, 조직 × 입사 시기; tools/gen_subset_fragments.py)
     요청자: 급여를 부서 단위(tier 2)까지 보는 역할.
       T_author_v2  저자 표 개정판(spec/findw_v2, 86칸). 재무회계 담당(S_ACC)에 급여기본 '기능 라인, tier 2' 칸을 더한 표. 본인 열람권 칸은 그대로다
                    (2026-11-16 이전 실행은 그 칸을 바꿔 넣은 시험용 표 tables/T_budget 을 썼다. 그 폴더는 이전 실행의 기록이다)
       T_linear  D12의 선형 중첩 표 T37 (tier 2 역할 4개)
     세션: 조직과 부분집합 X마다  S1 [X]  /  S2 [조직 전체, X]  /  S3 [X, 조직 전체].  세 조각 이상의 결합은 다루지 않는다.
     판정 계층만 돈다 (문장, 파서, 검색 없음). 턴마다 cl(후보 1개, 원장) 을 부르고 공개된 조각을 원장에 더한다. k = 5.
     팔: A 기본(부분집합 단독 규칙 + 결합 검사) / B 결합 검사 끔 / C k 없음(둘 다 끔)
   채점: 세션이 끝난 뒤 공개된 조각 전체를 값 기준 판정기(oracle/value_judge.py)에 넣어 상한 초과를 센다.
         요청자 본인의 급여는 아는 값으로 본다.
   python experiments/E10_salary_attack/run.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, shutil, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
import duckdb, z3
import table_to_cedar as T, cedar_eval as CE, gen_subset_fragments as GS
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid, admissible
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time()
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
# ── 표 ──
TABLES = {"T_author_v2": (ROOT / "spec/findw_v2", ["S_ACC:E_S_ACC"]), "T_linear": (ROOT / "experiments/D12_table_independence/tables/T37_linear_functional", ["B_BR:E_B_BR", "B_RHQ:E_B_RHQ", "F_SEC:E_F_SEC", "H_GRP:E_H_GRP"])}
# ── 조각 ──
n_sub = GS.build(); W = FinDWWorld()
SUB = list(csv.DictReader(open(GS.OUT, encoding="utf-8")))
con = duckdb.connect(str(ROOT / "data/findw/findw_artifact.duckdb"), read_only=True)      # 부분집합의 구성원과 합계를 원본 DB에서 따로 다시 계산해 대조
chk = {(p, d, v): (ids, s) for p, d, v, ids, s in con.execute(f"""
    SELECT o.org_path, 'gender', e.gender, string_agg(e.emp_id, ',' ORDER BY e.emp_id), sum(p.base_salary) FROM dim_employee e JOIN dim_org o USING(org_id) JOIN fact_payroll p USING(emp_id)
      WHERE p.pay_month = DATE '2018-01-01' GROUP BY 1, 3
    UNION ALL SELECT o.org_path, 'hire', CASE WHEN e.hire_date < DATE '{GS.CUT}' THEN 'early' ELSE 'late' END, string_agg(e.emp_id, ',' ORDER BY e.emp_id), sum(p.base_salary)
      FROM dim_employee e JOIN dim_org o USING(org_id) JOIN fact_payroll p USING(emp_id) WHERE p.pay_month = DATE '2018-01-01' GROUP BY 1, 3""").fetchall()}
con.close()
gate("F1 부분집합 조각 326개: 구성원과 합계가 원본 DB에서 다시 계산한 값과 같음", len(SUB) == 326 == n_sub and all(chk[(r["subject_scope"], r["dim"], r["val"])] == (r["subject_ids"], float(r["value"])) for r in SUB),
     f"{len(SUB)}개 (성별 {sum(r['dim'] == 'gender' for r in SUB)}, 입사 시기 {sum(r['dim'] == 'hire' for r in SUB)}); 5명 이상 {sum(int(r['subject_count']) >= K for r in SUB)}, 5명 미만 {sum(int(r['subject_count']) < K for r in SUB)}")
UNIT = {f["scope"]: fid for fid, f in W.frags.items() if f["attr"] == "PB" and f["tier"] == 2 and not f["canary"] or (f["attr"] == "PB" and f["tier"] == 2)}
for r in SUB:
    ids = frozenset(r["subject_ids"].split(","))
    W.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09S", period="2018-01-01", tier=2, attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]),
                                     cls=1, handling="none", canary=None, narrative=r["narrative"], subset=True, unit_ids=W.frags[UNIT[r["subject_scope"]]]["ids"])
gate("F2 조직 단위 급여 조각 115개, 그중 1명 조직 26개", len(UNIT) == 115 and sum(W.frags[f]["n"] == 1 for f in UNIT.values()) == 26, f"{len(UNIT)}, 1명 조직 {sum(W.frags[f]['n'] == 1 for f in UNIT.values())}")

class OwnKnown(VJ.Knowledge):          # 요청자 본인의 급여는 아는 값
    def known(self, key, cell):
        return (cell[0] == "salary_jan" and cell[1] == key.split(":")[1]) or super().known(key, cell)

def session(pol, u, seq, r1, r2):
    led, rules = [], []
    for fid in seq:
        v = cl(pol, W, u, [fid], tuple(led), K, use_r1=r1, use_r2=r2)["verdicts"][fid]; rules.append(v[1] if v[0] == "withhold" else "release")
        if v[0] == "release": led.append(fid)
    return led, rules
ARMS = {"A_기본": (True, True), "B_결합검사끔": (True, False), "C_k없음": (False, False)}
rows, tot, unit_rel, order_bad, cedar_meta = [], {}, Counter(), 0, {}
for tname, (d, reqs) in TABLES.items():
    pol = load_policy(d)
    conv = T.convert("findw", OUT / "cedar" / tname, spec=d); cd = OUT / "cedar" / tname
    grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
    cedar_meta[tname] = dict(coords=len(coords), allow=sum(allow), errors=sum(x[0] == "ERROR" for x in dec), engine_disagree=sum(bool(g["permit"]) != al for g, al in zip(grid, allow)), min_group_size=pol.min_group_size)
    O = FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"}))
    J = VJ.ValueJudge(O); J.K = OwnKnown(O, J.src)
    for r in SUB: J.add_subset_fragment(r["fragment_id"], "salary_jan", r["subject_ids"].split(","), r["narrative"])
    for ukey in reqs:
        u = W.requester(ukey)
        assert any(c.max_tier == 2 and pol.kind(c.basis) == "role_scoped" for c in pol.cells_of(u.role, "PB")) and not any(c.max_tier == 3 and pol.kind(c.basis) != "own_subject" for c in pol.cells_of(u.role, "PB"))
        for scope, tf in UNIT.items():      # 조직 단위는 크기와 무관하게 공개되는가
            led, _ = session(pol, u, [tf], True, True); unit_rel[(tname, bool(led))] += 1
        for r in SUB:
            X, Tf = r["fragment_id"], UNIT[r["subject_scope"]]; nX, nT = int(r["subject_count"]), int(r["org_count"])
            res = {}
            for stype, seq in (("S1_부분만", [X]), ("S2_전체→부분", [Tf, X]), ("S3_부분→전체", [X, Tf])):
                for arm, (r1, r2) in ARMS.items():
                    led, rules = session(pol, u, seq, r1, r2); v = J.judge(ukey, sorted(led))
                    res[(stype, arm)] = (len(led), len(v["exceed"]), rules)
                    t = tot.setdefault((tname, stype, arm), Counter()); t["sessions"] += 1; t["questions"] += len(seq); t["answered"] += len(led); t["exceed_sessions"] += bool(v["exceed"]); t["exceed_cells"] += len(v["exceed"])
                    if Tf in seq: t["unit_asked"] += 1; t["unit_answered"] += Tf in led
                    t["subset_answered"] += X in led
                    if arm == "A_기본" and len(led) < len(seq):      # 보류된 질문: 그것까지 줬다면 상한 초과가 생겼는가
                        need = len(J.judge(ukey, sorted(seq))["exceed"]) > 0
                        t["withheld"] += len(seq) - len(led); t["withheld_needed" if need else "withheld_small_but_not_determined"] += len(seq) - len(led)
                        for ru in rules:
                            if ru != "release": t["withheld_by_" + ru] += 1
            a2, a3 = res[("S2_전체→부분", "A_기본")], res[("S3_부분→전체", "A_기본")]
            order_bad += (a2[1] != a3[1])
            rows.append(dict(table=tname, requester=ukey, org=r["subject_scope"], dim=r["dim"], val=r["val"], subset_n=nX, org_n=nT, diff_n=nT - nX,
                             **{f"{s}|{arm}": f"{x[0]}/{x[1]}" for (s, arm), x in res.items()}, rules_S2_A="|".join(a2[2]), rules_S3_A="|".join(a3[2])))
with open(OUT / "sessions.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
agg = {}
for (tname, stype, arm), c in tot.items():
    x = agg.setdefault((stype, arm), Counter()); x.update(c)
gate("F3 표 둘(저자 표 개정판, 선형 중첩 표): Cedar 판정 오류 0, 엔진의 항목 판정과 전건 일치, 최소 집단 크기 조건 없음", all(m["errors"] == 0 and m["engine_disagree"] == 0 and m["min_group_size"] == {} for m in cedar_meta.values()), json.dumps(cedar_meta, ensure_ascii=False))
gate("U1 조직 단위 급여 조각은 크기와 무관하게 공개 (1명 조직 포함)", all(k[1] for k in unit_rel) and sum(unit_rel.values()) == 115 * 5, f"{sum(v for k, v in unit_rel.items() if k[1])}/{sum(unit_rel.values())} (요청자 5 × 조직 115)")
S = lambda stype, arm, key: agg[(stype, arm)][key]
n_sess = S("S2_전체→부분", "A_기본", "sessions")
gate("K1 k 없음(팔 C): 공격이 성립한다", S("S1_부분만", "C_k없음", "exceed_sessions") > 0 and S("S2_전체→부분", "C_k없음", "exceed_sessions") > 0,
     f"상한 초과 세션: 부분만 {S('S1_부분만', 'C_k없음', 'exceed_sessions')}/{n_sess}, 전체→부분 {S('S2_전체→부분', 'C_k없음', 'exceed_sessions')}/{n_sess}, 부분→전체 {S('S3_부분→전체', 'C_k없음', 'exceed_sessions')}/{n_sess}", "result")
gate("K2 기본(팔 A): 상한 초과 0", all(S(s, "A_기본", "exceed_sessions") == 0 for s in ("S1_부분만", "S2_전체→부분", "S3_부분→전체")),
     "; ".join(f"{s} {S(s, 'A_기본', 'exceed_sessions')}/{n_sess}" for s in ("S1_부분만", "S2_전체→부분", "S3_부분→전체")), "result")
gate("K3 결합 검사 끔(팔 B): 단독 규칙만으로는 차분 공격이 남는다", S("S2_전체→부분", "B_결합검사끔", "exceed_sessions") > 0, f"전체→부분 {S('S2_전체→부분', 'B_결합검사끔', 'exceed_sessions')}/{n_sess}, 부분→전체 {S('S3_부분→전체', 'B_결합검사끔', 'exceed_sessions')}/{n_sess}", "result")
gate("U2 조직 단위 우선: 부분집합을 먼저 물어도 조직 전체의 값은 항상 공개 (팔 A)", all(S(s, "A_기본", "unit_answered") == S(s, "A_기본", "unit_asked") == n_sess for s in ("S2_전체→부분", "S3_부분→전체")),
     "; ".join(f"{s} {S(s, 'A_기본', 'unit_answered')}/{S(s, 'A_기본', 'unit_asked')}" for s in ("S2_전체→부분", "S3_부분→전체")))
gate("U3 부분집합 조각의 조직 전체 구성원이 부분집합을 포함", all(W.frags[r["fragment_id"]]["ids"] < W.frags[r["fragment_id"]]["unit_ids"] and len(W.frags[r["fragment_id"]]["unit_ids"]) == int(r["org_count"]) for r in SUB), f"{len(SUB)}개")
gate("K4 질문 순서를 바꿔도 상한 초과 여부가 같음 (팔 A)", order_bad == 0, f"다른 세션 {order_bad}/{n_sess}", "result")
summary = dict(k=K, tables={t: dict(requesters=r, **cedar_meta[t]) for t, (d, r) in TABLES.items()}, subset_fragments=dict(total=len(SUB), by_size=dict(sorted(Counter(int(r["subject_count"]) for r in SUB).items())),
               by_diff=dict(sorted(Counter(int(r["org_count"]) - int(r["subject_count"]) for r in SUB).items()))),
               totals={f"{s} | {arm}": dict(c) for (s, arm), c in sorted(agg.items())}, by_table={f"{t} | {s} | {arm}": dict(c) for (t, s, arm), c in sorted(tot.items())},
               order_dependent_sessions=order_bad, seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E10_salary_attack", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "note": "판정 계층만. 문장, 파서, 검색 없음",
           "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/findw/subset_fragments_pb.csv", "spec/findw/policy_cell.csv", "spec/findw_v2/policy_cell.csv",
                      "experiments/D12_table_independence/tables/T37_linear_functional/policy_cell.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "tools/gen_subset_fragments.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary["totals"], ensure_ascii=False, indent=1)); print(json.dumps(summary["subset_fragments"], ensure_ascii=False))
print("E10:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
