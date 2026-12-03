#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""캐시 폴더의 응답을 한 파일(cache_index.jsonl)로 모은다. 이어 돌리기 가능: 이미 모은 키는 건너뛴다.
   python experiments/D8_e2e_generation/index_cache.py [--max-seconds 150]   종료 코드 3 = 아직 남음"""
import argparse, json, os, sys, time
from pathlib import Path
OUT = Path(__file__).resolve().parent; ap = argparse.ArgumentParser(); ap.add_argument("--max-seconds", type=float, default=150); a = ap.parse_args(); t0 = time.time()
idx = OUT / "cache_index.jsonl"; have = set()
if idx.exists():
    for line in open(idx, encoding="utf-8"): have.add(tuple(json.loads(line)[k] for k in ("provider", "key")))
n = left = 0
with open(idx, "a", encoding="utf-8") as f:
    for prov in ("anthropic", "openai"):
        for name in sorted(os.listdir(OUT / "cache" / prov)):
            if not name.endswith(".json") or (prov, name[:-5]) in have: continue
            if time.time() - t0 > a.max_seconds: left += 1; continue
            d = json.loads((OUT / "cache" / prov / name).read_text(encoding="utf-8"))
            f.write(json.dumps({k: d.get(k) for k in ("provider", "key", "model_seen", "stop", "in_tokens", "out_tokens", "latency", "tag", "max_tokens", "text")}, ensure_ascii=False) + "\n"); n += 1
print(f"모은 것 {len(have) + n} (이번 {n}), 남은 것 {left}"); sys.exit(3 if left else 0)
