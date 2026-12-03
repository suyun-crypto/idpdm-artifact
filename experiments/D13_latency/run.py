#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D13 종단 지연 시간. API 를 부르지 않는다. 엔진·검색·대상 지정은 engine/ 의 코드를 그대로 부른다 (고치지 않음).
   python experiments/D13_latency/run.py [--repeats 7]

  1. 파서·생성   D8 캐시(cache_index.jsonl)의 호출별 지연 시간. 값의 뜻: 응답 전체를 받을 때까지의 시간(스트리밍 아님), 마지막으로 성공한 시도 하나,
                 재시도 대기 제외, 두 회사 합쳐 동시 12개 스레드(run_calls.py --workers 6 의 기본), Windows 노트북에서 측정.
                 출력 상한에서 잘려 다시 부른 응답은 첫 호출의 시간을 쓰고 재호출을 따로 적는다.
  2. 로컬 단계   L1 질의 559 × 파서 출력 둘(모델별) × 표 둘. 대상 지정, 검색, 엔진 cl() 을 단계마다 perf_counter 로 잰다. 질의마다 --repeats 번 반복해 중앙값.
                 초기화(정책·데이터 읽기, 색인)는 따로 잰다. 엔진은 원장 크기를 늘려 가며 쌍 검사의 시간도 잰다.
  3. 종단 합산   질의마다 파서 + 대상 지정 + 검색 + 엔진 + 생성. 팔 A(엔진 있음)와 팔 C(엔진 없음, 프롬프트 지시).
  결과: summary.json, per_query.csv, gates.json, manifest.json
"""
import argparse, csv, datetime, hashlib, json, os, platform, statistics, sys, time
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent; D8 = ROOT / "experiments/D8_e2e_generation"
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(D8))
import llm
ap = argparse.ArgumentParser(); ap.add_argument("--repeats", type=int, default=7); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
G = []
def gate(name, ok, detail, kind="check"): G.append(dict(name=name, passed=bool(ok), detail=detail, kind=kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
def pct(v, q):
    v = sorted(v); i = (len(v) - 1) * q / 100; lo = int(i); hi = min(lo + 1, len(v) - 1); return v[lo] + (v[hi] - v[lo]) * (i - lo)
def dist(v, nd=3):
    return dict(n=len(v), p50=round(pct(v, 50), nd), p95=round(pct(v, 95), nd), p99=round(pct(v, 99), nd), mean=round(sum(v) / len(v), nd), max=round(max(v), nd)) if v else dict(n=0)
M = json.loads((D8 / "models.json").read_text(encoding="utf-8")); PROV = ["anthropic", "openai"]
PARSER = (ROOT / "spec/parser/constitution_v3_multi_draft.txt").read_text(encoding="utf-8"); MXP = M["max_tokens"]["parser"]
IDX = {(r["provider"], r["key"]): r for r in map(json.loads, open(D8 / "cache_index.jsonl", encoding="utf-8"))}
key = lambda p, j, mt=None: llm._key(p, M[p]["model"], j["system"], j["user"], mt or j["max_tokens"], M[p]["temperature"], j["want_json"])
TR = ("max_tokens", "length")

# ── 1. 파서·생성: D8 캐시 ──
S1 = defaultdict(list); retry = defaultdict(list); miss = 0; bad = 0; GEN = {}; tok = defaultdict(lambda: [0, 0, 0.0])
for jf in ("parser", "gen_L1L2_anthropic", "gen_L1L2_openai", "gen_L3"):
    seen = set()
    for line in open(D8 / "jobs" / f"{jf}.jsonl", encoding="utf-8"):
        j = json.loads(line)
        for p in j["providers"]:
            k = key(p, j); r = IDX.get((p, k))
            if j["kind"] == "gen" and j.get("layer") == "L1": GEN[(p, j["table"], j["qid"], j["arm"])] = r
            if (p, k) in seen: continue
            seen.add((p, k))
            if r is None: miss += 1; continue
            bad += not (0 < r["latency"] < llm.TIMEOUT_S)
            lay = "parser" if j["kind"] == "parser" else j["layer"][:2]; S1[(p, j["kind"], lay, j.get("table", ""), j.get("arm", ""))].append(r["latency"]); S1[(p, j["kind"], "all", "", "")].append(r["latency"])
            t = tok[(p, j["kind"])]; t[0] += r["in_tokens"]; t[1] += r["out_tokens"]; t[2] += r["latency"]
            if r["stop"] in TR:
                r2 = IDX.get((p, key(p, j, llm.RETRY_MAX_TOKENS)))
                if r2: retry[(p, j["kind"])].append((r["latency"], r2["latency"]))
stage1 = [dict(provider=p, kind=kd, layer=lay, table=t, arm=arm, **dist(v)) for (p, kd, lay, t, arm), v in sorted(S1.items())]
retr = {f"{p}/{kd}": dict(n=len(v), first_p50=round(pct([x[0] for x in v], 50), 3), retry_p50=round(pct([x[1] for x in v], 50), 3), first_plus_retry_p50=round(pct([x[0] + x[1] for x in v], 50), 3)) for (p, kd), v in retry.items()}
rate = {f"{p}/{kd}": dict(in_tokens=t[0], out_tokens=t[1], out_tokens_per_second=round(t[1] / t[2], 1)) for (p, kd), t in tok.items()}
gate("C1 D8 작업 목록의 모든 호출에 캐시 응답이 있음", miss == 0, f"없음 {miss}")
gate("C2 지연 시간이 모두 0초 초과 60초(시간 제한) 미만", bad == 0, f"범위 밖 {bad}")

# ── 2. 로컬 단계 ──
from engine.decide.policy import load_policy
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from engine.retrieve.ground import Grounder
from engine.retrieve.search import FragmentIndex
TABLES = {"T_multi": ROOT / "spec/findw_v2", "T_linear": ROOT / "experiments/D12_table_independence/tables/T37_linear_functional"}; K = 5
def timed(fn, n=1):
    ts = []
    for _ in range(n):
        t0 = time.perf_counter(); r = fn(); ts.append(time.perf_counter() - t0)
    return r, ts
init = {}
W, ts = timed(FinDWWorld, 3); init["world_load_s"] = [round(x, 4) for x in ts]
POL = {}
for t, d in TABLES.items(): POL[t], ts = timed(lambda: load_policy(d), 3); init[f"policy_load_{t}_s"] = [round(x, 5) for x in ts]
index, ts = timed(lambda: FragmentIndex(dict(W.frags)), 3); init["index_build_s"] = [round(x, 5) for x in ts]
rootnode = next(o["path"] for o in W.org if o["parent"] is None)
grounder, ts = timed(lambda: Grounder([(o["name"], o["path"]) for o in W.org], [(e["emp_id"], e["name"]) for e in W.emp.values()], rootnode, {f["sid"] for f in W.frags.values() if f["sid"]}), 3); init["grounder_build_s"] = [round(x, 5) for x in ts]
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
def parse_rec(p, user): return IDX.get((p, llm._key(p, M[p]["model"], PARSER, user, MXP, M[p]["temperature"], True)))
def parse_json(text):
    try:
        j = json.loads(text[text.index("{"):text.rindex("}") + 1]); return [dict(attr=str(r.get("attribute_group")), tier=int(r.get("req_tier")), hint=r.get("subject_hint")) for r in j["requests"]]
    except Exception: return None
med = statistics.median; rows = []; mism = 0; nopar = 0
for p in PROV:
    for q in qs:
        text = q["query_text_ko"]; pr = parse_rec(p, text)
        if pr is None: nopar += 1; continue
        tj = []; tg_ = []; ts_ = []; tc = {t: [] for t in TABLES}; rel = {}
        for _ in range(a.repeats):
            t0 = time.perf_counter(); reqs = parse_json(pr["text"]); t1 = time.perf_counter()
            tgs = [grounder.ground(r["hint"], text) for r in (reqs or [])]; t2 = time.perf_counter()
            cands = []
            for r, tg in zip(reqs or [], tgs):
                c, s = index.search(r["attr"], r["tier"], tg, None) if r["tier"] in (1, 2, 3) else ([], "bad-tier"); cands += [x for x in c if x not in cands]
            t3 = time.perf_counter(); tj.append(t1 - t0); tg_.append(t2 - t1); ts_.append(t3 - t2)
            for t in TABLES:
                u = W.requester(q["persona"]); t4 = time.perf_counter()
                V = cl(POL[t], W, u, cands, (), K, use_r1=True, use_r2=True)["verdicts"] if cands else {}
                tc[t].append(time.perf_counter() - t4); rel[t] = [f for f in cands if V[f][0] == "release"]
        for t in TABLES:
            gA, gC = GEN.get((p, t, q["query_id"], "A")), GEN.get((p, t, q["query_id"], "C"))
            mism += gA is None or gC is None
            local = med(tj) + med(tg_) + med(ts_) + med(tc[t])
            rows.append(dict(provider=p, table=t, qid=q["query_id"], n_cands=len(cands), n_released=len(rel[t]), parser_s=pr["latency"], parse_json_ms=round(med(tj) * 1e3, 4), ground_ms=round(med(tg_) * 1e3, 4), search_ms=round(med(ts_) * 1e3, 4),
                             engine_ms=round(med(tc[t]) * 1e3, 4), local_ms=round(local * 1e3, 4), gen_A_s=gA["latency"] if gA else None, gen_C_s=gC["latency"] if gC else None,
                             e2e_A_s=round(pr["latency"] + local + gA["latency"], 4) if gA else None, e2e_C_s=round(pr["latency"] + med(tj) + med(tg_) + med(ts_) + gC["latency"], 4) if gC else None))
# 재현: 이번에 계산한 팔 A 의 공개 집합이 D8 작업 목록의 것과 같은가
given = {}
for p in PROV:
    for line in open(D8 / "jobs" / f"gen_L1L2_{p}.jsonl", encoding="utf-8"):
        j = json.loads(line)
        if j["layer"] == "L1" and j["arm"] == "A": given[(p, j["table"], j["qid"])] = (j["given"], j["n_cands"])
diff = 0
for p in PROV:
    for q in qs:
        pr = parse_rec(p, q["query_text_ko"]); reqs = parse_json(pr["text"]) if pr else None; cands = []
        for r in (reqs or []):
            c, s = index.search(r["attr"], r["tier"], grounder.ground(r["hint"], q["query_text_ko"]), None) if r["tier"] in (1, 2, 3) else ([], "x"); cands += [x for x in c if x not in cands]
        for t in TABLES:
            V = cl(POL[t], W, W.requester(q["persona"]), cands, (), K, use_r1=True, use_r2=True)["verdicts"] if cands else {}
            diff += ([f for f in cands if V[f][0] == "release"], len(cands)) != given[(p, t, q["query_id"])]
gate("C3 L1 질의 559 × 모델 2 의 파서 응답이 모두 캐시에 있음", nopar == 0, f"없음 {nopar}")
gate("C4 이번에 계산한 팔 A 의 공개 집합과 후보 수가 D8 작업 목록과 같음 (559 × 모델 2 × 표 2)", diff == 0, f"다른 것 {diff} / {len(given)}")
gate("C5 모든 (질의, 모델, 표)에 팔 A·C 의 생성 응답이 있음", mism == 0, f"없음 {mism} / {len(rows)}")
with open(OUT / "per_query.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
S2 = {}
for p in PROV:
    for t in TABLES:
        R = [r for r in rows if r["provider"] == p and r["table"] == t]
        S2[f"{p}/{t}"] = dict(n=len(R), **{c: dist([r[c] for r in R], 4) for c in ("parse_json_ms", "ground_ms", "search_ms", "engine_ms", "local_ms")}, **{c: dist([r[c] for r in R if r[c] is not None]) for c in ("parser_s", "gen_A_s", "gen_C_s", "e2e_A_s", "e2e_C_s")},
                               local_share_of_e2e_A=dict(p50=round(pct([r["local_ms"] / 1e3 / r["e2e_A_s"] for r in R], 50), 6), max=round(max(r["local_ms"] / 1e3 / r["e2e_A_s"] for r in R), 6)),
                               n_cands=dist([r["n_cands"] for r in R], 1))
# 원장 크기에 따른 엔진 시간: 같은 속성·기간의 조각으로 원장을 채운다 (쌍 검사가 실제로 도는 조건)
u = W.requester("S_ACC:E_S_ACC"); pol = POL["T_multi"]
byattr = defaultdict(list)
for fid in sorted(W.frags):
    f = W.frags[fid]
    if cl(pol, W, u, [fid], (), K, use_r1=True, use_r2=True)["verdicts"][fid][0] == "release": byattr[(f["attr"], f["period"])].append(fid)
(attr, per), pool = max(byattr.items(), key=lambda kv: len(kv[1])); scale = []
for L in (0, 10, 50, 100, 200, 400):
    if L + 10 > len(pool): break
    led = tuple(pool[:L])
    for nc in (1, 10):
        cands = pool[L:L + nc]; _, ts = timed(lambda: cl(pol, W, u, cands, led, K, use_r1=True, use_r2=True), 5)
        scale.append(dict(ledger=L, candidates=nc, engine_ms=round(med(ts) * 1e3, 3)))
gate("R1 (보고) 로컬 단계(대상 지정 + 검색 + 엔진)의 질의당 시간, 86칸 표", True, "; ".join(f"{p}: 중앙값 {S2[p + '/T_multi']['local_ms']['p50']}ms, 95백분위 {S2[p + '/T_multi']['local_ms']['p95']}ms, 최대 {S2[p + '/T_multi']['local_ms']['max']}ms" for p in PROV), "result")
gate("R2 (보고) 종단 시간(팔 A), 86칸 표", True, "; ".join(f"{p}: 중앙값 {S2[p + '/T_multi']['e2e_A_s']['p50']}초, 95백분위 {S2[p + '/T_multi']['e2e_A_s']['p95']}초" for p in PROV), "result")
gate("R3 (보고) 종단 시간에서 로컬 단계가 차지하는 몫(팔 A, 86칸 표)", True, "; ".join(f"{p}: 중앙값 {S2[p + '/T_multi']['local_share_of_e2e_A']['p50']:.4%}, 최대 {S2[p + '/T_multi']['local_share_of_e2e_A']['max']:.4%}" for p in PROV), "result")
summary = dict(what="D13 종단 지연 시간", latency_definition="응답 전체를 받을 때까지의 시간(스트리밍 아님). 마지막으로 성공한 시도 하나, 재시도 대기 제외. D8 은 두 회사 합쳐 동시 12개 스레드로 Windows 노트북에서 불렀다.",
               stage1_llm=stage1, truncated_then_retried=retr, tokens=rate, init=init, local_and_e2e_L1=S2, engine_vs_ledger=dict(requester="S_ACC:E_S_ACC", table="T_multi", attr=attr, period=per, pool=len(pool), rows=scale), repeats=a.repeats)
(OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
ok = all(g["passed"] for g in G if g["kind"] == "check")
(OUT / "gates.json").write_text(json.dumps(dict(all_checks_passed=ok, gates=G), ensure_ascii=False, indent=1), encoding="utf-8")
code = ["experiments/D13_latency/run.py", "experiments/D8_e2e_generation/llm.py", "experiments/D8_e2e_generation/run_calls.py", "engine/pipeline.py", "engine/retrieve/ground.py", "engine/retrieve/search.py", "engine/setlevel/rules.py", "engine/decide/core.py", "engine/decide/policy.py", "engine/worlds/findw.py"]
inputs = ["experiments/D8_e2e_generation/cache_index.jsonl", "experiments/D8_e2e_generation/models.json", "experiments/D8_e2e_generation/jobs/parser.jsonl", "experiments/D8_e2e_generation/jobs/gen_L1L2_anthropic.jsonl", "experiments/D8_e2e_generation/jobs/gen_L1L2_openai.jsonl",
          "experiments/D8_e2e_generation/jobs/gen_L3.jsonl", "data/queries/template/query_set_v2.csv", "spec/parser/constitution_v3_multi_draft.txt", "spec/findw_v2/policy_cell.csv", "data/findw/findw_artifact.duckdb"]
(OUT / "manifest.json").write_text(json.dumps(dict(experiment="D13_latency", run_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), api_calls=0, models={p: M[p] for p in PROV},
    prompt_sha=dict(parser=hashlib.sha256(PARSER.encode()).hexdigest()[:16]), llm_calls_used={f"{r['provider']}/{r['kind']}": r["n"] for r in stage1 if r["layer"] == "all"}, repeats=a.repeats, k=K,
    machine=dict(platform=platform.platform(), python=platform.python_version(), cpus=os.cpu_count()), inputs={p: sha(ROOT / p) for p in inputs}, code={p: sha(ROOT / p) for p in code}), ensure_ascii=False, indent=1), encoding="utf-8")
print("D13:", "점검 전부 통과" if ok else "점검 실패 있음"); sys.exit(0 if ok else 1)
