#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E3: Cedar 검산. 권한표를 Cedar 정책으로 기계 변환하고, Cedar 판정기(제3자 코드)가 낸 판정을 엔진과 좌표 전건 대조한다. 난수 없음.
   python experiments/E3_cedar_crosscheck/run.py --cedar <cedar 실행 파일> [--workers 4]
   선행: experiments/E0_engine_unified/run.py (엔진 격자 산출)
   범위: 항목 판정(권한표 + 표 밖의 본인 부인·공개 거부 규칙). 분류 conjunct 와 R1·R2 는 좌표에 없어 대상이 아니다."""
import argparse, csv, datetime, hashlib, json, platform, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "baselines/cedar")); OUT = Path(__file__).resolve().parent
import table_to_cedar as T
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--workers", type=int, default=4); a = ap.parse_args()
GEN = ROOT / "baselines/cedar/generated"; G = []
def gate(name, ok, detail): G.append((name, bool(ok), detail)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
ver = subprocess.run([a.cedar, "--version"], capture_output=True, text=True).stdout.strip()
EXPECT = {"findw": (4536, 1458), "edudw": (3888, 1124)}
info = {}
for dom in ("findw", "edudw"):
    conv = T.convert(dom, GEN)
    pol, sch, ent = GEN / f"{dom}.cedar", GEN / f"{dom}.cedarschema", GEN / f"{dom}.entities.json"
    v = subprocess.run([a.cedar, "validate", "--schema", str(sch), "--policies", str(pol)], capture_output=True, text=True)
    gate(f"{dom} V 정책이 스키마 검증 통과", v.returncode == 0, f"permit {conv['permit']}문장, forbid {conv['forbid']}문장")
    eng = list(csv.DictReader(open(ROOT / "experiments/E0_engine_unified" / f"{dom}_grid_engine.csv", encoding="utf-8")))
    tmp = Path(tempfile.mkdtemp(prefix=f"e3_{dom}_"))
    def one(ir):
        i, r = ir
        rq = tmp / f"{i}.json"
        rq.write_text(json.dumps({"principal": f'User::"{r["role"]}"', "action": 'Action::"Read"', "resource": f'Record::"{r["attr"]}"',
                                  "context": {"tier": int(r["t_req"]), "subjectRelation": r["srel"], "orgRelation": r["orgrel"]}}), encoding="utf-8")
        p = subprocess.run([a.cedar, "authorize", "--policies", str(pol), "--schema", str(sch), "--entities", str(ent), "--request-json", str(rq), "--verbose"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        txt = p.stdout + "\n" + p.stderr
        dec = "ALLOW" if re.search(r"\bALLOW\b", txt) else "DENY" if re.search(r"\bDENY\b", txt) else "ERROR"
        ids, grab = [], False
        for line in txt.splitlines():
            s = line.strip()
            if "following policies" in s: grab = True; continue
            if grab:
                if not s or s.startswith(("note", "warning", "error")): break
                ids.append(s)
        return i, dec, ";".join(ids)
    with ThreadPoolExecutor(a.workers) as ex:
        res = sorted(ex.map(one, enumerate(eng)))
    rows = [dict(role=r["role"], attr=r["attr"], t_req=r["t_req"], srel=r["srel"], orgrel=r["orgrel"], cedar=dec, cedar_policies=ids,
                 engine=r["permit"], engine_reason=r["reason"], agree=int((dec == "ALLOW") == (r["permit"] == "1"))) for (i, dec, ids), r in zip(res, eng)]
    with open(OUT / f"{dom}_cedar_vs_engine.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
    n, allow = len(rows), sum(r["cedar"] == "ALLOW" for r in rows); err = sum(r["cedar"] == "ERROR" for r in rows); dis = [r for r in rows if not r["agree"]]
    en, ea = EXPECT[dom]
    gate(f"{dom} C1 좌표 {en:,} 판정, 오류 0", n == en and err == 0, f"{n}건, 오류 {err}")
    gate(f"{dom} C2 Cedar 허용 {ea:,}", allow == ea, str(allow))
    gate(f"{dom} C3 Cedar = 엔진 전건", not dis, f"{n - len(dis)}/{n}")
    if dis: print("    불일치 예:", dis[:5])
    info[dom] = dict(coords=n, cedar_allow=allow, errors=err, disagree=len(dis), permit_statements=conv["permit"], forbid_statements=conv["forbid"],
                     forbid_decisions=sum(1 for r in rows if r["cedar"] == "DENY" and r["cedar_policies"]),
                     files={p.name: sha(p) for p in (pol, sch, ent)})
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d} for n, p, d in G], "all_pass": ok, "domains": info}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E3_cedar_crosscheck", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "model": None,
           "cedar": {"version": ver, "binary_sha256": sha(a.cedar), "release": "cedar-policy-cli-v4.14.1 / cedar-policy-cli-experimental-x86_64-unknown-linux-gnu.tar.xz",
                     "archive_sha256": "fb7b341770a8b88a369437b76482be5de7576073f51e075c2f5d4165bb1c615c"},
           "inputs": {f"spec/{d}/{fn}": sha(ROOT / "spec" / d / fn) for d in ("findw", "edudw") for fn in ("policy_cell.csv", "policy_rules.json", "policy_attr.csv")} |
                     {f"experiments/E0_engine_unified/{d}_grid_engine.csv": sha(ROOT / "experiments/E0_engine_unified" / f"{d}_grid_engine.csv") for d in ("findw", "edudw")},
           "code": {"baselines/cedar/table_to_cedar.py": sha(ROOT / "baselines/cedar/table_to_cedar.py")}, "versions": {"python": platform.python_version()}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E3:", "전부 통과" if ok else "게이트 실패"); sys.exit(0 if ok else 1)
