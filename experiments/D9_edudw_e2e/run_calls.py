#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EduDW 종단 평가(D9 수준 1)의 호출 실행기 (Windows 에서 실행). D8 의 run_calls.py 와 같은 코드이고 다른 곳은 캐시 폴더와 모델 파일의 위치뿐이다.
   python experiments\\D9_edudw_e2e\\run_calls.py jobs\\parser.jsonl [jobs\\gen_L3.jsonl ...] [--workers 6] [--only anthropic|openai] [--limit N]
   · 캐시에 있는 호출은 건너뛴다. 끊기면 같은 명령을 다시 실행하면 남은 것만 부른다.
   · 크레딧·결제·인증·네트워크 정책으로 막히면 그 회사의 호출을 즉시 멈추고(재시도 없음) 사유를 출력한다. 다른 회사는 계속한다.
   · 속도 제한과 서버 오류는 간격을 두고 다시 시도하고, 계속 실패하면 그 회사를 멈춘다. 응답 없음(시간 초과)은 따로 표시한다.
   · 실행 기록은 runs/ 에 남는다."""
import argparse, datetime, json, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
OUT = Path(__file__).resolve().parent; sys.path.insert(0, str(OUT.parent / "D8_e2e_generation"))
import llm      # D8 의 호출부를 그대로 쓴다 (오류 처리와 캐시 형식이 같다)
llm.CACHE = OUT / "cache"      # 응답은 이 실험 폴더의 cache/ 에 저장한다. D8 의 cache/ 는 건드리지 않는다
ap = argparse.ArgumentParser(); ap.add_argument("jobs", nargs="+"); ap.add_argument("--workers", type=int, default=6); ap.add_argument("--only"); ap.add_argument("--limit", type=int)
a = ap.parse_args()
M = json.loads((OUT / "models.json").read_text(encoding="utf-8")); src = llm.load_env()
print("키를 읽은 곳 (값은 출력하지 않음):", src, "| 모델:", {p: M[p]["model"] for p in ("anthropic", "openai")})
todo, seen = {"anthropic": [], "openai": []}, set(); n_retry = {"anthropic": 0, "openai": 0}
for jf in a.jobs:
    p = Path(jf) if Path(jf).exists() else OUT / jf
    if p.name.startswith("dryrun"): sys.exit(f"{p.name} 은 건식 실행용 목록이라 부르지 않는다.")
    for line in open(p, encoding="utf-8"):
        j = json.loads(line)
        for prov in j["providers"]:
            if a.only and prov != a.only: continue
            k = llm._key(prov, M[prov]["model"], j["system"], j["user"], j["max_tokens"], M[prov]["temperature"], j["want_json"])
            if (prov, k) in seen: continue
            seen.add((prov, k))
            pth = llm.CACHE / prov / f"{k}.json"
            if not pth.exists(): todo[prov].append(j)
            elif json.loads(pth.read_text(encoding="utf-8")).get("stop") in llm.TRUNC:      # 출력 상한에서 잘린 응답: 더 큰 상한으로 한 번 더 부른다
                k2 = llm._key(prov, M[prov]["model"], j["system"], j["user"], llm.RETRY_MAX_TOKENS, M[prov]["temperature"], j["want_json"])
                if not (llm.CACHE / prov / f"{k2}.json").exists(): todo[prov].append(dict(j, max_tokens=llm.RETRY_MAX_TOKENS, jid=j.get("jid", "") + ":retry")); n_retry[prov] += 1
for prov in todo:
    if a.limit: todo[prov] = todo[prov][:a.limit]
print("서로 다른 호출", len(seen), "| 캐시에 없어 부를 것:", {p: len(v) for p, v in todo.items()}, "| 그중 잘린 응답의 재호출:", n_retry)
stop = {p: None for p in todo}; tot = {p: dict(done=0, in_tokens=0, out_tokens=0, latency=0.0, truncated=0) for p in todo}; lock = threading.Lock(); t0 = time.time()

def work(prov, j):
    if stop[prov]: return
    try:
        r = llm.call(prov, M[prov]["model"], j["system"], j["user"], max_tokens=j["max_tokens"], temperature=M[prov]["temperature"], want_json=j["want_json"], tag=j.get("jid", ""))
        with lock:
            t = tot[prov]; t["done"] += 1; t["in_tokens"] += r["in_tokens"]; t["out_tokens"] += r["out_tokens"]; t["latency"] += r["latency"]; t["truncated"] += r["stop"] in ("max_tokens", "length")
            if t["done"] % 100 == 0: print(f"  {prov}: {t['done']}/{len(todo[prov])}  ({time.time() - t0:.0f}초)", flush=True)
    except llm.ProviderBlocked as e:
        with lock:
            if not stop[prov]:
                stop[prov] = dict(kind=e.kind, http=e.status, message=e.message)
                hint = {"credit": "크레딧 또는 결제 문제다. 충전한 뒤 같은 명령을 다시 실행하면 남은 것만 부른다.", "auth": "키 인증 실패다. 키를 확인해야 한다.", "network_policy": "네트워크에서 막혔다."}[e.kind]
                print(f"\n!! {prov} 막힘 [{e.kind}] HTTP {e.status}: {e.message}\n   {hint} 재시도하지 않고 {prov} 호출을 멈춘다. 다른 회사는 계속한다.\n", flush=True)
    except llm.ProviderStalled as e:
        with lock:
            if not stop[prov]:
                stop[prov] = dict(kind=e.kind, http=e.status, message=e.message)
                print(f"\n!! {prov} 계속 실패 [{'응답 없음(시간 초과)' if e.kind == 'timeout' else e.kind}] HTTP {e.status}: {e.message}\n   여러 번 다시 시도했으나 실패해 {prov} 호출을 멈춘다. 잠시 뒤 같은 명령을 다시 실행하면 이어진다.\n", flush=True)
    except llm.RequestError as e:
        with lock: tot[prov].setdefault("request_errors", []).append(dict(jid=j.get("jid"), http=e.status, message=e.message[:200]))

with ThreadPoolExecutor(max_workers=a.workers * 2) as ex:
    futs = [ex.submit(work, prov, j) for prov in todo for j in todo[prov]]
    for f in as_completed(futs): f.result()
rec = dict(run_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), jobs=a.jobs, models={p: M[p] for p in ("anthropic", "openai")}, key_source=src, unique_calls=len(seen),
           to_call={p: len(v) for p, v in todo.items()}, totals=tot, stopped=stop, seconds=round(time.time() - t0, 1))
(OUT / "runs").mkdir(exist_ok=True)
(OUT / "runs" / f"run_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
print("\n끝.", f"{rec['seconds']}초")
for p, t in tot.items():
    left = len(todo[p]) - t["done"]
    print(f"  {p}: 이번에 부른 것 {t['done']}, 남은 것 {left}, 입력 {t['in_tokens']:,} / 출력 {t['out_tokens']:,} 토큰, 잘린 응답 {t['truncated']}" + (f", 요청 오류 {len(t['request_errors'])}" if t.get("request_errors") else "") + (f"  ← 멈춤: {stop[p]['kind']}" if stop[p] else ""))
