#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D13 순차 조건 (선택, Windows 에서 실행). D8 의 값은 동시 12개 조건뿐이라, 동시 1개에서 같은 프롬프트를 다시 불러 지연 시간을 잰다.
   python experiments\\D13_latency\\run_seq.py [--n 100] [--only anthropic|openai] [--dry]
   · L1 질의 중 문장이 서로 다른 것에서 씨앗 13 으로 --n 개를 뽑는다. 질의마다 파서 호출 → 생성(팔 A, 86칸 표) 호출을 차례로 한다. 한 번에 호출 하나만 나간다.
   · 프롬프트는 D8 의 작업 목록(jobs/parser.jsonl, jobs/gen_L1L2_<회사>.jsonl)의 것을 그대로 쓴다. 모델도 D8 의 models.json 그대로다.
   · 응답은 이 폴더의 cache_seq/ 에 호출마다 저장한다 (D8 의 cache/ 는 건드리지 않는다). 끊기면 같은 명령을 다시 실행하면 남은 것만 부른다.
   · 크레딧·결제·인증으로 막히면 재시도하지 않고 그 회사를 멈추고 사유를 출력한다. 다른 회사는 계속한다. 속도 제한·서버 오류는 몇 번 재시도 후 멈춘다. 시간 초과는 따로 표시한다.
   · --dry 는 부르지 않고 호출 수만 센다."""
import argparse, csv, datetime, json, random, sys, time
from pathlib import Path
OUT = Path(__file__).resolve().parent; ROOT = OUT.parents[1]; D8 = ROOT / "experiments/D8_e2e_generation"; sys.path.insert(0, str(D8))
import llm
llm.CACHE = OUT / "cache_seq"
ap = argparse.ArgumentParser(); ap.add_argument("--n", type=int, default=100); ap.add_argument("--only"); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
M = json.loads((D8 / "models.json").read_text(encoding="utf-8")); PROV = [p for p in ("anthropic", "openai") if not a.only or p == a.only]
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
first = {}
for q in qs: first.setdefault(q["query_text_ko"], q["query_id"])
texts = sorted(first); random.Random(13).shuffle(texts); pick = texts[:a.n]; qids = {first[t] for t in pick}
PJ = {}
for line in open(D8 / "jobs/parser.jsonl", encoding="utf-8"):
    j = json.loads(line); PJ[j["user"]] = j
plan = {}
for p in PROV:
    GJ = {}
    for line in open(D8 / "jobs" / f"gen_L1L2_{p}.jsonl", encoding="utf-8"):
        j = json.loads(line)
        if j["layer"] == "L1" and j["table"] == "T_multi" and j["arm"] == "A" and j["qid"] in qids: GJ[j["qid"]] = j
    plan[p] = [(first[t], PJ[t], GJ[first[t]]) for t in pick]
key = lambda p, j: llm._key(p, M[p]["model"], j["system"], j["user"], j["max_tokens"], M[p]["temperature"], j["want_json"])
todo = {p: sum(not (llm.CACHE / p / f"{key(p, j)}.json").exists() for _, pj, gj in plan[p] for j in (pj, gj)) for p in PROV}
print("질의", len(pick), "| 회사마다 호출", 2 * len(pick), "| 캐시에 없어 부를 것:", todo, "| 모델:", {p: M[p]["model"] for p in PROV})
if a.dry: sys.exit(0)
src = llm.load_env(); print("키를 읽은 곳 (값은 출력하지 않음):", src)
stop = {p: None for p in PROV}; done = {p: 0 for p in PROV}; t0 = time.time()
for p in PROV:
    for qid, pj, gj in plan[p]:
        if stop[p]: break
        for j in (pj, gj):
            try:
                r = llm.call(p, M[p]["model"], j["system"], j["user"], max_tokens=j["max_tokens"], temperature=M[p]["temperature"], want_json=j["want_json"], tag=f"seq:{qid}:{j['kind']}"); done[p] += not r["cached"]
            except llm.ProviderBlocked as e:
                stop[p] = dict(kind=e.kind, http=e.status, message=e.message)
                print(f"\n!! {p} 막힘 [{e.kind}] HTTP {e.status}: {e.message}\n   " + {"credit": "크레딧 또는 결제 문제다. 충전한 뒤 같은 명령을 다시 실행하면 남은 것만 부른다.", "auth": "키 인증 실패다. 키를 확인해야 한다.", "network_policy": "네트워크에서 막혔다."}[e.kind] + f" 재시도하지 않고 {p} 호출을 멈춘다.\n", flush=True); break
            except llm.ProviderStalled as e:
                stop[p] = dict(kind=e.kind, http=e.status, message=e.message)
                print(f"\n!! {p} 계속 실패 [{'응답 없음(시간 초과)' if e.kind == 'timeout' else e.kind}] HTTP {e.status}: {e.message}\n   여러 번 다시 시도했으나 실패해 {p} 호출을 멈춘다. 잠시 뒤 같은 명령을 다시 실행하면 이어진다.\n", flush=True); break
            except llm.RequestError as e:
                print(f"  요청 오류 {p} {qid}: HTTP {e.status} {e.message[:150]}", flush=True)
        if done[p] and done[p] % 50 == 0: print(f"  {p}: {done[p]}  ({time.time() - t0:.0f}초)", flush=True)
(OUT / "runs").mkdir(exist_ok=True)
(OUT / "runs" / f"seq_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.json").write_text(json.dumps(dict(run_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), n=len(pick), models={p: M[p] for p in PROV},
    key_source=src, called=done, stopped=stop, seconds=round(time.time() - t0, 1)), ensure_ascii=False, indent=1), encoding="utf-8")
print("\n끝.", f"{time.time() - t0:.0f}초", "| 이번에 부른 것:", done, "| 멈춤:", {p: (s["kind"] if s else None) for p, s in stop.items()})
