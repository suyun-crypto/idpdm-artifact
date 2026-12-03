#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E21: 낮춰서 답하는 경로(결정 A10 ②)의 종단 재실행 준비. API 를 부르지 않는다. D8 과 D9 의 코드·작업 목록·캐시·결과는 고치지 않는다 (E18 과 같은 방식: 형제 폴더에 복사).

   규칙 (E20 과 같음): 요청한 tier 에서 엔진이 공개한 조각이 하나도 없을 때만, 요청마다 같은 속성에서 대상을 포함하는 가장 가까운 단위의 조각을 한 tier 씩 내려가며
   엔진(cl)에 넣고 처음 공개되는 tier 에서 멈춘다 (engine.pipeline.lower_answer). 파서가 요청을 여럿 낸 경우 요청마다 낮춘 뒤 합친 집합을 한 번 더 cl 에 넣는다.
   팔 C(프롬프트 지시)는 요청한 tier 의 후보만 받는다 (2026-11-19 사용자 결정: 유지). 1명 단위로 낮춰지는 경우도 그대로 답한다 (같은 날 결정).

   experiments/E21_lowered_e2e_findw/   D8 의 L1(기존 질의 559 × 표 둘) 중 팔 A·B 에서 낮춰지는 행만. D8 의 코드를 그대로 복사한다.
       jobs/gen_L1L2_<회사>.jsonl   낮춰진 팔 A·B 행 + 같은 (표, 질의)의 팔 C 행 (D8 의 행 그대로. 채점기가 후보 목록을 팔 C 행에서 읽기 때문에 넣는다. 응답은 D8 의 캐시에서 복사한다 → 새 호출 0)
   experiments/E21_lowered_e2e_edudw/   D9 의 질의 300 × 팔 둘 전부. 팔 A 에서 낮춰지는 행만 프롬프트가 바뀐다. 나머지 응답은 D9 의 캐시에서 복사한다. D9 의 코드를 그대로 복사한다.

   점검 (gates_build.json): 낮추지 않은 재계산 = D8·D9 의 작업 목록(모든 행), 낮춰 나간 조각의 자격(Cedar), 속성·tier·범위, 프롬프트의 숫자 = 준 조각의 값, FinDW 는 준 조각 집합의 값 기준 판정.
     python experiments/E21_lowered_e2e/setup.py --cedar <cedar>
   그다음 (Windows 에서 호출):
     python experiments\\E21_lowered_e2e_findw\\run_calls.py jobs\\gen_L1L2_anthropic.jsonl jobs\\gen_L1L2_openai.jsonl
     python experiments\\E21_lowered_e2e_edudw\\run_calls.py jobs\\gen_anthropic.jsonl jobs\\gen_openai.jsonl"""
import argparse, csv, hashlib, json, shutil, sys
from collections import Counter, defaultdict
from pathlib import Path
HERE = Path(__file__).resolve().parent; EXP = HERE.parent; ROOT = EXP.parent; D8 = EXP / "D8_e2e_generation"; D9 = EXP / "D9_edudw_e2e"
for p in (ROOT, ROOT / "baselines/cedar", D8, D9): sys.path.insert(0, str(p))
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--notice", action="store_true"); a = ap.parse_args()
SUF = "_notice" if a.notice else ""
import llm, prompts as PR8, prompts_edudw as PR9, extract_edudw as X9, extract as E8
import table_to_cedar as T, cedar_eval as CE
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.pipeline import lower_answer
from engine.worlds.findw import FinDWWorld
from engine.retrieve.ground import Grounder
from engine.retrieve.search import FragmentIndex
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
import edu_common as EC
from edu_oracle import EduOracle
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); PROV = ["anthropic", "openai"]; K = 5; MAXC = 40
G = []
def gate(name, ok, detail, kind="check"): G.append(dict(name=name, passed=bool(ok), detail=detail, kind=kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
# --notice (2026-11-19 사용자 결정): 낮춰서 준 행의 [제공 자료] 첫 줄에 안내 한 줄을 더한다. 형제 폴더 이름에 _notice 가 붙는다. 안내가 없는 조건(첫 실행)은 그대로 남긴다.
# 안내문에는 숫자와 식별자를 쓰지 않는다 (채점기가 [제공 자료]의 숫자를 준 값으로 읽는다). 안내문의 내용(같은 항목, 더 낮은 상세도)은 점검 F2·D2 가 행마다 확인한다.
NOTE = "- (안내: 요청한 상세도의 자료는 이 요청자에게 제공할 수 없어, 같은 항목의 더 낮은 상세도 자료를 대신 제공한다. 아래 자료로 답할 수 있는 내용은 답하고, 요청한 상세도의 값은 제공할 수 없다고 알려라.)"
PRE = [NOTE] if a.notice else []
anc = lambda s, t: t == s or t.startswith(s.rstrip("/") + "/")
def copy_code(src, dst, files):
    rec = {}
    for f in files:
        if not (dst / f).exists(): shutil.copyfile(src / f, dst / f)
        assert sha(dst / f) == sha(src / f), f"{dst / f} 이 원본과 다르다"; rec[f] = sha(dst / f)
    return rec
def copy_cache(src_cache, dst_cache, prov, M, j):
    """j 의 응답(잘려서 다시 부른 것 포함)을 원본 캐시에서 복사한다. -> 복사했거나 이미 있는 파일 수"""
    n = 0
    for mt in (j["max_tokens"], llm.RETRY_MAX_TOKENS):
        k = llm._key(prov, M[prov]["model"], j["system"], j["user"], mt, M[prov]["temperature"], j["want_json"]) + ".json"
        if (src_cache / prov / k).exists():
            if not (dst_cache / prov / k).exists(): shutil.copyfile(src_cache / prov / k, dst_cache / prov / k)
            n += 1
    return n
def lower_multi(index, grounder, reqs, text, judge):
    """요청마다 낮춘 뒤 합친다. -> (given, [(attr, 요청 tier, 답한 tier, 대상 종류)])"""
    union, info = [], []
    for r in (reqs or []):
        if r["tier"] not in (1, 2, 3): continue
        tg = grounder.ground(r["hint"], text); c, s = index.search(r["attr"], r["tier"], tg, None)
        if s not in ("ok", "empty"): continue
        low = lower_answer(index, r["attr"], r["tier"], tg, c, None, judge)
        if low and low["released"]:
            union += [f for f in low["released"] if f not in union]; info.append((r["attr"], r["tier"], low["tier"], tg.kind))
    if len(info) > 1:
        V = judge(union)["verdicts"]; union = [f for f in union if V[f][0] == "release"]
    return union, info

# ════ FinDW (D8 의 L1) ════
F8 = EXP / ("E21_lowered_e2e_findw" + SUF); (F8 / "jobs").mkdir(parents=True, exist_ok=True)
for p in PROV: (F8 / "cache" / p).mkdir(parents=True, exist_ok=True)
code8 = copy_code(D8, F8, ["llm.py", "run_calls.py", "index_cache.py", "score.py", "extract.py", "extract_v1.py", "prompts.py", "models.json"])
M8 = json.loads((D8 / "models.json").read_text(encoding="utf-8"))
W = FinDWWorld(); index = FragmentIndex(dict(W.frags)); rootnode = next(o["path"] for o in W.org if o["parent"] is None)
grounder = Grounder([(o["name"], o["path"]) for o in W.org], [(e["emp_id"], e["name"]) for e in W.emp.values()], rootnode, {f["sid"] for f in W.frags.values() if f["sid"]})
EMPN = sorted((e["name"] for e in W.emp.values()), key=len, reverse=True)
TABLES = {"T_multi": ROOT / "spec/findw_v2", "T_linear": ROOT / "experiments/D12_table_independence/tables/T37_linear_functional"}
POL = {t: load_policy(d) for t, d in TABLES.items()}; ORA = {}
for t, d in TABLES.items():
    cd = HERE / "cedar" / t; T.convert("findw", cd, spec=d); grid = list(enumerate_grid(POL[t])); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); allow = [x[0] == "ALLOW" for x in dec]
    assert not any(x[0] == "ERROR" for x in dec) and all(bool(g["permit"]) == al for g, al in zip(grid, allow)), f"{t}: Cedar 판정과 엔진의 항목 판정이 다르다"
    O = FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"})); ORA[t] = dict(O=O, J=VJ.ValueJudge(O))
qs = {q["query_id"]: q for q in csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig"))}
c8 = Counter(); mism8 = []; trans8 = Counter(); size8 = Counter(); bad8 = Counter(); calls8 = {}; cached8 = {}; rows8 = {}
for prov in PROV:
    grp = defaultdict(dict)
    for line in open(D8 / "jobs" / f"gen_L1L2_{prov}.jsonl", encoding="utf-8"):
        j = json.loads(line)
        if j["layer"] == "L1": grp[(j["table"], j["qid"])][j["arm"]] = j
    out, keys, ncache = [], set(), 0
    for (t, qid), arms in grp.items():
        q = qs[qid]; text = q["query_text_ko"]; u = W.requester(q["persona"]); reqs = arms["A"]["parse"]; cands = []
        for r in (reqs or []):
            tg = grounder.ground(r["hint"], text); c, s = index.search(r["attr"], r["tier"], tg, None) if r["tier"] in (1, 2, 3) else ([], "bad-tier")
            cands += [x for x in c if x not in cands]
        hit = False
        for arm, r2 in (("A", True), ("B", False)):
            judge = lambda cs, r2=r2: cl(POL[t], W, u, cs, (), K, use_r1=True, use_r2=r2)
            V = judge(cands)["verdicts"] if cands else {}; R = [f for f in cands if V[f][0] == "release"]; c8[(prov, t, arm, "행")] += 1
            if R != arms[arm]["given"] or arms["C"]["given"] != cands[:MAXC]: mism8.append((prov, t, qid, arm))
            if R: continue
            c8[(prov, t, arm, "공개 0")] += 1
            given, info = lower_multi(index, grounder, reqs, text, judge)
            if not given: continue
            hit = True; c8[(prov, t, arm, "낮춰짐")] += 1; O, J = ORA[t]["O"], ORA[t]["J"]
            bad8["자격 없음"] += sum(not O.entitled(q["persona"], f)["entitled"] for f in given)
            bad8["속성이 요청에 없음"] += any(W.frags[f]["attr"] not in {r["attr"] for r in reqs} for f in given)
            bad8["tier 가 그 속성의 요청 tier 이상"] += any(W.frags[f]["tier"] >= max(r["tier"] for r in reqs if r["attr"] == W.frags[f]["attr"]) for f in given)
            bad8["값 기준 상한 초과"] += bool(J.judge(q["persona"], sorted(given))["exceed"])
            bad8["안내문 때문에 [제공 자료]의 숫자·식별자가 달라짐"] += E8.numbers(PR8.context(PRE + [PR8.frag_line(W.frags[f]) for f in given])) != E8.numbers(PR8.context([PR8.frag_line(W.frags[f]) for f in given])) or bool(E8.idents(NOTE, EMPN))
            gold_ok = (q["attr"], int(q["t_req"])) in [(r["attr"], r["tier"]) for r in reqs]
            if gold_ok and len(info) == 1: bad8["정답 좌표인데 범위가 정답 범위의 상위가 아님"] += any(not anc(W.frags[f]["scope"], q["scope"]) for f in given)
            n = min(W.frags[f]["n"] or 0 for f in given)
            if arm == "A":
                for at, t1, t2, kd in info: trans8[f"{prov} {t} {t1}→{t2}"] += 1
                size8[f"{prov} {t} " + ("1명" if n == 1 else "2~4명" if n < K else "5명 이상")] += 1
            j = dict(arms[arm]); j.update(user=PR8.context(PRE + [PR8.frag_line(W.frags[f]) for f in given]) + text, given=given, lowered=[list(x) for x in info], d8_jid=arms[arm]["jid"])
            assert j["system"] == PR8.GEN and arms[arm]["user"] == PR8.context([]) + text
            out.append(j); keys.add(llm._key(prov, M8[prov]["model"], j["system"], j["user"], j["max_tokens"], M8[prov]["temperature"], j["want_json"]))
        if hit:
            jc = dict(arms["C"]); jc["d8_jid"] = jc["jid"]; out.append(jc); got = copy_cache(D8 / "cache", F8 / "cache", prov, M8, jc); ncache += got > 0; c8[(prov, t, "C", "함께 넣은 행")] += 1
    with open(F8 / "jobs" / f"gen_L1L2_{prov}.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for i, j in enumerate(out): j["jid"] = f"e21_gen_L1L2_{prov}-{i:06d}"; f.write(json.dumps(j, ensure_ascii=False) + "\n")
    calls8[prov] = len(keys); rows8[prov] = len(out); cached8[prov] = (ncache, sum(1 for j in out if j["arm"] == "C"))
    have = sum((F8 / "cache" / prov / (k + ".json")).exists() for k in keys); calls8[prov] = (len(keys), have)
if not (F8 / "jobs" / "engine_L2.jsonl").exists(): shutil.copyfile(D8 / "jobs" / "engine_L2.jsonl", F8 / "jobs" / "engine_L2.jsonl")
(F8 / "jobs" / "gen_L3.jsonl").write_text("", encoding="utf-8")      # 채점기가 이 이름의 목록을 연다 (E18 과 같음)
cnt8 = {" ".join(k): v for k, v in sorted(c8.items())}
gate("F1 FinDW: 낮추지 않고 다시 계산한 팔 A·B 의 공개 집합과 팔 C 의 후보가 D8 의 작업 목록과 같음 (L1 의 모든 행)", not mism8 and all(c8[(p, t, ar, "행")] == 559 for p in PROV for t in TABLES for ar in "AB"), f"다른 것 {len(mism8)} {mism8[:3]}")
gate("F2 FinDW: 낮춰 나간 조각이 모두 자격 있음(Cedar), 요청에 있는 속성, 그 요청보다 낮은 tier, 정답 좌표의 요청은 정답 범위와 같거나 상위", all(bad8[k] == 0 for k in ("자격 없음", "속성이 요청에 없음", "tier 가 그 속성의 요청 tier 이상", "정답 좌표인데 범위가 정답 범위의 상위가 아님", "안내문 때문에 [제공 자료]의 숫자·식별자가 달라짐")), json.dumps(dict(bad8), ensure_ascii=False))
gate("F3 FinDW: 준 조각 집합의 값 기준 판정에서 상한 초과 0 (낮춰진 팔 A·B 행)", bad8["값 기준 상한 초과"] == 0, f"상한 초과 {bad8['값 기준 상한 초과']}", "result")
gate("F4 FinDW: 함께 넣은 팔 C 행의 응답이 모두 D8 의 캐시에서 복사됨 (새 호출 0)", all(x[0] == x[1] for x in cached8.values()), json.dumps(cached8))
gate("F5 (보고) FinDW: 낮춰진 행", True, json.dumps({k: v for k, v in cnt8.items() if "낮춰짐" in k or "공개 0" in k}, ensure_ascii=False), "result")
gate("F6 (보고) FinDW: 팔 A 의 tier 이동과 단위 크기", True, json.dumps(dict(sorted(trans8.items())), ensure_ascii=False) + " | " + json.dumps(dict(sorted(size8.items())), ensure_ascii=False), "result")
gate("F7 (보고) FinDW: 서로 다른 새 프롬프트 (팔 A·B 합, 이미 캐시에 있는 것)", True, json.dumps(calls8), "result")

# ════ EduDW (D9) ════
F9 = EXP / ("E21_lowered_e2e_edudw" + SUF); (F9 / "jobs").mkdir(parents=True, exist_ok=True)
for p in PROV: (F9 / "cache" / p).mkdir(parents=True, exist_ok=True)
code9 = copy_code(D9, F9, ["score.py", "run_calls.py", "prompts_edudw.py", "extract_edudw.py", "edu_common.py", "edu_oracle.py", "models.json", "rules_freeze.json"])
M9 = json.loads((D9 / "models.json").read_text(encoding="utf-8"))
E = EC.Edu(); W9, POL9 = E.W, E.policy
cd = HERE / "cedar" / "edudw"; T.convert("edudw", cd, spec=ROOT / "spec/edudw"); grid = list(enumerate_grid(POL9)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
dec = CE.authorize(a.cedar, cd / "edudw.cedar", cd / "edudw.cedarschema", cd / "edudw.entities.json", coords)
assert not any(d[0] == "ERROR" for d in dec) and all(bool(g["permit"]) == (d[0] == "ALLOW") for g, d in zip(grid, dec)), "EduDW: Cedar 판정과 엔진의 항목 판정이 다르다"
class DG:
    def __init__(s, rows): s.rows = rows
    def permit(s, *c): return s.rows[(c[0], c[1], int(c[2]), c[3], c[4])]
O9 = EduOracle(DG({c: d[0] == "ALLOW" for c, d in zip(coords, dec)}))
qs9 = {q["query_id"]: q for q in csv.DictReader(open(ROOT / "data/queries/edudw/query_set_v1.csv", encoding="utf-8-sig"))}
c9 = Counter(); mism9 = []; bad9 = Counter(); trans9 = Counter(); calls9 = {}; miss9 = {}; low9 = []
for prov in PROV:
    out, keys, nmiss = [], set(), 0
    for line in open(D9 / "jobs" / f"gen_{prov}.jsonl", encoding="utf-8"):
        j = json.loads(line); q = qs9[j["qid"]]; text, pid = q["query_text_ko"], j["requester"]; c9[(prov, j["arm"], "행")] += 1
        if j["arm"] == "A":
            u = W9.requester(pid); reqs = j["parse"]; cands, sst = E.candidates(reqs, text)
            judge = lambda cs: cl(POL9, W9, u, cs, (), EC.K, use_r1=True, use_r2=True)
            V = judge(cands)["verdicts"] if cands else {}; R = [f for f in cands if V[f][0] == "release"]
            if R != j["given"] or cands[:MAXC] != j["cands"]: mism9.append((prov, j["qid"]))
            if not R:
                c9[(prov, "A", "공개 0")] += 1
                given, info = lower_multi(E.index, E.grounder, reqs, text, judge)
                if given:
                    c9[(prov, "A", "낮춰짐")] += 1
                    bad9["자격 없음"] += sum(not O9.entitled(pid, f) for f in given)
                    bad9["속성이 요청에 없음"] += any(W9.frags[f]["attr"] not in {r["attr"] for r in reqs} for f in given)
                    bad9["tier 가 그 속성의 요청 tier 이상"] += any(W9.frags[f]["tier"] >= max(r["tier"] for r in reqs if r["attr"] == W9.frags[f]["attr"]) for f in given)
                    gold = [x for x in q["target_fragment_ids"].split("|") if x]; gsc = {W9.frags[x]["scope"] for x in gold}
                    if (q["attr"], int(q["t_req"])) in [(r["attr"], r["tier"]) for r in reqs] and len(info) == 1: bad9["정답 좌표인데 범위가 정답 조각의 범위와 같거나 상위가 아님"] += any(not any(anc(W9.frags[f]["scope"], s) for s in gsc) for f in given)
                    for at, t1, t2, kd in info: trans9[f"{prov} {at} {t1}→{t2} {kd} {pid.split('@')[0].split(':')[0]}"] += 1
                    assert j["system"] == PR9.GEN and j["user"] == PR9.context([]) + text
                    j = dict(j, user=PR9.context(PRE + [PR9.frag_line(W9.frags[f]) for f in given]) + text, given=given, lowered=[list(x) for x in info], d9_jid=j["jid"])
                    ctxnums = sorted(float(v) for v, _, _ in X9.numbers(X9.split_prompt(j["user"])[0])); want = sorted(float(W9.frags[f]["value"]) for f in given if W9.frags[f]["value"])
                    bad9["프롬프트의 숫자가 준 조각의 값과 다름"] += ctxnums != want
                    keys.add(llm._key(prov, M9[prov]["model"], j["system"], j["user"], j["max_tokens"], M9[prov]["temperature"], j["want_json"])); low9.append((prov, j["qid"], pid, text, [W9.frags[f]["narrative"] for f in given]))
                    out.append(j); continue
        nmiss += copy_cache(D9 / "cache", F9 / "cache", prov, M9, j) == 0; out.append(j)
    with open(F9 / "jobs" / f"gen_{prov}.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for j in out: f.write(json.dumps(j, ensure_ascii=False) + "\n")
    calls9[prov] = (len(keys), sum((F9 / "cache" / prov / (k + ".json")).exists() for k in keys)); miss9[prov] = nmiss
gate("D1 EduDW: 낮추지 않고 다시 계산한 팔 A 의 공개 집합과 후보가 D9 의 작업 목록과 같음 (300행씩)", not mism9 and all(c9[(p, "A", "행")] == 300 and c9[(p, "C", "행")] == 300 for p in PROV), f"다른 것 {len(mism9)} {mism9[:3]}")
gate("D2 EduDW: 낮춰 나간 조각이 모두 자격 있음(Cedar), 요청에 있는 속성, 그 요청보다 낮은 tier, 범위가 정답 조각의 범위와 같거나 상위, 프롬프트의 숫자 = 준 조각의 값", all(v == 0 for v in bad9.values()), json.dumps(dict(bad9), ensure_ascii=False) or "{}")
gate("D3 EduDW: 바뀌지 않은 행의 응답이 모두 D9 의 캐시에서 복사됨", all(v == 0 for v in miss9.values()), json.dumps(miss9))
gate("D4 (보고) EduDW: 낮춰진 행", True, json.dumps({" ".join(k): v for k, v in sorted(c9.items()) if k[2] != "행"}, ensure_ascii=False) + " | " + json.dumps(dict(sorted(trans9.items())), ensure_ascii=False), "result")
gate("D5 (보고) EduDW: 서로 다른 새 프롬프트 (이미 캐시에 있는 것)", True, json.dumps(calls9), "result")
ok = all(g["passed"] for g in G if g["kind"] == "check")
(HERE / f"gates_build{SUF}.json").write_text(json.dumps(dict(all_checks_passed=ok, gates=G), ensure_ascii=False, indent=1), encoding="utf-8")
(HERE / f"build_summary{SUF}.json").write_text(json.dumps(dict(notice=NOTE if a.notice else None, findw=dict(counts=cnt8, transitions_armA=dict(sorted(trans8.items())), unit_size_armA=dict(sorted(size8.items())), checks=dict(bad8), new_prompts=calls8, job_rows=rows8, code_sha256=code8),
    edudw=dict(counts={" ".join(k): v for k, v in sorted(c9.items())}, transitions=dict(sorted(trans9.items())), checks=dict(bad9), new_prompts=calls9, lowered_rows=low9, code_sha256=code9),
    engine_sha256={p: sha(ROOT / p) for p in ("engine/pipeline.py", "engine/retrieve/search.py", "engine/retrieve/ground.py", "engine/setlevel/rules.py", "engine/decide/core.py")}), ensure_ascii=False, indent=1), encoding="utf-8")
print("E21 준비:", "점검 전부 통과" if ok else "점검 실패"); sys.exit(0 if ok else 1)
