#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C0 게이트: legacy/를 루트 밖 임시 폴더에 복사해 legacy 게이트를 다시 돌린다 (legacy/는 건드리지 않는다).
   python tools/c0_gate.py [--work <임시 폴더>]
   통과 조건: 자가 점검 FAIL 0 · 불일치 9건 · FinDW 좌표 4,536 / 허용 1,458 / 엔진=오라클 · EduDW 3,888 전 게이트."""
import argparse, csv, hashlib, json, os, platform, re, shutil, subprocess, sys, tempfile, datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; OUT = ROOT / "experiments" / "C0_legacy_freeze"
ap = argparse.ArgumentParser(); ap.add_argument("--work"); a = ap.parse_args()
work = Path(a.work) if a.work else Path(tempfile.mkdtemp(prefix="c0_legacy_"))
if work.exists(): shutil.rmtree(work)
shutil.copytree(ROOT / "legacy", work)
def run(cmd, cwd):
    p = subprocess.run([sys.executable] + cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr
log, G = {}, []
rc, o = run(["tools/link_layout.py"], work); log["link_layout"] = o
rc, o = run(["tools/verify_artifact.py"], work); log["verify_artifact"] = o
m = re.search(r"FAIL:\s*(\d+)\s+WARN:\s*(\d+)", o); G.append(("자가 점검 FAIL 0", bool(m) and m.group(1) == "0", m.group(0) if m else "출력 없음"))
rc, o = run(["check_divergence.py"], work / "src"); log["check_divergence"] = o
G.append(("불일치 9건", rc == 0 and "[PASS] 분기 총수 == 9" in o, "rc=%d" % rc))
rc, o = run(["e7_findw_run.py"], work / "src"); log["e7_findw_run"] = o
G.append(("FinDW E7 전 게이트", rc == 0 and "ALL PASS" in o, "rc=%d" % rc))
rows = list(csv.DictReader(open(work / "results/out_e7_findw/bl_full_grid.csv", encoding="utf-8")))
n, npermit = len(rows), sum(int(r["oracle"]) for r in rows); agree = sum(r["oracle"] == r["engine"] for r in rows)
G.append(("FinDW 좌표 4,536", n == 4536, str(n))); G.append(("FinDW 허용 1,458", npermit == 1458, str(npermit))); G.append(("FinDW 엔진=오라클", agree == n, f"{agree}/{n}"))
stored = (ROOT / "legacy/results/out_e7_findw/bl_full_grid.csv").read_bytes().replace(b"\r\n", b"\n")
rerun = (work / "results/out_e7_findw/bl_full_grid.csv").read_bytes().replace(b"\r\n", b"\n")
G.append(("FinDW 격자 재실행본 = 저장본", stored == rerun, hashlib.sha256(rerun).hexdigest()[:12]))
edu = work / "results/edu"
rc, o = run(["../../src/edu/e7_core_vs_oracle.py"], edu); log["e7_core_vs_oracle"] = o
erows = list(csv.DictReader(open(edu / "out_e7/bl_full_grid.csv", encoding="utf-8")))
G.append(("EduDW E7 종료 코드 0", rc == 0, "rc=%d" % rc)); G.append(("EduDW 좌표 3,888", len(erows) == 3888, str(len(erows))))
OUT.mkdir(parents=True, exist_ok=True)
ok = all(g[1] for g in G)
for name, g, d in G: print(f"  [{'PASS' if g else 'FAIL'}] {name}: {d}")
(OUT / "run_log.txt").write_text("\n\n".join(f"== {k} ==\n{v}" for k, v in log.items()), encoding="utf-8")
json.dump({"gates": [{"name": n_, "pass": bool(g), "detail": d} for n_, g, d in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
import duckdb, pandas, numpy
json.dump({"experiment": "C0_legacy_freeze", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None,
           "note": "난수 없음. EduDW 코퍼스 시드 20260820은 legacy 산출물에 고정",
           "inputs": {"legacy_tree_sha256": hashlib.sha256((ROOT / "legacy.sha256").read_bytes()).hexdigest(),
                      "query_set_v2.csv": hashlib.sha256((ROOT / "legacy/data/query_set_v2.csv").read_bytes()).hexdigest(),
                      "findw_artifact.duckdb": hashlib.sha256((ROOT / "legacy/data/findw_artifact.duckdb").read_bytes()).hexdigest()},
           "model": None, "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "pandas": pandas.__version__, "numpy": numpy.__version__}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("C0 게이트:", "전부 통과" if ok else "실패"); sys.exit(0 if ok else 1)
