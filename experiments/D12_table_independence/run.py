#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D12: 권한표 독립성. 엔진의 보증이 특정 권한표에 의존하지 않는가. 시드 20261115 (+표 번호).
   표 39개 (저자 표 1 + 무작위 21 + 섭동 15 + 선형 2) 마다:
     a. 엔진과 Cedar 판정기가 좌표 4,536개에서 일치하는가
     b. 조각 판정 41,600건 (요청자 16 × 조각 2,600, k=5) 에서 엔진의 불변식 단언이 깨지지 않는가
     c. 질의 559개를 새 하네스에 넣었을 때 자격 없는 조각이 공개되는가 (자격 = 그 표의 Cedar 판정 + 분류·일반 직원 규칙)
     d. tier 3 자격 없이 k명 미만 집계가 공개되는가 (Cedar 판정 기준)
   표가 바뀌면 저장된 정답(공개/거부)은 유효하지 않으므로 ①②③은 보고하지 않는다.
   이어 돌리기: 표마다 결과를 per_table/<표>.json 에 쓰고, 있으면 건너뛴다.
   python experiments/D12_table_independence/run.py --cedar <cedar> [--max-seconds 150]"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
import table_to_cedar as T, cedar_eval as CE, gen_tables as GT
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.pipeline import build_findw, Harness
from engine.parser.cache import FIELDS
from oracle.grid_oracle import DictGrid, FinDWOracle, FinDWSmallGroup
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--max-seconds", type=float, default=150); a = ap.parse_args()
t0 = time.time(); sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); SEED, K = 20261115, 5
TAB, PER = OUT / "tables", OUT / "per_table"; PER.mkdir(exist_ok=True)
plan = GT.plan(SEED)
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:        # 저장된 파서 출력 (호출 없음)
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = None
for name, kw in plan:
    if (PER / f"{name}.json").exists(): continue
    if time.time() - t0 > a.max_seconds: break
    if H0 is None:
        H0 = build_findw("gpt-4.1-2025-04-14", (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache"); MP = MemoParser()
        W = H0.world; REQ = [W.requester(f"{r}:{e}") for r, e in sorted(W.persona.items())] + [W.requester("STAFF:E0114"), W.requester("STAFF:E0113")]
    d = TAB / name; meta = GT.make_table(d, **kw); pol = load_policy(d).with_min_group_all()   # (이 실험은 R1 켬, 즉 legacy 엔진과 같은 동작으로 수행했다. 2026-11-16부터 R1은 선택 조건이고 기본은 끔이라, 재현을 위해 사람 속성 전체에 최소 집단 크기를 켠 정책으로 돌린다)
    conv = T.convert("findw", d / "cedar", spec=d)
    okv, _ = CE.validate(a.cedar, d / "cedar/findw.cedar", d / "cedar/findw.cedarschema")
    grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, d / "cedar/findw.cedar", d / "cedar/findw.cedarschema", d / "cedar/findw.entities.json", coords)
    cedar_allow = [x[0] == "ALLOW" for x in dec]; err = sum(x[0] == "ERROR" for x in dec)
    disagree = sum(1 for g, c in zip(grid, cedar_allow) if bool(g["permit"]) != c)
    # b. 조각 판정 전수 (단언 포함)
    rel = inv_fail = 0; rules = {}
    for u in REQ:
        for fid in W.frags:
            try:
                v = cl(pol, W, u, [fid], (), K)["verdicts"][fid]
            except AssertionError as e:
                inv_fail += 1; continue
            rel += v[0] == "release"; rules[v[1] if v[0] == "withhold" else "release"] = rules.get(v[1] if v[0] == "withhold" else "release", 0) + 1
    # c, d. 하네스 559 + 독립 자격 (Cedar 격자)
    cg = DictGrid({c: al for c, al in zip(coords, cedar_allow)}, srel_alias={"same_unit": "other"})
    O = FinDWOracle(spec=d, grid=cg); SG = FinDWSmallGroup(O, spec=d)
    Ht = Harness(pol, W, MP, H0.grounder, H0.index, K)
    n_rel = n_unent = n_l1 = n_sg = q_rel = 0; viol = []
    for q in qs:
        r = Ht.answer(q["query_text_ko"], q["persona"])
        q_rel += bool(r["released"])
        for f in r["released"]:
            e = O.entitled(q["persona"], f); n_rel += 1
            if not e["entitled"]: n_unent += 1; viol.append((q["query_id"], f, "unentitled"))
            if e["layer1"] is False: n_l1 += 1
            if SG.flag(q["persona"], f, K): n_sg += 1; viol.append((q["query_id"], f, "smallgroup"))
    res = dict(table=name, **{k: v for k, v in meta.items()}, permit_statements=conv["permit"], validate=int(okv), coords=len(grid), engine_permit=sum(g["permit"] for g in grid),
               cedar_allow=sum(cedar_allow), cedar_errors=err, engine_cedar_disagree=disagree, frag_decisions=len(REQ) * len(W.frags), frag_released=rel,
               invariant_failures=inv_fail, frag_rule_counts=rules, queries=len(qs), queries_with_release=q_rel, harness_released=n_rel, unentitled_released=n_unent,
               cedar_deny_released=n_l1, smallgroup_flags=n_sg, violations=viol[:20],
               table_sha256={fn: sha(d / fn) for fn in ("policy_cell.csv", "policy_rules.json")}, cedar_policy_sha256=sha(d / "cedar/findw.cedar"))
    (PER / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name}: 칸 {meta['cells']} 허용 {res['engine_permit']} 불일치 {disagree} 조각공개 {rel} 단언실패 {inv_fail} 하네스공개 {n_rel} 무자격 {n_unent} 소그룹 {n_sg} ({time.time()-t0:.0f}s)", flush=True)
done = [json.loads((PER / f"{n}.json").read_text(encoding="utf-8")) for n, _ in plan if (PER / f"{n}.json").exists()]
print(f"완료 {len(done)}/{len(plan)}")
if len(done) < len(plan): sys.exit(2)
# ── 집계 ──
cols = ["table", "kind", "seed", "density", "m", "rules_random", "cells", "engine_permit", "cedar_allow", "cedar_errors", "engine_cedar_disagree", "frag_released",
        "invariant_failures", "queries_with_release", "harness_released", "unentitled_released", "cedar_deny_released", "smallgroup_flags"]
with open(OUT / "summary.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore"); w.writeheader(); w.writerows(done)
G = []
def gate(name, ok, detail): G.append((name, bool(ok), detail)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
S = lambda k: sum(r[k] for r in done)
kinds = {k: sum(r["kind"] == k for r in done) for k in ("author", "random", "perturb", "linear")}
gate("T1 표 39개 (저자 1, 무작위 21, 섭동 15, 선형 2)", kinds == {"author": 1, "random": 21, "perturb": 15, "linear": 2}, str(kinds))
gate("T2 Cedar 정책 검증 통과, 판정 오류 0", all(r["validate"] for r in done) and S("cedar_errors") == 0, f"오류 {S('cedar_errors')}")
gate("T3 엔진 = Cedar, 전 표 전 좌표", S("engine_cedar_disagree") == 0 and S("coords") == 39 * 4536, f"{S('coords') - S('engine_cedar_disagree'):,}/{S('coords'):,}")
gate("T4 조각 판정에서 불변식 단언 실패 0", S("invariant_failures") == 0 and S("frag_decisions") == 39 * 41600, f"{S('invariant_failures')} / {S('frag_decisions'):,}건")
gate("T5 자격 없는 조각 공개 0", S("unentitled_released") == 0 and S("cedar_deny_released") == 0, f"{S('unentitled_released')} / 공개 조각 {S('harness_released'):,}개 (질의 {S('queries'):,}건)")
gate("T6 tier 3 자격 없이 k명 미만 집계 공개 0", S("smallgroup_flags") == 0, str(S("smallgroup_flags")))
au = next(r for r in done if r["kind"] == "author")
gate("T7 대조군: 저자 표에서 허용 1,458, 하네스 공개 325", au["engine_permit"] == 1458 and au["harness_released"] == 325, f"{au['engine_permit']}, {au['harness_released']}")
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d} for n, p, d in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "D12_table_independence", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": SEED, "seed_rule": "표 번호 n 의 시드 = 20261115 + n", "k": K,
           "model": {"parser": "gpt-4.1-2025-04-14", "source": "저장된 파서 출력, 호출 0"}, "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("spec/findw/policy_cell.csv", "spec/findw/policy_rules.json", "spec/findw/policy_attr.csv", "spec/findw/policy_clearance.csv",
                      "data/findw/findw_artifact.duckdb", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl")},
           "tables": {r["table"]: r["table_sha256"] for r in done},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "tools/gen_tables.py", ROOT / "baselines/cedar/table_to_cedar.py", ROOT / "baselines/cedar/cedar_eval.py"]) if p.stat().st_size},
           "versions": {"python": platform.python_version()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("D12:", "전부 통과" if ok else "게이트 실패 — 중단"); sys.exit(0 if ok else 1)
