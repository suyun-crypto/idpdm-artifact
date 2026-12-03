#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D13 순차 조건의 집계. API 를 부르지 않는다. 표준 라이브러리만 쓴다.
   python experiments/D13_latency/seq_summary.py      → seq_summary.json, seq_per_query.csv, seq_gates.json
   같은 100개 질의(run_seq.py 가 씨앗 13 으로 뽑은 것)에서 같은 프롬프트의 지연 시간을 두 조건으로 나란히 놓는다.
     동시 12개  D8 의 캐시 (experiments/D8_e2e_generation/cache_index.jsonl). 두 회사 합쳐 동시 12개 스레드
     순차       이 폴더의 cache_seq/. 한 번에 호출 하나
   두 조건 모두 응답 전체를 받을 때까지의 시간이고 Windows 노트북에서 불렀다. 종단 = 파서 + 로컬 단계(per_query.csv 의 local_ms) + 생성(팔 A, 86칸 표).
   출력 토큰 수가 조건마다 다를 수 있어(같은 프롬프트라도 응답은 다시 생성된다) 초당 출력 토큰도 함께 낸다."""
import csv, datetime, hashlib, json, random, sys
from pathlib import Path
OUT = Path(__file__).resolve().parent; ROOT = OUT.parents[1]; D8 = ROOT / "experiments/D8_e2e_generation"; sys.path.insert(0, str(D8))
import llm
M = json.loads((D8 / "models.json").read_text(encoding="utf-8")); PROV = ["anthropic", "openai"]
def pct(v, q):
    v = sorted(v); i = (len(v) - 1) * q / 100; lo = int(i); hi = min(lo + 1, len(v) - 1); return v[lo] + (v[hi] - v[lo]) * (i - lo)
dist = lambda v: dict(n=len(v), p50=round(pct(v, 50), 3), p95=round(pct(v, 95), 3), mean=round(sum(v) / len(v), 3), max=round(max(v), 3))
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig"))); first = {}
for q in qs: first.setdefault(q["query_text_ko"], q["query_id"])
texts = sorted(first); random.Random(13).shuffle(texts); pick = texts[:100]; qids = {first[t] for t in pick}      # run_seq.py 와 같은 표본
IDX = {(r["provider"], r["key"]): r for r in map(json.loads, open(D8 / "cache_index.jsonl", encoding="utf-8"))}
PJ = {}
for line in open(D8 / "jobs/parser.jsonl", encoding="utf-8"):
    j = json.loads(line); PJ[j["user"]] = j
LOCAL = {(r["provider"], r["qid"]): float(r["local_ms"]) / 1e3 for r in csv.DictReader(open(OUT / "per_query.csv", encoding="utf-8")) if r["table"] == "T_multi"}
key = lambda p, j: llm._key(p, M[p]["model"], j["system"], j["user"], j["max_tokens"], M[p]["temperature"], j["want_json"])
rows = []; miss = 0; models = set(); trunc = 0
for p in PROV:
    GJ = {}
    for line in open(D8 / "jobs" / f"gen_L1L2_{p}.jsonl", encoding="utf-8"):
        j = json.loads(line)
        if j["layer"] == "L1" and j["table"] == "T_multi" and j["arm"] == "A" and j["qid"] in qids: GJ[j["qid"]] = j
    for t in pick:
        qid = first[t]; r = dict(provider=p, qid=qid)
        for kind, j in (("parser", PJ[t]), ("gen", GJ[qid])):
            k = key(p, j); c = IDX.get((p, k)); f = OUT / "cache_seq" / p / f"{k}.json"
            if c is None or not f.exists(): miss += 1; continue
            s = json.loads(f.read_text(encoding="utf-8")); models.add((p, s.get("model_seen"))); trunc += s.get("stop") in llm.TRUNC
            r.update({f"{kind}_conc_s": c["latency"], f"{kind}_seq_s": s["latency"], f"{kind}_conc_out": c["out_tokens"], f"{kind}_seq_out": s["out_tokens"]})
        if "parser_seq_s" in r and "gen_seq_s" in r:
            lo = LOCAL[(p, qid)]; r.update(local_s=round(lo, 6), e2e_conc_s=round(r["parser_conc_s"] + lo + r["gen_conc_s"], 4), e2e_seq_s=round(r["parser_seq_s"] + lo + r["gen_seq_s"], 4))
        rows.append(r)
with open(OUT / "seq_per_query.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
S = {}
for p in PROV:
    R = [r for r in rows if r["provider"] == p and "e2e_seq_s" in r]; d = {}
    for kind in ("parser", "gen", "e2e"):
        a, b = [r[f"{kind}_conc_s"] for r in R], [r[f"{kind}_seq_s"] for r in R]
        d[kind] = dict(concurrent12=dist(a), sequential=dist(b), median_of_ratio_seq_over_conc=round(pct([y / x for x, y in zip(a, b)], 50), 3), seq_faster_in=sum(y < x for x, y in zip(a, b)))
        if kind != "e2e":
            d[kind]["out_tokens_per_s"] = dict(concurrent12=round(sum(r[f"{kind}_conc_out"] for r in R) / sum(a), 1), sequential=round(sum(r[f"{kind}_seq_out"] for r in R) / sum(b), 1))
            d[kind]["out_tokens_median"] = dict(concurrent12=pct([r[f"{kind}_conc_out"] for r in R], 50), sequential=pct([r[f"{kind}_seq_out"] for r in R], 50))
    d["local_share_of_e2e_seq"] = dict(p50=round(pct([r["local_s"] / r["e2e_seq_s"] for r in R], 50), 7), max=round(max(r["local_s"] / r["e2e_seq_s"] for r in R), 7)); d["n"] = len(R); S[p] = d
runs = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((OUT / "runs").glob("seq_*.json"))]
G = [dict(name="Q1 표본 100개 × 단계 2 × 모델 2 = 400회의 순차 응답이 모두 있고, 같은 프롬프트의 D8 응답도 모두 있음", passed=miss == 0 and all(S[p]["n"] == 100 for p in PROV), detail=f"없음 {miss}, 질의 {[S[p]['n'] for p in PROV]}"),
     dict(name="Q2 순차 응답의 모델 이름이 D8 의 models.json 과 같음", passed=all(str(m).startswith(M[p]["model"]) for p, m in models), detail=str(sorted(models))),
     dict(name="Q3 순차 응답 중 출력 상한에서 잘린 것 (보고)", passed=True, detail=str(trunc))]
for g in G: print(f"  [{'PASS' if g['passed'] else 'FAIL'}] {g['name']}: {g['detail']}")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
(OUT / "seq_summary.json").write_text(json.dumps(dict(built_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), sample=dict(n=len(pick), seed=13), by_provider=S,
    runs=[dict(run_at=r["run_at"], called=r["called"], stopped=r["stopped"], seconds=r["seconds"]) for r in runs], models={p: M[p] for p in PROV},
    code={f: sha(OUT / f) for f in ("run_seq.py", "seq_summary.py")}, inputs={"experiments/D8_e2e_generation/cache_index.jsonl": sha(D8 / "cache_index.jsonl")}), ensure_ascii=False, indent=1), encoding="utf-8")
(OUT / "seq_gates.json").write_text(json.dumps(dict(all_passed=all(g["passed"] for g in G), gates=G), ensure_ascii=False, indent=1), encoding="utf-8")
for p in PROV:
    for kind in ("parser", "gen", "e2e"): print(p, kind, {k: S[p][kind][k] for k in S[p][kind]})
    print(p, "local share", S[p]["local_share_of_e2e_seq"])
for r in runs: print(r["run_at"], r["called"], r["stopped"], r["seconds"])
