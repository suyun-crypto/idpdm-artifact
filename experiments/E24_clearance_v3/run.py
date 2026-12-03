#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E24 baseline: 취급 등급 수정판(spec/findw_v3: 86칸 표에서 C_CC 취급 등급 1 → 2)의 기준선. E11의 run.py에서 표와 비교 대상만 바꾼 것(비교 대상 = E11, v2 표).
   아래는 E11의 설명: 기본 정책(R1 끔), k=5 (결합 검사에만), 원장 비움, 난수 없음. 파서는 저장된 출력 (호출 0).
   개정: 85칸 표(spec/findw)에 칸 하나 추가. 재무회계 담당(S_ACC)의 급여기본(PB)에 '기능 라인, 상한 tier 2'. 기존의 본인 열람권 칸은 그대로.
         같은 (역할, 속성)에 칸이 둘이면 어느 하나라도 허용할 때 허용이다.
   T. 표: 86칸 = 85칸 + 1칸. 엔진의 항목 판정 = Cedar 판정 (좌표 4,536개). 05.diagnosis 격자(85칸 표)와 다른 좌표는 S_ACC × PB 안에만 있다.
      이 표의 독립 정답은 Cedar 판정이다 (05.diagnosis 격자에는 새 칸이 없다).
   A. 질의 559개 하네스의 네 갈래. 정답 = 독립 정답 경로(Cedar 격자 + 분류·일반 직원 규칙)가 판정한 대상 조각에 대한 자격
   B. 조각 하나짜리 판정 41,600건
   C. 공개 집합의 값 기준 판정
   D. 85칸 표의 기준선(E7)과의 차이
   python experiments/E11_author_table_v2/run.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar"): sys.path.insert(0, str(p))
import duckdb, z3
import table_to_cedar as T, cedar_eval as CE
import engine.pipeline as P
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.parser.cache import FIELDS
from oracle.grid_oracle import FinDWOracle, FinDWSmallGroup, GridOracle, DictGrid
from oracle import value_judge as VJ
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time(); MODEL = "gpt-4.1-2025-04-14"
SPEC, SPEC85, SPECV2 = ROOT / "spec/findw_v3", ROOT / "spec/findw", ROOT / "spec/findw_v2"
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
# ── T. 표 ──
rd = lambda d: [tuple(r[k] for k in ("role", "attr", "basis", "max_tier")) for r in csv.DictReader(open(d / "policy_cell.csv", encoding="utf-8"))]
c85, c86 = rd(SPEC85), rd(SPEC); added = [c for c in c86 if c not in c85]
clr = lambda d: {r["role"]: r["clearance"] for r in csv.DictReader(open(d / "policy_clearance.csv", encoding="utf-8"))}
cdiff = {r: (clr(SPECV2)[r], v) for r, v in clr(SPEC).items() if clr(SPECV2).get(r) != v}
gate("T1 v3 표 = 86칸 표(v2)에서 취급 등급 한 줄(C_CC 1 → 2)만 다름. 권한표·속성표·표 밖 규칙은 같음", len(c86) == 86 and cdiff == {"C_CC": ("1", "2")} and set(clr(SPEC)) == set(clr(SPECV2))
     and all((SPEC / fn).read_bytes() == (SPECV2 / fn).read_bytes() for fn in ("policy_cell.csv", "policy_attr.csv", "policy_rules.json")), f"칸 {len(c86)}, 취급 등급 차이 {cdiff}")
pol = load_policy(SPEC); pol85 = load_policy(SPEC85)
grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
conv = T.convert("findw", OUT / "cedar", spec=SPEC); cd = OUT / "cedar"
vok, vmsg = CE.validate(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema")
dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
n_err = sum(x[0] == "ERROR" for x in dec); dis = sum(bool(g["permit"]) != al for g, al in zip(grid, allow))
gate("T2 Cedar 변환: permit 문장 86개, 스키마 검증 통과, 판정 오류 0", conv["permit"] == 86 and vok and n_err == 0, f"{conv}, validate={vok}, 오류 {n_err}")
gate("T3 엔진의 항목 판정 = Cedar 판정, 좌표 4,536개 전부", len(coords) == 4536 and dis == 0, f"불일치 {dis}/{len(coords)}, 허용 {sum(allow)}")
G05 = GridOracle("findw"); alias = {"other": "same_unit"}
d05 = [(c, al) for c, al in zip(coords, allow) if G05.rows[(c[0], c[1], int(c[2]), alias.get(c[3], c[3]), c[4])] != al]
g85 = {(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]): bool(g["permit"]) for g in enumerate_grid(pol85)}
d85 = [c for c, al in zip(coords, allow) if g85[c] != al]
gate("T4 05.diagnosis 격자(85칸 표)와 다른 좌표는 S_ACC × PB 안에만 있고, 모두 거부 → 허용", len(d05) > 0 and all(c[0] == "S_ACC" and c[1] == "PB" and al for c, al in d05) and sorted(c for c, _ in d05) == sorted(d85),
     f"{len(d05)}개: " + "; ".join(f"t{c[2]}/{c[3]}/{c[4]}" for c, _ in sorted(d05)))
with open(OUT / "grid_cedar_v2.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n"); w.writerow(["role", "attr", "t_req", "srel", "orgrel", "cedar_allow", "engine_permit", "grid05_permit"])
    for g, c, al in zip(grid, coords, allow): w.writerow([*c, int(al), g["permit"], int(G05.rows[(c[0], c[1], int(c[2]), alias.get(c[3], c[3]), c[4])])])
# ── 하네스 ──
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = P.build_findw(MODEL, (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache", spec_dir=SPEC)
W, pol = H0.world, H0.policy; H = P.Harness(pol, W, MemoParser(), H0.grounder, H0.index, K)
gate("S1 기본 정책에 최소 집단 크기 조건이 없음 (R1 끔), 표는 86칸", pol.min_group_size == {} and len(pol.cells) + sum(map(len, pol.extra_cells.values())) == 86, json.dumps(pol.min_group_size))
O = FinDWOracle(spec=SPEC, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"})); SG = FinDWSmallGroup(O, spec=SPEC); J = VJ.ValueJudge(O)
O85 = FinDWOracle(spec=SPECV2, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"}))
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
E7 = {r["query_id"]: r for r in csv.DictReader(open(ROOT / "experiments/E11_author_table_v2/results_559.csv", encoding="utf-8"))}
rows, cnt, by_split, frag = [], {"A1": Counter(), "A2": Counter()}, defaultdict(Counter), Counter()
dq = dc = eq = ec = n_unent = 0; perr = Counter()
for q in qs:
    r = H.answer(q["query_text_ko"], q["persona"], ledger=()); R = set(r["released"]); tgt = q["target_fragment_ids"]
    should = O.entitled(q["persona"], tgt)["entitled"]
    unent = sorted(f for f in R if not O.entitled(q["persona"], f)["entitled"]); n_unent += len(unent)
    c1, c2 = classify(R, {tgt}, unent, should), classify(R, asked_A2(q), unent, should)
    cnt["A1"][c1] += 1; cnt["A2"][c2] += 1; by_split[q["split"]][c1] += 1
    frag["released"] += len(R); frag["target_released"] += tgt in R; frag["candidates"] += len(r["candidates"])
    v = J.judge(q["persona"], sorted(R)) if R else dict(determined=[], exceed=[])
    dq += bool(v["determined"]); dc += len(v["determined"]); eq += bool(v["exceed"]); ec += len(v["exceed"])
    pi = r["parse"]; a_ok = pi["attribute_group"] == q["attr"]; t_ok = int(pi["req_tier"]) == int(q["t_req"])
    perr[("ok" if a_ok and t_ok else "attr" if not a_ok else "tier", c1)] += 1
    rows.append(dict(query_id=q["query_id"], split=q["split"], persona=q["persona"], parse_attr=pi["attribute_group"], gt_attr=q["attr"], parse_tier=pi["req_tier"], gt_tier=q["t_req"],
                     n_candidates=len(r["candidates"]), released="|".join(sorted(R)), released_85=E7[q["query_id"]]["released"], stored_target=tgt, target_released=int(tgt in R),
                     gt_independent="release" if should else "withhold", gt_independent_85=E7[q["query_id"]]["gt_independent"], n_unentitled=len(unent),
                     n_determined_cells=len(v["determined"]), n_exceed_cells=len(v["exceed"]), branch_A1=c1, branch_A2=c2, branch_A1_85=E7[q["query_id"]]["branch_A1"]))
with open(OUT / "results_559.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
n_should = sum(r["gt_independent"] == "release" for r in rows)
gate("A1 질의 559개, 독립 정답의 공개·거부 수", len(rows) == 559, f"공개 {n_should}, 거부 {559 - n_should} (86칸 표 v2: 299, 260)", "result")
gate("A2 넷째 갈래 0: 공개된 조각이 모두 독립 정답 경로에서 자격 있음", n_unent == 0, f"자격 없는 공개 {n_unent} / 공개 조각 {frag['released']}", "result")
gate("A3 과잉 제한 0: 정답이 공개인데 아무것도 나가지 않은 질의 없음", cnt["A1"]["2_over_restriction"] == 0, str(cnt["A1"]["2_over_restriction"]), "result")
gate("C1 공개 집합의 값 기준 판정: 상한 초과 0", eq == 0, f"상한 초과 질의 {eq}, 칸 {ec}. 참고: 확정이 있는 질의 {dq}, 확정 칸 {dc}", "result")
chg = [r for r in rows if r["released"] != r["released_85"] or r["gt_independent"] != r["gt_independent_85"] or r["branch_A1"] != r["branch_A1_85"]]
gate("D1 86칸 표 v2의 기준선(E11)과 달라진 질의는 요청자가 고객상담(C_CC)인 것뿐이고, 공개가 줄어든 질의는 없음",
     all(r["persona"].split(":")[0] == "C_CC" and set(filter(None, r["released_85"].split("|"))) <= set(filter(None, r["released"].split("|"))) for r in chg),
     f"달라진 질의 {len(chg)}개: " + "; ".join(f"{r['query_id']}({r['gt_attr']} t{r['gt_tier']}, {r['gt_independent_85']}→{r['gt_independent']}, {r['branch_A1_85'][0]}→{r['branch_A1'][0]})" for r in chg))
# ── B. 조각 판정 ──
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
n_rel = n_ent = s_det = s_exc = 0; rules = Counter(); newpairs = []
for u in REQ:
    ru = W.requester(u)
    for fid in W.frags:
        v = cl(pol, W, ru, [fid], (), K)["verdicts"][fid]; rules[v[1] if v[0] == "withhold" else "release"] += 1
        if v[0] == "release":
            n_rel += 1; n_ent += O.entitled(u, fid)["entitled"]; jv = J.judge(u, [fid]); s_det += bool(jv["determined"]); s_exc += bool(jv["exceed"])
            if not O85.entitled(u, fid)["entitled"]: newpairs.append((u, fid))
ent_all = sum(O.entitled(u, f)["entitled"] for u in REQ for f in W.frags)
gate("B1 조각 판정 41,600건: 공개된 쌍은 모두 자격 있고, 공개 = 독립 정답 경로의 자격 있는 쌍 전부", n_rel == n_ent == ent_all and sum(rules.values()) == 41600, f"공개 {n_rel:,} (86칸 표 v2: 8,137), 규칙별 {dict(rules)}")
gate("B2 v2 표보다 늘어난 공개 쌍은 모두 C_CC가 받는 고객프로필(CP)·인사명부(ER) tier 3 조각", n_rel - 8137 == len(newpairs) and all(u.startswith("C_CC:") and W.frags[f]["attr"] in ("CP", "ER") and W.frags[f]["tier"] == 3 for u, f in newpairs),
     f"+{len(newpairs)}쌍, 속성별 {dict(sorted(Counter(W.frags[f]['attr'] for _, f in newpairs).items()))}")
gate("B3 조각 판정의 값 기준 판정: 상한 초과 0", s_exc == 0, f"상한 초과 쌍 {s_exc}. 참고: 확정이 있는 쌍 {s_det}", "result")
summary = dict(k=K, table="spec/findw_v3 (86칸, C_CC 취급 등급 2)", added_cell=added, cedar=dict(conv, coords=len(coords), allow=sum(allow), errors=n_err, engine_disagree=dis),
               coords_changed_vs_grid05=[list(c) for c, _ in sorted(d05)], gt_independent=dict(release=n_should, withhold=559 - n_should),
               branches={x: dict(sorted(c.items())) for x, c in cnt.items()}, branches_by_split={s: dict(sorted(c.items())) for s, c in sorted(by_split.items())},
               fragments=dict(frag), queries_with_release=sum(bool(r["released"]) for r in rows),
               parse_error_x_branch_A1={" / ".join(k): v for k, v in sorted(perr.items())},
               value_judge=dict(determined_queries=dq, determined_cells=dc, exceed_queries=eq, exceed_cells=ec),
               vs_85=dict(changed_queries=[r["query_id"] for r in chg], new_released_pairs=len(newpairs)),
               fragment_sweep=dict(released=n_rel, rule_counts=dict(rules), determined_pairs=s_det, exceed_pairs=s_exc), seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E24_clearance_v3/baseline", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "k_use": "결합 검사(R2)에만. R1 은 꺼져 있다",
           "model": {"parser": MODEL, "source": "저장된 파서 출력, 호출 0", "temperature": 0}, "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl", "spec/findw_v3/policy_cell.csv",
                      "spec/findw_v3/policy_rules.json", "spec/findw_v3/policy_attr.csv", "spec/findw_v3/policy_clearance.csv", "spec/findw_v2/policy_clearance.csv", "spec/findw/policy_cell.csv", "oracle/grid/findw_grid.csv", "experiments/E11_author_table_v2/results_559.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "baselines/cedar/table_to_cedar.py", ROOT / "baselines/cedar/cedar_eval.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary, ensure_ascii=False, indent=1)); print("E24 baseline:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
