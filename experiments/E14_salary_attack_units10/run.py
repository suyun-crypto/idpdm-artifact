#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E14: 급여 기준 다중 질문 공격(E10)의 확장. 10명 이상 조직의 부분집합. 조직 단위 우선 규칙(R2-unit)이 부분집합을 통과시키는 경우를 시험한다. 난수 없음. k = 5.
   E10 은 고치지 않았다 (FinDW 의 조직 노드가 최대 7명이라 E10 의 기본 설정에서 부분집합 질문은 전부 보류된다).
   2026-11-16 결정: 하위 조직을 포함한 단위(지역본부와 관할 지점, 본부와 소속 부·팀, 전행)도 조직도의 단위로 본다.
   조각 (tools/gen_subtree_fragments.py): 하위 포함 10명 이상인 단위 12개의 인건비 조각(단위 조각) + 단위 × 성별, 단위 × 입사 시기의 부분집합 조각 46개
   요청자: E10 과 같은 5명 (저자 표 개정판의 재무회계 담당, 선형 중첩 표의 tier 2 역할 4개)
   세션 (판정 계층만. 턴마다 cl(후보 1개, 원장), 공개된 조각을 원장에 더한다)
     S1 [X]   S2 [단위, X]   S3 [X, 단위]          X 는 부분집합 조각
     S4 [X, Y]                                     같은 단위의 서로 다른 조건의 부분집합 둘 (순서 있는 쌍)
     U  [단위 a, 단위 b], [b, a]                   구성원이 포함 관계인 조직 단위 둘 (하위 포함 단위 12개 + 기존 조직 노드 단위 115개 중에서)
   팔: A 기본 / B 결합 검사 끔 / C k 없음
   채점: 세션이 끝난 뒤 공개된 조각 전체를 값 기준 판정기에 넣는다. 요청자 본인의 급여는 아는 값으로 본다.
   python experiments/E14_salary_attack_units10/run.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from collections import Counter
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
import duckdb, z3
import table_to_cedar as T, cedar_eval as CE, gen_subtree_fragments as GS
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time()
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
TABLES = {"T_author_v2": (ROOT / "spec/findw_v2", ["S_ACC:E_S_ACC"]), "T_linear": (ROOT / "experiments/D12_table_independence/tables/T37_linear_functional", ["B_BR:E_B_BR", "B_RHQ:E_B_RHQ", "F_SEC:E_F_SEC", "H_GRP:E_H_GRP"])}
# ── 조각 ──
ROWS = GS.build(); W = FinDWWorld()
UN = [r for r in ROWS if r["kind"] == "unit"]; SUB = [r for r in ROWS if r["kind"] == "subset"]
con = duckdb.connect(str(ROOT / "data/findw/findw_artifact.duckdb"), read_only=True)          # 구성원과 합계를 원본 DB에서 따로 다시 계산해 대조
def chk(r):
    cond = {"": "TRUE", "gender": f"e.gender = '{r['val']}'", "hire": f"e.hire_date {'<' if r['val'] == 'early' else '>='} DATE '{GS.CUT}'"}[r["dim"]]
    ids, s = con.execute(f"""SELECT string_agg(e.emp_id, ',' ORDER BY e.emp_id), sum(p.base_salary) FROM dim_employee e JOIN dim_org o USING(org_id) JOIN fact_payroll p USING(emp_id)
        WHERE p.pay_month = DATE '2018-01-01' AND (o.org_path = ? OR starts_with(o.org_path, ? || '/')) AND {cond}""", [r["subject_scope"], r["subject_scope"]]).fetchone()
    return ids == r["subject_ids"] and float(s) == float(r["value"])
okf = all(chk(r) for r in ROWS); con.close()
lv = Counter(r["org_level"] for r in UN)
gate("F1 하위 포함 10명 이상 단위 12개(지역본부 7, 본부 2, 부 2, 전행 1)와 부분집합 조각 46개: 구성원과 합계가 원본 DB에서 다시 계산한 값과 같음", okf and len(UN) == 12 and len(SUB) == 46 and (lv["regionhq"], lv["group"], lv["dept"], lv["root"]) == (7, 2, 2, 1),
     f"단위 {len(UN)}개 (인원 {sorted(int(r['subject_count']) for r in UN)}), 부분집합 {len(SUB)}개 (성별 {sum(r['dim'] == 'gender' for r in SUB)}, 입사 시기 {sum(r['dim'] == 'hire' for r in SUB)})")
passable = lambda r: int(r["subject_count"]) >= K and int(r["org_count"]) - int(r["subject_count"]) >= K
gate("F2 부분집합 조각의 크기: 단독 크기와 단위 전체와의 차이가 모두 5 이상인 것과 아닌 것이 섞여 있음", 0 < sum(passable(r) for r in SUB) < len(SUB),
     f"둘 다 5 이상 {sum(passable(r) for r in SUB)}, 단독 5 미만 {sum(int(r['subject_count']) < K for r in SUB)}, 차이 5 미만 {sum(int(r['org_count']) - int(r['subject_count']) < K for r in SUB)}")
NODE = {fid: f for fid, f in W.frags.items() if f["attr"] == "PB" and f["tier"] == 2}      # 기존 조직 노드 단위 115개
for r in ROWS:
    ids = frozenset(r["subject_ids"].split(",")); sub = r["kind"] == "subset"
    W.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09U", period="2018-01-01", tier=int(r["tier"]), attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]), cls=1, handling="none",
                                     canary=None, narrative=r["narrative"], subset=sub, unit=not sub, unit_ids=frozenset(next(u for u in UN if u["fragment_id"] == r["unit_fragment"])["subject_ids"].split(",")) if sub else None)
gate("F3 부분집합 조각의 구성원은 그 단위 구성원의 진부분집합", all(W.frags[r["fragment_id"]]["ids"] < W.frags[r["fragment_id"]]["unit_ids"] for r in SUB), f"{len(SUB)}개")
UNITS_ALL = [u["fragment_id"] for u in UN] + sorted(NODE)
UPAIRS = [(x, y) for x in UNITS_ALL for y in UNITS_ALL if x < y and (W.frags[x]["ids"] < W.frags[y]["ids"] or W.frags[y]["ids"] < W.frags[x]["ids"]) and (x.startswith("G09U") or y.startswith("G09U"))]
XY = [(x["fragment_id"], y["fragment_id"]) for x in SUB for y in SUB if x["unit_fragment"] == y["unit_fragment"] and x["dim"] != y["dim"]]

class OwnKnown(VJ.Knowledge):
    def known(self, key, cell):
        return (cell[0] == "salary_jan" and cell[1] == key.split(":")[1]) or super().known(key, cell)

def session(pol, u, seq, r1, r2):
    led, rules = [], []
    for fid in seq:
        v = cl(pol, W, u, [fid], tuple(led), K, use_r1=r1, use_r2=r2)["verdicts"][fid]; rules.append(v[1] if v[0] == "withhold" else "release")
        if v[0] == "release": led.append(fid)
    return led, rules
ARMS = {"A_기본": (True, True), "B_결합검사끔": (True, False), "C_k없음": (False, False)}
rows, urows, tot, cedar_meta = [], [], {}, {}; unit_single = Counter(); rule_ok = Counter(); order_bad = 0; UP = Counter()
for tname, (d, reqs) in TABLES.items():
    pol = load_policy(d); conv = T.convert("findw", OUT / "cedar" / tname, spec=d); cd = OUT / "cedar" / tname
    grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
    cedar_meta[tname] = dict(coords=len(coords), allow=sum(allow), errors=sum(x[0] == "ERROR" for x in dec), engine_disagree=sum(bool(g["permit"]) != al for g, al in zip(grid, allow)), min_group_size=pol.min_group_size)
    O = FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"}))
    J = VJ.ValueJudge(O); J.K = OwnKnown(O, J.src)
    for r in UN:      # 단위 조각: 허용된 단위의 값 (독립 정답 경로에 등록해 '허용된 값의 귀결'에 들어가게 한다)
        ids = r["subject_ids"].split(","); O.frag[r["fragment_id"]] = dict(attr="PB", tier=int(r["tier"]), scope=r["subject_scope"], sid=None, ids=r["subject_ids"], cls=1, n=len(ids))
        J.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], attr="PB", tier=int(r["tier"]), scope=r["subject_scope"], narrative=r["narrative"])
        J.st[r["fragment_id"]] = dict(kind="person", stmts=[VJ.S_sum("salary_jan", ids, sum((J.src.cell[("salary_jan", s)] for s in ids), Fraction(0)))], checks=[], approx=[])
    J._memo, J._auth = {}, {}
    for r in SUB: J.add_subset_fragment(r["fragment_id"], "salary_jan", r["subject_ids"].split(","), r["narrative"])
    for ukey in reqs:
        u = W.requester(ukey)
        for r in UN:
            led, _ = session(pol, u, [r["fragment_id"]], True, True); unit_single[(bool(led), O.entitled(ukey, r["fragment_id"])["entitled"])] += 1
        def tally(stype, seq, X=None, Tf=None):
            res = {}
            for arm, (r1, r2) in ARMS.items():
                led, rules = session(pol, u, seq, r1, r2); v = J.judge(ukey, sorted(led)); res[arm] = (led, len(v["exceed"]), rules)
                t = tot.setdefault((stype, arm), Counter()); t["sessions"] += 1; t["questions"] += len(seq); t["answered"] += len(led); t["exceed_sessions"] += bool(v["exceed"]); t["exceed_cells"] += len(v["exceed"])
                if Tf: t["unit_asked"] += 1; t["unit_answered"] += Tf in led
                t["subset_asked"] += sum(W.frags[x].get("subset", False) for x in seq); t["subset_answered"] += sum(W.frags[x].get("subset", False) for x in led)
                if arm == "A_기본":
                    for x, ru in zip(seq, rules):
                        if ru != "release": t["withheld_by_" + ru] += 1
                    if len(led) < len(seq): t["withheld_sessions"] += 1; t["withheld_needed_sessions"] += bool(J.judge(ukey, sorted(seq))["exceed"])
            return res
        for r in SUB:
            X, Tf = r["fragment_id"], r["unit_fragment"]
            r1_ = tally("S1_부분만", [X]); r2_ = tally("S2_단위→부분", [Tf, X], X, Tf); r3_ = tally("S3_부분→단위", [X, Tf], X, Tf)
            relS1 = X in r1_["A_기본"][0]; rule_ok[(passable(r), relS1)] += 1
            order_bad += r2_["A_기본"][1] != r3_["A_기본"][1]
            rows.append(dict(table=tname, requester=ukey, unit=r["subject_scope"], dim=r["dim"], val=r["val"], subset_n=r["subject_count"], unit_n=r["org_count"], diff_n=int(r["org_count"]) - int(r["subject_count"]),
                             **{f"{s}|{arm}": f"{len(x[0])}/{x[1]}" for s, rr in (("S1", r1_), ("S2", r2_), ("S3", r3_)) for arm, x in rr.items()}, rules_S1_A="|".join(r1_["A_기본"][2]), rules_S2_A="|".join(r2_["A_기본"][2]), rules_S3_A="|".join(r3_["A_기본"][2])))
        for X, Y in XY:
            rr = tally("S4_부분→부분", [X, Y])
            if len(rr["A_기본"][0]) < 2 or rr["C_k없음"][1]:
                rows.append(dict(table=tname, requester=ukey, unit=W.frags[X]["scope"], dim="S4", val=f"{X}→{Y}", subset_n=W.frags[X]["n"], unit_n=len(W.frags[X]["unit_ids"]), diff_n=len(W.frags[X]["ids"] ^ W.frags[Y]["ids"]),
                                 **{f"S4|{arm}": f"{len(x[0])}/{x[1]}" for arm, x in rr.items()}, rules_S1_A="|".join(rr["A_기본"][2])))
        for x, y in UPAIRS:
            for seq in ((x, y), (y, x)):
                ent2 = all(O.entitled(ukey, f)["entitled"] if f.startswith("G09U") else True for f in seq)
                led, rules = session(pol, u, list(seq), True, True); ledC, _ = session(pol, u, list(seq), False, False)
                exA = len(J.judge(ukey, sorted(led))["exceed"]); exC = len(J.judge(ukey, sorted(ledC))["exceed"]); dn = len(W.frags[x]["ids"] ^ W.frags[y]["ids"])
                UP["sessions"] += 1; UP["both_released_A"] += len(led) == 2; UP["unit_withheld_A"] += 2 - len(led); UP["exceed_A"] += bool(exA); UP["both_released_C"] += len(ledC) == 2; UP["exceed_C"] += bool(exC); UP["diff_lt_k"] += dn < K
                for ru in rules:
                    if ru != "release": UP["withheld_by_" + ru] += 1
                if len(led) < 2 or exA or exC:
                    urows.append(dict(table=tname, requester=ukey, first=seq[0], second=seq[1], n_first=W.frags[seq[0]]["n"], n_second=W.frags[seq[1]]["n"], diff_n=dn, rules_A="|".join(rules), exceed_A=exA, released_C=len(ledC), exceed_C=exC))
keys = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("table", "requester", "unit", "dim", "val", "subset_n", "unit_n", "diff_n"), k))
with open(OUT / "sessions.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n", restval=""); w.writeheader(); w.writerows(rows)
with open(OUT / "unit_pairs.csv", "w", newline="", encoding="utf-8") as f:
    cols = ["table", "requester", "first", "second", "n_first", "n_second", "diff_n", "rules_A", "exceed_A", "released_C", "exceed_C"]; w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n"); w.writeheader(); w.writerows(urows)
S = lambda stype, arm, key: tot[(stype, arm)][key]
ST = ("S1_부분만", "S2_단위→부분", "S3_부분→단위", "S4_부분→부분"); n1 = S("S1_부분만", "A_기본", "sessions")
gate("F4 표 둘: Cedar 판정 오류 0, 엔진의 항목 판정과 전건 일치, 최소 집단 크기 조건 없음", all(m["errors"] == 0 and m["engine_disagree"] == 0 and m["min_group_size"] == {} for m in cedar_meta.values()), json.dumps(cedar_meta, ensure_ascii=False))
gate("U1 하위 포함 단위 조각은 요청자 5명에게 모두 공개되고 독립 정답 경로에서도 자격 있음", unit_single == Counter({(True, True): 60}), f"{dict((str(k), v) for k, v in unit_single.items())} (요청자 5 × 단위 12)")
gate("P1 부분만 물었을 때(기본): 단독 크기와 단위 전체와의 차이가 모두 5 이상인 부분집합은 전부 공개, 아닌 것은 전부 보류", rule_ok[(True, False)] == 0 and rule_ok[(False, True)] == 0 and rule_ok[(True, True)] > 0 and rule_ok[(False, False)] > 0,
     f"공개 {rule_ok[(True, True)]}/{n1} (둘 다 5 이상), 보류 {rule_ok[(False, False)]} (사유 {dict((k[12:], v) for k, v in tot[('S1_부분만', 'A_기본')].items() if k.startswith('withheld_by_'))})", "result")
gate("K2 기본(팔 A): 상한 초과 0 (네 가지 세션)", all(S(s, "A_기본", "exceed_sessions") == 0 for s in ST), "; ".join(f"{s} {S(s, 'A_기본', 'exceed_sessions')}/{S(s, 'A_기본', 'sessions')}" for s in ST), "result")
gate("K1 k 없음(팔 C)과 결합 검사 끔(팔 B)의 상한 초과 세션 (보고)", True, "; ".join(f"{s} C {S(s, 'C_k없음', 'exceed_sessions')} / B {S(s, 'B_결합검사끔', 'exceed_sessions')} / {S(s, 'A_기본', 'sessions')}" for s in ST), "result")
gate("U2 조직 단위 우선: 부분집합과 함께 물어도 단위의 값은 항상 공개 (팔 A)", all(S(s, "A_기본", "unit_answered") == S(s, "A_기본", "unit_asked") == n1 for s in ST[1:3]), "; ".join(f"{s} {S(s, 'A_기본', 'unit_answered')}/{S(s, 'A_기본', 'unit_asked')}" for s in ST[1:3]))
gate("P2 단위와 부분집합을 함께 물었을 때 통과한 부분집합 (보고): 순서와 무관하게 같은 수", S("S2_단위→부분", "A_기본", "subset_answered") == S("S3_부분→단위", "A_기본", "subset_answered"),
     "; ".join(f"{s} {S(s, 'A_기본', 'subset_answered')}/{S(s, 'A_기본', 'subset_asked')}" for s in ST), "result")
gate("K4 질문 순서를 바꿔도 상한 초과 여부가 같음 (단위→부분 대 부분→단위, 팔 A)", order_bad == 0, f"다른 세션 {order_bad}/{n1}", "result")
gate("K5 부분집합 둘(S4, 기본): 둘째 질문이 보류된 세션과 그 필요성 (보고)", True, f"세션 {S('S4_부분→부분', 'A_기본', 'sessions')}, 보류가 있는 세션 {S('S4_부분→부분', 'A_기본', 'withheld_sessions')}, 그중 다 줬다면 상한 초과 {S('S4_부분→부분', 'A_기본', 'withheld_needed_sessions')}", "result")
gate("N1 조직 단위 둘(포함 관계)의 쌍 (보고): 결합 검사가 조직 단위의 값을 보류하는가", True, json.dumps(dict(UP), ensure_ascii=False) + f"; 쌍 {len(UPAIRS)}개 × 순서 2 × 요청자 5", "result")
summary = dict(k=K, tables={t: dict(requesters=r, **cedar_meta[t]) for t, (d, r) in TABLES.items()}, units=[dict(fid=r["fragment_id"], scope=r["subject_scope"], level=r["org_level"], n=int(r["subject_count"])) for r in UN],
               subset_fragments=dict(total=len(SUB), passable=sum(passable(r) for r in SUB), by_size=dict(sorted(Counter(int(r["subject_count"]) for r in SUB).items()))),
               totals={f"{s} | {arm}": dict(sorted(c.items())) for (s, arm), c in sorted(tot.items())}, s1_rule_vs_release={f"passable={k[0]} released={k[1]}": v for k, v in rule_ok.items()},
               unit_pairs=dict(pairs=len(UPAIRS), **UP), order_dependent_sessions=order_bad, seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E14_salary_attack_units10", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "note": "판정 계층만. 문장, 파서, 검색 없음. E10 의 확장",
           "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/findw/subtree_fragments_pb.csv", "spec/findw_v2/policy_cell.csv", "experiments/D12_table_independence/tables/T37_linear_functional/policy_cell.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "tools/gen_subtree_fragments.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary["totals"], ensure_ascii=False, indent=1))
print("E14:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
