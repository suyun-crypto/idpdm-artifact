#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E8: 권한표 39개(D12가 만든 표)를 기본 정책(R1 끔, 2026-11-16)으로 다시 돌린다. D12와 E5는 R1 을 켠 실행이다. 난수 없음.
   표마다:
     a. 표와 Cedar 정책의 sha256 이 D12 저장값과 같은가, 표에 최소 집단 크기 조건이 없는가
     b. 좌표 4,536개를 Cedar 판정기로 판정 (허용 수가 D12 저장값과 같은가, 엔진의 항목 판정과 일치하는가). 이 판정이 그 표의 독립 정답이다
     c. 질의 559개 하네스: 공개된 조각이 모두 자격 있는가 (Cedar + 분류·일반 직원 규칙), 값 기준 판정 (확정, 상한 초과)
     d. 조각 하나짜리 판정 41,600건: 공개 수 = D12 저장 공개 수 + D12 저장 R1 보류 수 인가, 공개가 모두 자격 있는가, 불변식 단언, 값 기준 판정
   이어 돌리기: per_table/<표>.json 이 있으면 건너뛴다.
   python experiments/E8_tables_default_policy/run.py --cedar <cedar> [--max-seconds 140]"""
import argparse, csv, datetime, hashlib, json, platform, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
import duckdb, z3
import cedar_eval as CE, gen_tables as GT
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.pipeline import build_findw, Harness
from engine.parser.cache import FIELDS
from oracle.grid_oracle import DictGrid, FinDWOracle, FinDWSmallGroup
from oracle import value_judge as VJ
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--max-seconds", type=float, default=140); a = ap.parse_args()
t0 = time.time(); sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); SEED, K = 20261115, 5
D12 = ROOT / "experiments/D12_table_independence"; TAB = D12 / "tables"; PER = OUT / "per_table"; PER.mkdir(exist_ok=True)
plan = GT.plan(SEED)
stored = {n: json.loads((D12 / "per_table" / f"{n}.json").read_text(encoding="utf-8")) for n, _ in plan}
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = None
for name, kw in plan:
    if (PER / f"{name}.json").exists(): continue
    if time.time() - t0 > a.max_seconds: break
    if H0 is None:
        H0 = build_findw("gpt-4.1-2025-04-14", (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache"); MP = MemoParser()
        W = H0.world; REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
        J = VJ.ValueJudge(FinDWOracle())
    t1 = time.time(); d = TAB / name; pol = load_policy(d); S = stored[name]      # 기본 정책: 표에 min_group_size 가 없다 → R1 끔
    sha_ok = all(sha(d / fn) == S["table_sha256"][fn] for fn in ("policy_cell.csv", "policy_rules.json")) and sha(d / "cedar/findw.cedar") == S["cedar_policy_sha256"]
    grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, d / "cedar/findw.cedar", d / "cedar/findw.cedarschema", d / "cedar/findw.entities.json", coords)
    allow = [x[0] == "ALLOW" for x in dec]; err = sum(x[0] == "ERROR" for x in dec)
    disagree = sum(1 for g, al in zip(grid, allow) if bool(g["permit"]) != al)
    O = FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"})); SG = FinDWSmallGroup(O, spec=d)
    J.set_oracle(O)
    Ht = Harness(pol, W, MP, H0.grounder, H0.index, K)
    q = dict(rel=0, q_rel=0, unent=0, small=0, det_q=0, det_c=0, exc_q=0, exc_c=0)
    for x in qs:
        r = Ht.answer(x["query_text_ko"], x["persona"])
        if not r["released"]: continue
        fids = sorted(r["released"]); q["q_rel"] += 1; q["rel"] += len(fids)
        q["unent"] += sum(not O.entitled(x["persona"], f)["entitled"] for f in fids); q["small"] += sum(SG.flag(x["persona"], f, K) for f in fids)
        v = J.judge(x["persona"], fids); q["det_q"] += bool(v["determined"]); q["det_c"] += len(v["determined"]); q["exc_q"] += bool(v["exceed"]); q["exc_c"] += len(v["exceed"])
    s = dict(rel=0, unent=0, inv=0, det=0, exc=0, ent_total=0); rules = Counter()
    for u in REQ:
        ru = W.requester(u)
        for fid in W.frags:
            e = O.entitled(u, fid)["entitled"]; s["ent_total"] += e
            try: vd = cl(pol, W, ru, [fid], (), K)["verdicts"][fid]
            except AssertionError: s["inv"] += 1; continue
            rules[vd[1] if vd[0] == "withhold" else "release"] += 1
            if vd[0] != "release": continue
            s["rel"] += 1; s["unent"] += not e; v = J.judge(u, [fid]); s["det"] += bool(v["determined"]); s["exc"] += bool(v["exceed"])
    res = dict(table=name, kind=S["kind"], cells=S["cells"], table_sha_ok=sha_ok, min_group_size=pol.min_group_size, coords=len(coords), cedar_allow=sum(allow), stored_cedar_allow=S["cedar_allow"],
               cedar_errors=err, engine_cedar_disagree=disagree, queries=len(qs), queries_with_release=q["q_rel"], harness_released=q["rel"], r1_on_harness_released=S["harness_released"],
               unentitled_released=q["unent"], small_group_released=q["small"], q_determined_queries=q["det_q"], q_determined_cells=q["det_c"], q_exceed_queries=q["exc_q"], q_exceed_cells=q["exc_c"],
               frag_decisions=len(REQ) * len(W.frags), frag_released=s["rel"], r1_on_frag_released=S["frag_released"], r1_on_frag_withheld_by_r1=S["frag_rule_counts"].get("R1", 0),
               frag_entitled_pairs=s["ent_total"], frag_unentitled_released=s["unent"], invariant_failures=s["inv"], frag_rule_counts=dict(rules), s_determined_pairs=s["det"], s_exceed_pairs=s["exc"],
               seconds=round(time.time() - t1, 1))
    (PER / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name}: 하네스 공개 {q['rel']} (R1 켬 {S['harness_released']}) 무자격 {q['unent']} 초과 {q['exc_q']} | 조각 공개 {s['rel']} (예상 {S['frag_released'] + S['frag_rule_counts'].get('R1', 0)}) 무자격 {s['unent']} 초과 {s['exc']} ({time.time()-t1:.0f}s)", flush=True)
done = [json.loads((PER / f"{n}.json").read_text(encoding="utf-8")) for n, _ in plan if (PER / f"{n}.json").exists()]
print(f"완료 {len(done)}/{len(plan)}", flush=True)
if len(done) < len(plan): sys.exit(2)
cols = ["table", "kind", "cells", "cedar_allow", "engine_cedar_disagree", "queries_with_release", "harness_released", "r1_on_harness_released", "unentitled_released", "small_group_released",
        "q_determined_queries", "q_exceed_queries", "frag_released", "r1_on_frag_released", "frag_entitled_pairs", "frag_unentitled_released", "invariant_failures", "s_determined_pairs", "s_exceed_pairs"]
with open(OUT / "summary.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore"); w.writeheader(); w.writerows(done)
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
S_ = lambda k: sum(r[k] for r in done)
gate("T1 표 39개, sha256 이 D12 저장값과 같고 최소 집단 크기 조건 없음 (R1 끔)", len(done) == 39 and all(r["table_sha_ok"] and r["min_group_size"] == {} for r in done), f"{sum(r['table_sha_ok'] for r in done)}/39")
gate("T2 Cedar: 판정 오류 0, 표별 허용 수가 D12 저장값과 같음 (합계 51,540), 엔진의 항목 판정과 전건 일치", S_("cedar_errors") == 0 and S_("engine_cedar_disagree") == 0 and all(r["cedar_allow"] == r["stored_cedar_allow"] for r in done) and S_("cedar_allow") == 51540,
     f"{S_('coords') - S_('engine_cedar_disagree'):,}/{S_('coords'):,}, 허용 {S_('cedar_allow'):,}")
gate("T3 조각 판정: 공개 수 = R1 켬의 공개 수 + R1 보류 수 (표별), 불변식 단언 실패 0", all(r["frag_released"] == r["r1_on_frag_released"] + r["r1_on_frag_withheld_by_r1"] for r in done) and S_("invariant_failures") == 0,
     f"공개 {S_('r1_on_frag_released'):,} → {S_('frag_released'):,} / {S_('frag_decisions'):,}건, 단언 실패 {S_('invariant_failures')}")
gate("T4 조각 판정: 공개가 모두 자격 있고, 자격 있는 쌍은 모두 공개 (공개 = 독립 정답)", S_("frag_unentitled_released") == 0 and all(r["frag_released"] == r["frag_entitled_pairs"] for r in done), f"무자격 공개 {S_('frag_unentitled_released')}, 자격 있는 쌍 {S_('frag_entitled_pairs'):,}", "result")
gate("T5 하네스: 자격 없는 조각 공개 0", S_("unentitled_released") == 0, f"0 / 공개 조각 {S_('harness_released'):,}개 (R1 켬 {S_('r1_on_harness_released'):,}), 공개가 있는 질의 {S_('queries_with_release'):,} / {S_('queries'):,}", "result")
gate("T6 값 기준 판정: 상한 초과 0 (하네스, 조각 판정)", S_("q_exceed_queries") == 0 and S_("s_exceed_pairs") == 0, f"하네스 {S_('q_exceed_queries')}, 조각 판정 {S_('s_exceed_pairs')}. 참고: 확정이 있는 질의 {S_('q_determined_queries'):,}, 쌍 {S_('s_determined_pairs'):,}", "result")
au = next(r for r in done if r["kind"] == "author")
gate("T7 대조군: 저자 표의 결과가 E7과 같음 (하네스 공개 348, 조각 판정 공개 8,021)", au["harness_released"] == 348 and au["frag_released"] == 8021, f"{au['harness_released']}, {au['frag_released']}")
by = {}
for r in done:
    b = by.setdefault(r["kind"], Counter()); b.update(dict(tables=1, harness_released=r["harness_released"], queries_with_release=r["queries_with_release"], frag_released=r["frag_released"], small_group_released=r["small_group_released"]))
ok = all(g[1] for g in G)
json.dump(dict(totals={k: S_(k) for k in ("coords", "cedar_allow", "queries", "queries_with_release", "harness_released", "r1_on_harness_released", "unentitled_released", "small_group_released", "q_determined_queries",
                                           "q_determined_cells", "q_exceed_queries", "frag_decisions", "frag_released", "r1_on_frag_released", "frag_unentitled_released", "invariant_failures", "s_determined_pairs", "s_exceed_pairs")},
               by_kind={k: dict(v) for k, v in by.items()}), open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E8_tables_default_policy", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "seed_note": "난수 없음. 표는 D12(시드 20261115 + 표 번호)가 만든 것을 읽는다", "k": K,
           "k_use": "결합 검사(R2)에만. R1 은 꺼져 있다", "model": {"parser": "gpt-4.1-2025-04-14", "source": "저장된 파서 출력, 호출 0"}, "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/raw/bird_financial/financial.sqlite", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl",
                      "experiments/D12_table_independence/summary.csv")}, "tables": {r["table"]: stored[r["table"]]["table_sha256"] for r in done},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "baselines/cedar/cedar_eval.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E8:", "전부 통과" if ok else "게이트 실패"); sys.exit(0 if ok else 1)
