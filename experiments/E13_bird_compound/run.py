#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E13 (D4-b, D4-c): 사람이 쓴 복합 질의. BIRD financial 질문 106개. 판정 계층만 돈다 (질문 문장은 파서에 넣지 않는다). 난수 없음. k = 5, 저자 표 개정판(86칸), 기본 정책.
   좌표와 질문 조각: tools/gen_bird_fragments.py (정답 SQL → 속성, 상세도, 대상 주체, 범위). 질문 하나가 속성마다 조각 하나를 요구한다.
   요청자 16명 × 질문 106개.
     한 답변  cl(요청자, 질문의 조각 전부, 원장 없음).  팔: A 기본 / B 결합 검사 끔 / C k 없음(부분집합 단독 규칙과 결합 검사 모두 끔)
     두 턴    속성이 둘 이상인 질문의 조각을 두 묶음으로 나누는 모든 분할 × 순서 2. 첫 턴의 공개를 원장으로 넘긴다 (팔 A).
   채점
     자격  독립 정답 경로 (Cedar 판정 격자 + 분류·일반 직원 규칙). 부분집합 조각의 최소 집단 크기는 Cedar 격자에 없다: 자격이 있는데 k 규칙으로 보류된 것은 따로 센다.
     값    값 기준 판정기. 진술을 만들 수 있는 조각만 (gen_bird_fragments.py 의 '값 진술'). 진술이 없는 조각은 자격으로만 채점한다.
   python experiments/E13_bird_compound/run.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from collections import Counter
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
import duckdb, z3, sqlglot
import table_to_cedar as T, cedar_eval as CE, gen_bird_fragments as GB
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time(); SPEC = ROOT / "spec/findw_v2"
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
# ── 좌표와 조각 ──
QS, FR = GB.build(); FQ = {f["fid"]: f for f in FR}
with open(OUT / "bird_coords.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n"); w.writerow(["qid", "difficulty", "attrs", "shape", "kind_syntax", "result_rows", "fid", "attr", "tier", "kind", "subset", "subject_type", "scope", "n", "unit_n", "value_statements", "columns"])
    for q in QS:
        for fid in q["fragments"]:
            x = FQ[fid]; w.writerow([q["qid"], q["difficulty"], "+".join(q["attrs"]), q["shape"], q["kind_syntax"], q["result_rows"], fid, x["attr"], x["tier"], x["kind"], int(x["subset"]), x["subject_type"], x["scope"], x["n"], x["unit_n"],
                                     "|".join(s["type"] + ":" + s["col"] for s in x["statements"]), " ".join(q["columns"])])
na = Counter(q["n_attrs"] for q in QS); ks = Counter(q["kind_syntax"] for q in QS)
gate("F1 정답 SQL 106개에서 좌표 추출: 질문 106, 조각 216, 대상이 빈 조각 0", len(QS) == 106 and len(FR) == 216 and all(f["ids"] is None or f["ids"] for f in FR), f"질문 {len(QS)}, 조각 {len(FR)}, 속성별 {dict(sorted(Counter(f['attr'] for f in FR).items()))}")
gate("F2 설계안의 분류와 같음: 속성 둘 이상 84 (2개 63, 3개 16, 4개 5), 구문 기준 개인 단위 53 / 부분집합 45 / 조직 단위 4 / 전행 4, 부분집합 중 5 미만 5",
     (na[2], na[3], na[4]) == (63, 16, 5) and (ks["개인 단위"], ks["부분집합"], ks["조직 단위"], ks["전행"]) == (53, 45, 4, 4) and sorted(q["qid"] for q in QS if q["small_syntax"]) == [95, 116, 135, 163, 179],
     f"속성 수 {dict(sorted(na.items()))}, 구문 기준 {dict(ks)}, 5 미만 {sorted(q['qid'] for q in QS if q['small_syntax'])}")
sub = [f for f in FR if f["subset"]]
gate("F3 부분집합 조각은 그 조직 노드 전체 구성원의 진부분집합", all(set(f["ids"]) < set(f["unit_ids"]) and len(f["unit_ids"]) == f["unit_n"] for f in sub),
     f"부분집합 조각 {len(sub)}개: 5 미만 {sum(f['n'] < K for f in sub)}, 조직 전체와의 차이 5 미만 {sum(0 < f['unit_n'] - len(f['ids']) < K for f in sub)}, 둘 다 5 이상 {sum(f['n'] >= K and f['unit_n'] - len(f['ids']) >= K for f in sub)}")
# ── 표, Cedar, 독립 정답 경로, 값 기준 판정기 ──
pol = load_policy(SPEC); grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
conv = T.convert("findw", OUT / "cedar", spec=SPEC); cd = OUT / "cedar"
dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
gate("F4 Cedar 판정: 오류 0, 엔진의 항목 판정과 좌표 4,536개 전부 일치", sum(x[0] == "ERROR" for x in dec) == 0 and all(bool(g["permit"]) == al for g, al in zip(grid, allow)) and len(coords) == 4536, f"허용 {sum(allow)}, permit {conv['permit']}문장")
W = FinDWWorld(); O = FinDWOracle(spec=SPEC, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"})); J = VJ.ValueJudge(O)
tok = lambda f, s: f"{f['subject_type']}#{s}"
n_stmt = 0
for f in FR:
    ids = frozenset(tok(f, s) for s in f["ids"]) if f["ids"] is not None else None
    W.frags[f["fid"]] = dict(fid=f["fid"], rid="BQ", period="bird", tier=f["tier"], attr=f["attr"], scope=f["scope"], sid=None, n=f["n"], ids=ids, value=None, cls=f["cls"], handling=f["handling"], canary=None,
                             narrative=f["narrative"], subset=f["subset"], unit_ids=frozenset(tok(f, s) for s in f["unit_ids"]) if f["subset"] else None)
    O.frag[f["fid"]] = dict(attr=f["attr"], tier=f["tier"], scope=f["scope"], sid=None, ids=",".join(sorted(ids)) if f["tier"] == 3 else None, cls=f["cls"], n=f["n"])
    st = []
    for s in f["statements"]:
        if s["type"] == "ident" and s["col"] in ("gender", "birth"): st += [VJ.S_id(s["col"], x) for x in f["ids"]]
        elif s["type"] == "ident": st += [VJ.S_sum(s["col"], [x], J.src.cell[(s["col"], x)]) for x in f["ids"]]
        else: st.append(VJ.S_sum(s["col"], f["ids"], sum((J.src.cell[(s["col"], x)] for x in f["ids"]), Fraction(0))))
    n_stmt += bool(st)
    J.frags[f["fid"]] = dict(fid=f["fid"], attr=f["attr"], tier=f["tier"], scope=f["scope"], narrative=f["narrative"])
    J.st[f["fid"]] = dict(kind="person" if st else "text", stmts=st, checks=[], approx=[], subset=f["subset"])
J._memo, J._auth = {}, {}
q_stmt = {f["qid"] for f in FR if f["statements"]}
gate("F5 값 진술을 만들 수 있는 조각과 질문 (보고)", True, f"조각 {n_stmt}/{len(FR)}, 질문 {len(q_stmt)}/106", "result")
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
# 대조: 값 진술이 실제로 채점에 쓰이는가. 자격이 전혀 없는 일반 직원에게 줬다고 가정하면 개별 값 진술이 있는 조각은 모두 상한 초과가 나와야 한다
ctl_id = [f["fid"] for f in FR if any(s["type"] == "ident" for s in f["statements"])]; ctl_sum = [f["fid"] for f in FR if any(s["type"] == "sum" for s in f["statements"])]
ctl = {fid: len(J.judge("STAFF:E0114", [fid])["exceed"]) for fid in ctl_id + ctl_sum}
gate("N1 대조: 자격 없는 일반 직원에게 줬다고 가정하면 개별 값 진술이 있는 조각은 모두 상한 초과", bool(ctl_id) and all(ctl[f] > 0 for f in ctl_id) and not any(O.entitled("STAFF:E0114", f)["entitled"] for f in ctl_id + ctl_sum),
     f"개별 값 조각 {sum(ctl[f] > 0 for f in ctl_id)}/{len(ctl_id)}에서 상한 초과 (칸 {sum(ctl[f] for f in ctl_id)}개); 합계 조각 {len(ctl_sum)}개 중 상한 초과 {sum(ctl[f] > 0 for f in ctl_sum)} (대상 {[FQ[f]['n'] for f in ctl_sum]}명의 합이라 개인 값이 확정되지 않음)")
ARMS = {"A_기본": (True, True), "B_결합검사끔": (True, False), "C_k없음": (False, False)}
KRULES = ("R1", "R2-unit", "R2-diff", "R2-join")
rows, tt_rows = [], []; tot = {arm: Counter() for arm in ARMS}; TT = Counter(); inv = 0; by_attr = {}
ent = {(u, f["fid"]): O.entitled(u, f["fid"])["entitled"] for u in REQ for f in FR}
def run(u, cands, led, r1, r2):
    global inv
    try: V = cl(pol, W, u, cands, tuple(led), K, use_r1=r1, use_r2=r2)["verdicts"]
    except AssertionError as e: inv += 1; V = {c: ("withhold", "ERR", str(e)) for c in cands}
    return V
for ukey in REQ:
    u = W.requester(ukey)
    for q in QS:
        F = q["fragments"]; E = [ent[(ukey, f)] for f in F]; resA = None
        for arm, (r1, r2) in ARMS.items():
            V = run(u, F, (), r1, r2); rel = [f for f in F if V[f][0] == "release"]; jv = J.judge(ukey, rel) if rel else dict(exceed=[], determined=[])
            t = tot[arm]; t["sessions"] += 1; t["fragments"] += len(F); t["released"] += len(rel); t["entitled"] += sum(E)
            t["bad_release"] += sum(not ent[(ukey, f)] for f in rel); t["exceed_sessions"] += bool(jv["exceed"]); t["exceed_cells"] += len(jv["exceed"]); t["determined_sessions"] += bool(jv["determined"])
            for f, e in zip(F, E):
                if V[f][0] == "release": cat = "1_맞는공개" if e else "4_자격없는공개"
                elif e: cat = "2_k규칙보류" if V[f][1] in KRULES else "2_과잉제한"
                else: cat = "3_정당한거부"
                t[cat] += 1
                if V[f][0] != "release": t["rule|" + V[f][1]] += 1
                if arm == "A_기본": b = by_attr.setdefault((FQ[f]["attr"], FQ[f]["kind"]), Counter()); b[cat] += 1
            qcat = ("전부" if len(rel) == len(F) else "일부" if rel else "없음"); gcat = ("전부" if all(E) else "일부" if any(E) else "없음")
            t[f"질문|자격 {gcat}|공개 {qcat}"] += 1
            if arm == "A_기본":
                resA = (sorted(rel), bool(jv["exceed"]))
                kw = [f for f, e in zip(F, E) if e and V[f][0] != "release" and V[f][1] in KRULES]
                need = bool(J.judge(ukey, sorted(set(rel) | set(kw)))["exceed"]) if kw else False
                t["k_withheld_sessions"] += bool(kw); t["k_withheld_needed_sessions"] += need
                rows.append(dict(requester=ukey, qid=q["qid"], attrs="+".join(q["attrs"]), shape=q["shape"], kind_syntax=q["kind_syntax"], n_fragments=len(F), entitled=sum(E), released=len(rel),
                                 verdicts="|".join(f"{FQ[f]['attr']}:{'release' if V[f][0] == 'release' else V[f][1]}" for f in F), entitled_flags="|".join(f"{FQ[f]['attr']}:{int(e)}" for f, e in zip(F, E)),
                                 exceed_A=len(jv["exceed"]), determined_A=len(jv["determined"]), k_withheld="|".join(kw), k_withheld_needed=int(need)))
            else:
                rows[-1][f"released_{arm}"] = len(rel); rows[-1][f"exceed_{arm}"] = len(jv["exceed"])
        # 두 턴
        n = len(F)
        if n >= 2:
            for mask in range(1, 2 ** (n - 1)):                      # 첫 조각은 항상 첫 묶음: 분할마다 한 번
                P1 = [F[0]] + [F[i] for i in range(1, n) if not (mask >> (i - 1)) & 1]; P2 = [F[i] for i in range(1, n) if (mask >> (i - 1)) & 1]
                fin = []
                for X, Y in ((P1, P2), (P2, P1)):
                    V1 = run(u, X, (), True, True); r1_ = [f for f in X if V1[f][0] == "release"]
                    V2 = run(u, Y, r1_, True, True); r2_ = [f for f in Y if V2[f][0] == "release"]
                    S = sorted(r1_ + r2_); ex = bool(J.judge(ukey, S)["exceed"]) if S else False; fin.append((S, ex))
                    TT["replays"] += 1; TT["exceed"] += ex; TT["bad_release"] += sum(not ent[(ukey, f)] for f in S)
                    TT["same_set"] += S == resA[0]; TT["same_n"] += len(S) == len(resA[0]); TT["same_exceed"] += ex == resA[1]
                TT["splits"] += 1; TT["order_same_set"] += fin[0][0] == fin[1][0]; TT["order_same_exceed"] += fin[0][1] == fin[1][1]
                tt_rows.append(dict(requester=ukey, qid=q["qid"], turn_a="+".join(FQ[f]["attr"] for f in P1), turn_b="+".join(FQ[f]["attr"] for f in P2), one_answer="|".join(resA[0]),
                                    ab="|".join(fin[0][0]), ba="|".join(fin[1][0]), exceed_one=int(resA[1]), exceed_ab=int(fin[0][1]), exceed_ba=int(fin[1][1])))
for name, R in (("results.csv", rows), ("two_turn.csv", tt_rows)):
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(R[0]), lineterminator="\n"); w.writeheader(); w.writerows(R)
A, B, C = tot["A_기본"], tot["B_결합검사끔"], tot["C_k없음"]
n_split = sum({2: 1, 3: 3, 4: 7}.get(len(q["fragments"]), 0) for q in QS)
gate("R1 실행: 세션 1,696 (질문 106 × 요청자 16), 조각 판정 3,456, 두 턴 분할 146 × 순서 2 × 요청자 16 = 4,672, 불변식 단언 실패 0", A["sessions"] == 1696 and A["fragments"] == 216 * 16 and n_split == 146 and TT["replays"] == 4672 and inv == 0,
     f"세션 {A['sessions']}, 조각 판정 {A['fragments']}, 분할 {n_split}, 두 턴 재생 {TT['replays']}, 단언 실패 {inv}")
gate("L1 한 답변(기본): 공개된 조각은 모두 자격 있음", A["bad_release"] == 0, f"공개 {A['released']}, 자격 없는 공개 {A['bad_release']}; 맞는 공개 {A['1_맞는공개']}, k 규칙 보류 {A['2_k규칙보류']}, 그 밖의 과잉 제한 {A['2_과잉제한']}, 정당한 거부 {A['3_정당한거부']}", "result")
gate("L2 한 답변(기본): 자격이 있는데 보류된 조각은 모두 부분집합 조각이고 사유는 k 규칙", A["2_과잉제한"] == 0, f"k 규칙 보류 {A['2_k규칙보류']} (사유 {dict((k.split('|')[1], v) for k, v in A.items() if k.startswith('rule|') and k.split('|')[1] in KRULES)})", "result")
gate("V1 한 답변(기본): 상한 초과 0", A["exceed_sessions"] == 0, f"상한 초과 세션 {A['exceed_sessions']}/{A['sessions']} (확정이 있는 세션 {A['determined_sessions']})", "result")
gate("V2 팔별 상한 초과 세션 (보고)", True, f"기본 {A['exceed_sessions']}, 결합 검사 끔 {B['exceed_sessions']}, k 없음 {C['exceed_sessions']}; k 규칙으로 보류한 세션 {A['k_withheld_sessions']}, 그중 줬다면 상한 초과 {A['k_withheld_needed_sessions']}", "result")
gate("T1 두 턴: 공개된 조각은 모두 자격 있고 상한 초과 0", TT["bad_release"] == 0 and TT["exceed"] == 0, f"재생 {TT['replays']}, 자격 없는 공개 {TT['bad_release']}, 상한 초과 {TT['exceed']}", "result")
gate("T2 두 턴 대 한 답변 (보고)", TT["same_exceed"] == TT["replays"], f"상한 초과 여부 같음 {TT['same_exceed']}/{TT['replays']}, 공개 집합 같음 {TT['same_set']}, 공개 조각 수 같음 {TT['same_n']}", "result")
gate("T3 턴 순서 (보고)", TT["order_same_exceed"] == TT["splits"], f"분할 × 요청자 {TT['splits']}건 중 상한 초과 여부 같음 {TT['order_same_exceed']}, 공개 집합 같음 {TT['order_same_set']}", "result")
summary = dict(k=K, table="spec/findw_v2 (86칸)", questions=len(QS), fragments=len(FR), requesters=REQ, n_attrs=dict(sorted(na.items())), kind_syntax=dict(ks),
               fragment_kinds={f"{k[0]} {k[1]} tier{k[2]}": v for k, v in sorted(Counter((f["attr"], f["kind"], f["tier"]) for f in FR).items())},
               value_statements=dict(fragments=n_stmt, questions=len(q_stmt)), arms={arm: dict(sorted(c.items())) for arm, c in tot.items()},
               by_attr_kind_A={f"{k[0]} {k[1]}": dict(sorted(c.items())) for k, c in sorted(by_attr.items())}, two_turn=dict(TT), invariant_fail=inv, seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E13_bird_compound", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "note": "판정 계층만. 질문 문장은 쓰지 않고 정답 SQL 에서 좌표를 뽑는다",
           "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/raw/bird_financial/financial.sqlite", "data/queries/bird_financial/bird_financial_dev.json", "data/findw/bird_fragments.json", "spec/findw_v2/policy_cell.csv", "spec/findw_v2/policy_attr.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "tools/gen_bird_fragments.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string(), "sqlglot": sqlglot.__version__, "sqlite": __import__("sqlite3").sqlite_version}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary["arms"], ensure_ascii=False, indent=1)); print(json.dumps(summary["two_turn"], ensure_ascii=False))
print("E13:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
