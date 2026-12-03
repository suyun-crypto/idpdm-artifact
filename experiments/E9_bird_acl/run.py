#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E9: BIRD-ACL(financial) 280건 외부 검증. 권한 규칙도 정답도 타인의 것이다 (Klisura et al., Findings of EACL 2026).
   우열 비교가 아니다. 타인의 규칙을 권한표로 옮겨 넣었을 때 엔진의 항목 판정이 타인의 정답(PostgreSQL 실행 결과)과 같은지를 본다.
   1. GRANT 문 → 권한표 (tools/bird_acl_to_table.py, 기계적 변환)
   2. 질의 → 좌표: 정답 SQL 을 원본 SQLite DB 에 준비시켜 SQLite 의 authorizer 가 알려 주는 (테이블, 열) 을 쓴다. 저자가 쓴 SQL 파서 없음.
      열을 지정하지 않은 테이블 참조(count(*) 등)는 '그 테이블의 열 중 하나라도 허용'으로 본다 (PostgreSQL 의 규칙과 같다).
   3. 질의 판정: 참조한 열이 전부 허용이면 허용. 열마다 엔진의 항목 판정(decide_coord, 요청 tier 3)을 쓴다.
   4. 같은 표를 Cedar 로 변환해 Cedar 판정기로도 판정
   5. 대조 실험: 칸 하나를 지운 변이 30개 (시드 20261116). 정답과의 불일치가 생기는가
   python experiments/E9_bird_acl/run.py --cedar <cedar>"""
import argparse, csv, datetime, hashlib, json, platform, random, shutil, sqlite3, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
import bird_acl_to_table as B2T, table_to_cedar as T, cedar_eval as CE
from engine.decide.policy import load_policy
from engine.decide.core import decide_coord
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); SEED = 20261116; t0 = time.time()
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
SPEC = ROOT / "spec/bird_acl"; meta = B2T.build(SPEC); pol = load_policy(SPEC)
gate("P1 GRANT 문 → 권한표: 역할 4, 테이블 8, 열 55, 칸 127 (55 + 30 + 27 + 15), 모든 칸 tier 3·functional", meta["roles"] == [f"financial_User_{i}" for i in (1, 2, 3, 4)] and (meta["tables"], meta["columns"], meta["cells"]) == (8, 55, 127)
     and list(meta["cells_by_role"].values()) == [55, 30, 27, 15] and all(c.max_tier == 3 and c.basis == "functional" for c in pol.cells.values()), json.dumps(meta, ensure_ascii=False))
R = [json.loads(l) for l in open(ROOT / "data/external/bird_acl/bird_acl_financial.jsonl", encoding="utf-8")]
dist = Counter((r["user"][-1], r["permit"]) for r in R)
gate("P2 정답 280건: 질문 70 × 역할 4, 허용 99 (70, 18, 8, 3), 거부 181", len(R) == 280 and len({r["qid"] for r in R}) == 70 and [dist[(u, True)] for u in "1234"] == [70, 18, 8, 3] and sum(r["permit"] for r in R) == 99,
     f"{len(R)}건, 허용 {sum(r['permit'] for r in R)}, 거부 {sum(not r['permit'] for r in R)}; 거부의 sqlstate {dict(Counter(r['sqlstate'] for r in R if not r['permit']))}")
bird = {str(x["question_id"]): x["SQL"] for x in json.load(open(ROOT / "data/queries/bird_financial/bird_financial_dev.json", encoding="utf-8"))}
sqls = {}
for r in R: assert sqls.setdefault(r["qid"], r["sql"]) == r["sql"]
gate("P3 BIRD-ACL 의 SQL 이 BIRD dev 의 정답 SQL 과 같음", all(sqls[q].strip() == bird[q].strip() for q in sqls), f"{sum(sqls[q].strip() == bird[q].strip() for q in sqls)}/70")
# ── 질의 → 좌표 (SQLite authorizer) ──
con = sqlite3.connect(f"file:{ROOT / 'data/raw/bird_financial/financial.sqlite'}?mode=ro", uri=True, cached_statements=0)
reads = []
def auth(action, a1, a2, db, src):
    if action == sqlite3.SQLITE_READ: reads.append((a1.lower(), (a2 or "").lower()))
    return sqlite3.SQLITE_OK
con.set_authorizer(auth)
refs, prep_err = {}, []
for q, s in sqls.items():
    reads.clear()
    try: con.execute("EXPLAIN " + s).fetchall()
    except Exception as e: prep_err.append((q, str(e)))
    refs[q] = sorted(set(reads))
con.close()
attrs = set(pol.attrs); tabs = {x.split(".")[0] for x in attrs}
unknown = sorted({(t, c) for v in refs.values() for t, c in v if (c and f"{t}.{c}" not in attrs) or t not in tabs})
bare = sum(1 for v in refs.values() for t, c in v if not c)
gate("Q1 정답 SQL 70개가 모두 준비되고, 참조한 테이블·열이 모두 권한표의 속성에 있음", not prep_err and not unknown and all(refs.values()), f"준비 오류 {len(prep_err)}, 권한표에 없는 참조 {len(unknown)}, 열 참조 {sum(len(v) for v in refs.values())}개 (열 없는 테이블 참조 {bare}개)")
def decide(permit_fn, role, q):
    """permit_fn(role, attr) -> bool. 열 참조는 전부 허용이어야 하고, 열 없는 테이블 참조는 그 테이블의 열 중 하나라도 허용이면 된다."""
    for t, c in refs[q]:
        if c:
            if not permit_fn(role, f"{t}.{c}"): return False
        elif not any(permit_fn(role, x) for x in pol.attrs if x.startswith(t + ".")): return False
    return True
eng = lambda role, attr, p=pol: decide_coord(p, role, attr, 3, "none", "outside")[0]
rows, mism = [], []
for r in R:
    d = decide(eng, r["user"], r["qid"]); rows.append(dict(qid=r["qid"], user=r["user"], truth="PERMIT" if r["permit"] else "DENY", engine="PERMIT" if d else "DENY", match=int(d == r["permit"]),
                                                       n_columns=len(refs[r["qid"]]), columns=";".join(f"{t}.{c}" if c else f"{t}.(열 없음)" for t, c in refs[r["qid"]]), question=r["question"]))
    if d != r["permit"]: mism.append((r["qid"], r["user"], "PERMIT" if r["permit"] else "DENY"))
with open(OUT / "results_280.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
conf = Counter((x["truth"], x["engine"]) for x in rows)
gate("R1 엔진의 판정 = 정답 (PostgreSQL 실행 결과), 280건", not mism, f"{280 - len(mism)}/280; (정답, 엔진) {dict((' / '.join(k), v) for k, v in sorted(conf.items()))}" + (f"; 불일치 {mism[:10]}" if mism else ""), "result")
# ── Cedar ──
cdir = OUT / "cedar"; conv = T.convert("bird_acl", cdir, spec=SPEC)
okv, vmsg = CE.validate(a.cedar, cdir / "bird_acl.cedar", cdir / "bird_acl.cedarschema")
coords = [(r, at, 3, "none", "outside") for r in pol.roles for at in pol.attrs]
dec = CE.authorize(a.cedar, cdir / "bird_acl.cedar", cdir / "bird_acl.cedarschema", cdir / "bird_acl.entities.json", coords)
cgrid = {(c[0], c[1]): x[0] == "ALLOW" for c, x in zip(coords, dec)}; cerr = sum(x[0] == "ERROR" for x in dec)
cdis = sum(cgrid[(r, at)] != eng(r, at) for r, at, *_ in coords)
gate("C1 Cedar 정책 검증 통과, 좌표 220개(역할 4 × 열 55) 판정 오류 0, 엔진의 항목 판정과 일치", okv and cerr == 0 and cdis == 0 and conv["permit"] == 127, f"permit {conv['permit']}문장, 허용 {sum(cgrid.values())}, 엔진과 불일치 {cdis}")
cm = sum(decide(lambda role, attr: cgrid[(role, attr)], r["user"], r["qid"]) != r["permit"] for r in R)
gate("C2 Cedar 판정으로 낸 질의 판정 = 정답, 280건", cm == 0, f"{280 - cm}/280", "result")
# ── 대조 실험: 칸 하나 삭제 ──
rng = random.Random(SEED); keys = sorted(pol.cells); muts = rng.sample(keys, 30); nc = []
for role, attr in muts:
    f = lambda r_, a_, miss=(role, attr): (r_, a_) != miss and eng(r_, a_)
    bad = [r["qid"] for r in R if decide(f, r["user"], r["qid"]) != r["permit"]]
    used = sum(1 for r in R if r["user"] == role and r["permit"] and any(c and f"{t}.{c}" == attr for t, c in refs[r["qid"]]))
    nc.append(dict(role=role, attr=attr, mismatches=len(bad), permitted_queries_using_cell=used, detected=int(bool(bad))))
with open(OUT / "negative_control.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(nc[0]), lineterminator="\n"); w.writeheader(); w.writerows(nc)
det = sum(x["detected"] for x in nc); silent_used = sum(1 for x in nc if not x["detected"] and x["permitted_queries_using_cell"])
gate("N1 대조 실험: 허용된 질의가 쓰는 칸을 지우면 정답과 어긋난다 (못 잡은 변이는 모두 어떤 허용 질의도 쓰지 않는 칸)", silent_used == 0, f"변이 30개 중 불일치가 생긴 것 {det}, 생기지 않은 것 {30 - det} (그 칸을 쓰는 허용 질의 0개)")
used_cells = {(r["user"], f"{t}.{c}") for r in R if r["permit"] for t, c in refs[r["qid"]] if c}
summary = dict(table=meta, truth=dict(permit=sum(r["permit"] for r in R), deny=sum(not r["permit"] for r in R)), engine_match=280 - len(mism), mismatches=mism, confusion={" / ".join(k): v for k, v in sorted(conf.items())},
               by_user={u: dict(truth_permit=dist[(u[-1], True)], engine_permit=sum(1 for x in rows if x["user"] == u and x["engine"] == "PERMIT")) for u in pol.roles},
               column_refs=dict(total=sum(len(v) for v in refs.values()), bare_table_refs=bare, per_query_min=min(len(v) for v in refs.values()), per_query_max=max(len(v) for v in refs.values())),
               cells_exercised_by_permitted_queries=f"{len(used_cells)}/127", cedar=dict(permit_statements=conv["permit"], coords=len(coords), allow=sum(cgrid.values()), query_match=280 - cm),
               negative_control=dict(mutations=30, detected=det, undetected_unused=30 - det), seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E9_bird_acl", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": SEED, "seed_use": "대조 실험의 변이 30개 선택", "model": None,
           "source": "https://github.com/klisura-code/LLM-Access-Control-Datasets (MIT), BIRD-ACL 중 db_id=financial 280건", "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("data/external/bird_acl/bird_acl_financial.jsonl", "data/external/bird_acl/financial_policy.sql", "data/external/bird_acl/financial_schema_ddl.sql",
                      "data/queries/bird_financial/bird_financial_dev.json", "data/raw/bird_financial/financial.sqlite", "spec/bird_acl/policy_cell.csv", "spec/bird_acl/policy_rules.json", "spec/bird_acl/policy_attr.csv")},
           "code": {p: sha(ROOT / p) for p in ("tools/bird_acl_to_table.py", "engine/decide/core.py", "engine/decide/policy.py", "baselines/cedar/table_to_cedar.py", "baselines/cedar/cedar_eval.py", "experiments/E9_bird_acl/run.py")},
           "versions": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E9:", "전부 통과" if ok else "게이트 실패 — 고치지 않고 보고", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
