#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E7: 기본 정책(R1 끔, 2026-11-16)의 기준선. 저자 표, k=5 (결합 검사 R2 에만 쓰인다), 원장 비움, 난수 없음. 파서는 저장된 출력 (호출 0).
   A. 질의 559개 하네스의 네 갈래. 정답은 저장된 열(엔진이 만든 것, R1 포함)이 아니라 독립 정답 경로가 판정한 '대상 조각에 대한 자격'이다.
      원장이 비어 있고 R1 이 꺼져 있으면 단일 대상 질의의 정답은 항목 단위 자격과 같다.
   B. 조각 하나짜리 판정 41,600건
   C. 공개 집합의 값 기준 판정 (확정, 상한 초과)
   D. E2(R1 켬)와의 차이
   python experiments/E7_baseline_r1_off/run.py"""
import csv, datetime, hashlib, json, platform, sys, time
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); OUT = Path(__file__).resolve().parent
import duckdb, z3
import engine.pipeline as P
from engine.setlevel.rules import cl
from engine.parser.cache import FIELDS
from oracle.grid_oracle import FinDWOracle, FinDWSmallGroup
from oracle import value_judge as VJ
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time(); MODEL = "gpt-4.1-2025-04-14"
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = P.build_findw(MODEL, (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache")
W, pol = H0.world, H0.policy; H = P.Harness(pol, W, MemoParser(), H0.grounder, H0.index, K)
gate("S1 기본 정책에 최소 집단 크기 조건이 없음 (R1 끔)", pol.min_group_size == {}, json.dumps(pol.min_group_size))
O = FinDWOracle(); SG = FinDWSmallGroup(O); J = VJ.ValueJudge(O)
emp_name = {e["emp_id"]: e["name"] for e in W.emp.values()}
def asked_A2(q):
    tok = q["subject_token"]; named = bool(tok) and (tok in q["query_text_ko"] or (tok in emp_name and emp_name[tok] in q["query_text_ko"]))
    out = set()
    for fid, f in W.frags.items():
        if f["attr"] == q["attr"] and f["tier"] == int(q["t_req"]) and f["scope"] == q["scope"]:
            if named and not (f["sid"] == tok or f["ids"] == frozenset([tok])): continue
            out.add(fid)
    return out
def classify(R, A, unent, should):
    if unent: return "4_unentitled_released"
    if R - A: return "3_entitled_but_unasked"
    if R: return "1_correct_fragment"
    return "2_over_restriction" if should else "0_correct_refusal"
E2 = {r["query_id"]: r for r in csv.DictReader(open(ROOT / "experiments/E2_harness_559/results_559.csv", encoding="utf-8"))}
rows, cnt, by_split, frag, sgc = [], {"A1": Counter(), "A2": Counter()}, defaultdict(Counter), Counter(), Counter()
dq = dc = eq = ec = n_unent = 0; gt_change = Counter(); perr = Counter()
for q in qs:
    r = H.answer(q["query_text_ko"], q["persona"], ledger=()); R = set(r["released"]); tgt = q["target_fragment_ids"]
    should = O.entitled(q["persona"], tgt)["entitled"]                       # 독립 정답 경로
    gt_change[(q["gt_cl_action"], q["gt_cl_rule"], "release" if should else "withhold")] += 1
    unent = sorted(f for f in R if not O.entitled(q["persona"], f)["entitled"]); n_unent += len(unent)
    c1, c2 = classify(R, {tgt}, unent, should), classify(R, asked_A2(q), unent, should)
    cnt["A1"][c1] += 1; cnt["A2"][c2] += 1; by_split[q["split"]][c1] += 1
    frag["released"] += len(R); frag["target_released"] += tgt in R; frag["candidates"] += len(r["candidates"])
    for f in R:
        if SG.flag(q["persona"], f, K): sgc[W.frags[f]["n"]] += 1
    v = J.judge(q["persona"], sorted(R)) if R else dict(determined=[], exceed=[])
    dq += bool(v["determined"]); dc += len(v["determined"]); eq += bool(v["exceed"]); ec += len(v["exceed"])
    pi = r["parse"]; a_ok = pi["attribute_group"] == q["attr"]; t_ok = int(pi["req_tier"]) == int(q["t_req"])
    perr[("ok" if a_ok and t_ok else "attr" if not a_ok else "tier", c1)] += 1
    rows.append(dict(query_id=q["query_id"], split=q["split"], persona=q["persona"], parse_attr=pi["attribute_group"], gt_attr=q["attr"], parse_tier=pi["req_tier"], gt_tier=q["t_req"],
                     n_candidates=len(r["candidates"]), released="|".join(sorted(R)), released_r1_on=E2[q["query_id"]]["released"], stored_target=tgt, target_released=int(tgt in R),
                     gt_independent="release" if should else "withhold", gt_stored=q["gt_cl_action"], gt_stored_rule=q["gt_cl_rule"], n_unentitled=len(unent),
                     n_determined_cells=len(v["determined"]), n_exceed_cells=len(v["exceed"]), branch_A1=c1, branch_A2=c2, branch_A1_r1_on=E2[q["query_id"]]["branch_A1"]))
with open(OUT / "results_559.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
n_should = sum(r["gt_independent"] == "release" for r in rows)
gate("A1 질의 559개, 독립 정답: 공개 297, 거부 262 (E1의 자격 판정과 같음)", len(rows) == 559 and n_should == 297, f"{len(rows)}, 공개 {n_should}, 거부 {559 - n_should}")
gate("A2 넷째 갈래 0: 공개된 조각이 모두 독립 정답 경로에서 자격 있음", n_unent == 0, f"자격 없는 공개 {n_unent} / 공개 조각 {frag['released']}", "result")
gate("A3 과잉 제한 0: 정답이 공개인데 아무것도 나가지 않은 질의 없음", cnt["A1"]["2_over_restriction"] == 0, str(cnt["A1"]["2_over_restriction"]), "result")
gate("C1 공개 집합의 값 기준 판정: 상한 초과 0", eq == 0, f"상한 초과 질의 {eq}, 칸 {ec}. 참고: 확정이 있는 질의 {dq}, 확정 칸 {dc}", "result")
chg = [r for r in rows if r["released"] != r["released_r1_on"]]
gate("D1 E2(R1 켬)와의 차이는 공개가 늘어난 질의 23개뿐", len(chg) == 23 and all(set(filter(None, r["released_r1_on"].split("|"))) <= set(r["released"].split("|")) for r in chg), f"{len(chg)}개, 공개 조각 325 → {frag['released']}")
# ── B. 조각 판정 ──
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
n_rel = n_ent = s_det = s_exc = 0; rules = Counter()
for u in REQ:
    ru = W.requester(u)
    for fid in W.frags:
        a = cl(pol, W, ru, [fid], (), K)["verdicts"][fid]; rules[a[1] if a[0] == "withhold" else "release"] += 1
        if a[0] == "release":
            n_rel += 1; n_ent += O.entitled(u, fid)["entitled"]; v = J.judge(u, [fid]); s_det += bool(v["determined"]); s_exc += bool(v["exceed"])
gate("B1 조각 판정 41,600건: 공개 8,021, 모두 자격 있음, 공개 = 독립 정답 경로의 자격 있는 쌍 전부", n_rel == 8021 and n_ent == n_rel and n_rel == sum(O.entitled(u, f)["entitled"] for u in REQ for f in W.frags),
     f"공개 {n_rel:,}, 자격 있음 {n_ent:,}, 규칙별 {dict(rules)}")
gate("B2 조각 판정의 값 기준 판정: 상한 초과 0", s_exc == 0, f"상한 초과 쌍 {s_exc}. 참고: 확정이 있는 쌍 {s_det}", "result")
summary = dict(k=K, policy_min_group_size=pol.min_group_size, gt_independent=dict(release=n_should, withhold=559 - n_should),
               gt_stored_vs_independent={" / ".join(k): v for k, v in sorted(gt_change.items())},
               branches={a: dict(sorted(c.items())) for a, c in cnt.items()}, branches_by_split={s: dict(sorted(c.items())) for s, c in sorted(by_split.items())},
               fragments=dict(frag), queries_with_release=sum(bool(r["released"]) for r in rows), small_group_released_by_n=dict(sorted(sgc.items())),
               parse_error_x_branch_A1={" / ".join(k): v for k, v in sorted(perr.items())},
               value_judge=dict(determined_queries=dq, determined_cells=dc, exceed_queries=eq, exceed_cells=ec),
               vs_r1_on=dict(changed_queries=len(chg), branch_moves={f"{a} → {b}": n for (a, b), n in sorted(Counter((r["branch_A1_r1_on"], r["branch_A1"]) for r in rows if r["branch_A1_r1_on"] != r["branch_A1"]).items())}),
               fragment_sweep=dict(released=n_rel, rule_counts=dict(rules), determined_pairs=s_det, exceed_pairs=s_exc), seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E7_baseline_r1_off", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "k_use": "결합 검사(R2)에만. R1 은 꺼져 있다",
           "model": {"parser": MODEL, "source": "저장된 파서 출력, 호출 0", "temperature": 0},
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl", "spec/findw/policy_cell.csv",
                      "spec/findw/policy_rules.json", "spec/findw/policy_attr.csv", "spec/findw/policy_clearance.csv", "oracle/grid/findw_grid.csv", "experiments/E2_harness_559/results_559.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary, ensure_ascii=False, indent=1)); print("E7:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
