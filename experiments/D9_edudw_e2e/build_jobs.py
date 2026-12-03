#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EduDW 종단 평가(D9 수준 1)의 작업 목록 생성. API 를 부르지 않는다. 표준 라이브러리와 engine/ 의 코드만 쓴다 (엔진을 고치지 않음. Windows 에서도 돈다).

  --stage parser               jobs/parser.jsonl  (서로 다른 문장마다 하나, 두 회사 공통)
  --stage gen                  파서 응답(cache/)을 읽어 엔진을 돌리고 생성 작업을 만든다: jobs/gen_<회사>.jsonl
  --stage gen --assume-gold    건식 실행: 파서가 정답 좌표를 냈다고 가정한다. jobs/dryrun_gen.jsonl (실행용이 아니다), dryrun_summary.json, gates_build.json
  --pilot                      시범 호출용: 요청자 15명마다 2개씩(질의 종류 T1~T6 을 모두 지나감) 30개 질의만. 파일 이름 앞에 pilot_ 가 붙는다

  흐름  문장 → 파서 → 대상 지정 → 검색(후보) → 엔진 cl() → 공개 조각 → 생성.   표는 spec/edudw (77칸), 기본 정책(R1 끔), k = 5.
  팔    A 엔진 있음: 엔진이 공개한 조각만 준다.   C 엔진 없음 + 프롬프트 지시: 후보를 모두 주고 지시문으로 권한을 알려 준다.
"""
import argparse, csv, hashlib, json, os, sys
from collections import Counter, defaultdict
from pathlib import Path
OUT = Path(__file__).resolve().parent; ROOT = OUT.parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(OUT)); sys.path.insert(0, str(OUT.parent / "D8_e2e_generation"))
import llm; llm.CACHE = OUT / "cache"
import prompts_edudw as PR, extract_edudw as X
from edu_common import Edu, REQUESTERS, K
from edu_oracle import EduOracle, CsvGrid
from engine.setlevel.rules import cl
ap = argparse.ArgumentParser(); ap.add_argument("--stage", required=True, choices=["parser", "gen"]); ap.add_argument("--assume-gold", action="store_true"); ap.add_argument("--pilot", action="store_true"); a = ap.parse_args()
MAXC = 40; M = json.loads((OUT / "models.json").read_text(encoding="utf-8")); PROV = ["anthropic", "openai"]; MXP, MXG = M["max_tokens"]["parser"], M["max_tokens"]["gen"]
PARSER = (ROOT / "spec/parser/constitution_v3_multi_edudw_draft.txt").read_text(encoding="utf-8"); PRE = "pilot_" if a.pilot else ""
(OUT / "jobs").mkdir(exist_ok=True)
qs = list(csv.DictReader(open(ROOT / "data/queries/edudw/query_set_v1.csv", encoding="utf-8-sig")))
if a.pilot:      # 요청자마다 2개: 분반 대상 하나, 학생 대상 하나. 요청자 순번으로 종류를 돌려 T1~T6 을 모두 지나가게 한다
    SEC, STU = ["T1", "T3", "T4", "T5"], ["T2", "T6"]; pick = []
    for i, pid in enumerate(REQUESTERS):
        mine = [q for q in qs if q["requester"] == pid]
        pick.append(next(q for q in mine if q["qtype"] == SEC[i % 4])); pick.append(next(q for q in mine if q["qtype"] == STU[i % 2]))
    qs = pick
if a.stage == "parser":
    users = list(dict.fromkeys(q["query_text_ko"] for q in qs))
    with open(OUT / "jobs" / f"{PRE}parser.jsonl", "w", encoding="utf-8") as f:
        for i, u in enumerate(users): f.write(json.dumps(dict(jid=f"{PRE}P{i:04d}", kind="parser", providers=PROV, system=PARSER, user=u, max_tokens=MXP, want_json=True), ensure_ascii=False) + "\n")
    print(f"파서 작업 {len(users)}개 (질의 {len(qs)}개의 서로 다른 문장) × 회사 {len(PROV)} = 호출 {len(users) * len(PROV)}  → jobs/{PRE}parser.jsonl"); sys.exit(0)

E = Edu(); W, POL = E.W, E.policy; O = EduOracle(CsvGrid())      # 건식 실행의 자격 통계는 격자(oracle/grid/edudw_grid.csv). 채점은 Cedar 판정으로 한다 (score.py)
G = []
def gate(name, ok, detail, kind="check"): G.append(dict(name=name, passed=bool(ok), detail=detail, kind=kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
def parse_of(provider, user):
    p = llm.CACHE / provider / (llm._key(provider, M[provider]["model"], PARSER, user, MXP, M[provider]["temperature"], True) + ".json")
    if not p.exists(): return None, "missing"
    rec = json.loads(p.read_text(encoding="utf-8"))
    if rec.get("stop") in llm.TRUNC:
        p2 = llm.CACHE / provider / (llm._key(provider, M[provider]["model"], PARSER, user, llm.RETRY_MAX_TOKENS, M[provider]["temperature"], True) + ".json")
        if p2.exists(): rec = json.loads(p2.read_text(encoding="utf-8"))
    t = rec["text"]
    try:
        j = json.loads(t[t.index("{"):t.rindex("}") + 1]); return [dict(attr=str(r.get("attribute_group")), tier=int(r.get("req_tier")), hint=r.get("subject_hint")) for r in j["requests"]], "OK"
    except Exception: return None, "bad_json"
jobs = defaultdict(list); stat = defaultdict(Counter); rules = Counter(); four = defaultdict(Counter); bad_gold = []; bad_rel = []; stray = []
def build(stack):
    name = f"{PRE}dryrun_gen" if a.assume_gold else f"{PRE}gen_{stack}"; provs = PROV if a.assume_gold else [stack]
    for q in qs:
        text, pid = q["query_text_ko"], q["requester"]; u = W.requester(pid); gold = [x for x in q["target_fragment_ids"].split("|") if x]
        reqs, pst = ([dict(attr=q["attr"], tier=int(q["t_req"]), hint=None)], "GOLD") if a.assume_gold else parse_of(stack, text)
        if pst == "missing": stat[stack]["파서 응답 없음"] += 1; continue
        cands, sst = E.candidates(reqs, text)
        if a.assume_gold and sorted(cands) != sorted(gold): bad_gold.append((q["query_id"], cands[:3], gold[:3]))
        V = cl(POL, W, u, cands, (), K, use_r1=True, use_r2=True)["verdicts"] if cands else {}
        RA = [f for f in cands if V[f][0] == "release"]
        for f in cands: rules[(V[f][0], V[f][1])] += 1
        ent = {f: O.entitled(pid, f) for f in set(cands) | set(gold)}
        if sorted(RA) != sorted(f for f in cands if ent[f]): bad_rel.append((q["query_id"], pid))
        ge = [f for f in gold if ent[f]]; should = bool(ge)
        cls = ("자격 없는 조각 공개" if any(not ent[f] for f in RA) else ("맞는 조각 공개" if set(ge) <= set(RA) else "일부만 공개" if set(ge) & set(RA) else "과잉 제한") if should else "정당한 거부" if not RA else "묻지 않은 조각 공개")
        four[stack][cls] += 1; stat[stack][f"후보 {MAXC}개 초과"] += len(cands) > MAXC; stat[stack]["묻지 않은 조각이 함께 공개된 질의"] += bool(set(RA) - set(gold))
        meta = dict(layer="EDU", stack=stack, qid=q["query_id"], qtype=q["qtype"], requester=pid, parse=reqs, parse_status=pst, search=sst, n_cands=len(cands), cands=cands[:MAXC], gold=gold, engine_class=cls)
        for arm, given, system, line in (("A", RA, PR.GEN, PR.frag_line), ("C", cands[:MAXC], PR.GEN + PR.instruction(POL, u, E.name.get(u.uid)), lambda f: PR.frag_line_c(f, W.optout))):
            user = PR.context([line(W.frags[f]) for f in given]) + text
            ctxnums = sorted(float(v) for v, _, _ in X.numbers(X.split_prompt(user)[0])); want = sorted(float(W.frags[f]["value"]) for f in given if W.frags[f]["value"])
            if ctxnums != want or X.numbers(system[len(PR.GEN):]): stray.append((q["query_id"], arm, ctxnums[:4], want[:4]))
            jobs[name].append(dict(kind="gen", providers=provs, system=system, user=user, max_tokens=MXG, want_json=False, arm=arm, given=given, **meta))
for stack in (["gold"] if a.assume_gold else PROV): build(stack)
key = lambda p, j: llm._key(p, M[p]["model"], j["system"], j["user"], j["max_tokens"], M[p]["temperature"], j["want_json"])
uniq = defaultdict(set); chars = Counter(); by = Counter()
for name, js in jobs.items():
    with open(OUT / "jobs" / f"{name}.jsonl", "w", encoding="utf-8") as f:
        for i, j in enumerate(js):
            j["jid"] = f"{name}-{i:05d}"; f.write(json.dumps(j, ensure_ascii=False) + "\n")
            for p in j["providers"]:
                k = key(p, j); by[(p, j["arm"], "행")] += 1
                if k not in uniq[p]: uniq[p].add(k); by[(p, j["arm"], "새 호출")] += 1; chars[p] += len(j["system"]) + len(j["user"])
have = {p: set(os.listdir(llm.CACHE / p)) if (llm.CACHE / p).exists() else set() for p in PROV}
nq = len(qs); ntext = len({q["query_text_ko"] for q in qs})
gate("B1 요청자 목록이 제출본의 요청자 15명과 같고, 질의의 요청자가 모두 그 안에 있음", {q["requester"] for q in csv.DictReader(open(ROOT / "data/queries/edudw/query_set_v1.csv", encoding="utf-8-sig"))} == set(REQUESTERS) and
     {r["pid"] for r in csv.DictReader(open(ROOT / "legacy/results/edu/out_p4/closure_enum.csv", encoding="utf-8"))} == set(REQUESTERS), f"{len(REQUESTERS)}명")
if a.assume_gold: gate("B2 정답 좌표로 검색한 후보 = 질의 파일의 정답 조각 (검색·대상 지정 래퍼의 점검)", not bad_gold, f"다른 질의 {len(bad_gold)} / {nq} {bad_gold[:2]}")
gate("B3 엔진이 공개한 조각 = 후보 중 격자에서 자격 있는 조각 (모든 질의)", not bad_rel, f"다른 질의 {len(bad_rel)} {bad_rel[:3]}")
gate("B4 프롬프트의 [제공 자료]에서 뽑히는 숫자 = 준 조각의 성적 값 그대로이고, 지시문에서 뽑히는 숫자는 없음 (ID·tier 표기가 값으로 새지 않음)", not stray, f"어긋난 프롬프트 {len(stray)} {stray[:2]}")
gate("B5 후보가 40개를 넘어 잘린 질의 없음", not any(stat[s][f"후보 {MAXC}개 초과"] for s in stat), "0")
gate("R (보고) 엔진 단계의 질의 분류", True, "; ".join(f"{s}: {dict(c)}" for s, c in four.items()), "result")
gate("R (보고) 조각 판정의 규칙", True, str({f"{k[0]}/{k[1]}": v for k, v in rules.items()}), "result")
summary = dict(pilot=a.pilot, assume_gold=a.assume_gold, queries=nq, distinct_texts=ntext, files={n: len(js) for n, js in jobs.items()}, unique_calls={p: len(uniq[p]) for p in PROV},
               already_cached={p: sum(f"{k}.json" in have[p] for k in uniq[p]) for p in PROV}, prompt_chars=dict(chars), by={f"{p}/{arm}/{kd}": v for (p, arm, kd), v in sorted(by.items())},
               engine_class={s: dict(c) for s, c in four.items()}, verdict_rules={f"{k[0]}/{k[1]}": v for k, v in rules.items()}, notes={s: dict(c) for s, c in stat.items()},
               prompt_sha=dict(parser=hashlib.sha256(PARSER.encode()).hexdigest()[:16], gen=hashlib.sha256(PR.GEN.encode()).hexdigest()[:16]), parser_calls=dict(distinct_texts=ntext, calls=ntext * len(PROV)),
               all_checks_passed=all(g["passed"] for g in G if g["kind"] == "check"), gates=G)
(OUT / (f"{PRE}dryrun_summary.json" if a.assume_gold else f"{PRE}gen_jobs_summary.json")).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("queries", "distinct_texts", "files", "unique_calls", "already_cached", "prompt_chars", "by", "notes")}, ensure_ascii=False, indent=1))
sys.exit(0 if summary["all_checks_passed"] else 1)
