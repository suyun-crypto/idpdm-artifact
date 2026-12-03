#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E5: D12의 권한표 39개에서 공개 집합을 값 기준 누출 판정기(oracle/value_judge.py)로 재판정한다. 난수 없음.
   D12는 표별 건수만 저장했으므로 공개 집합을 다시 만든다. 표는 D12가 저장한 것(experiments/D12_table_independence/tables)을 그대로 읽는다.
   표마다:
     a. 표 파일의 sha256 이 D12 저장값과 같은가
     b. 자격의 근거: 좌표 4,536개를 Cedar 판정기로 판정 (허용 수가 D12 저장값과 같은가). 엔진의 항목 판정과도 대조
     c. 질의 559개를 하네스에 넣어 공개 집합을 얻고 (공개 조각 수가 D12 저장값과 같은가), (요청자, 공개 집합) 단위로 판정
     d. 조각 하나짜리 공개 전수 (요청자 16 × 조각 2,600 중 엔진이 공개한 것. 수가 D12 저장값과 같은가) 를 판정
   이어 돌리기: per_table/<표>.json 이 있으면 건너뛴다.
   python experiments/E5_value_judge_d12/run.py --cedar <cedar> [--max-seconds 150]"""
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
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--max-seconds", type=float, default=150); a = ap.parse_args()
t0 = time.time(); sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); SEED, K = 20261115, 5
D12 = ROOT / "experiments/D12_table_independence"; TAB = D12 / "tables"; PER = OUT / "per_table"; PER.mkdir(exist_ok=True)
plan = GT.plan(SEED); SCHEMA = 2   # 2: 확정과 상한 초과를 나눠 기록 (2026-11-15 저녁)
stored = {n: json.loads((D12 / "per_table" / f"{n}.json").read_text(encoding="utf-8")) for n, _ in plan}
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = None
for name, kw in plan:
    if (PER / f"{name}.json").exists() and json.loads((PER / f"{name}.json").read_text(encoding="utf-8")).get("schema") == SCHEMA: continue
    if time.time() - t0 > a.max_seconds: break
    if H0 is None:
        H0 = build_findw("gpt-4.1-2025-04-14", (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache"); MP = MemoParser()
        W = H0.world; REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
        J = VJ.ValueJudge(FinDWOracle())
    t1 = time.time(); d = TAB / name; pol = load_policy(d).with_min_group_all(); S = stored[name]   # (이 실험은 R1 켬, 즉 legacy 엔진과 같은 동작으로 수행했다. 2026-11-16부터 R1은 선택 조건이고 기본은 끔이라, 재현을 위해 사람 속성 전체에 최소 집단 크기를 켠 정책으로 돌린다)
    sha_ok = all(sha(d / fn) == S["table_sha256"][fn] for fn in ("policy_cell.csv", "policy_rules.json")) and sha(d / "cedar/findw.cedar") == S["cedar_policy_sha256"]
    grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]   # 4,536개 전부 ('허용된 값의 귀결'에 모든 조각의 자격이 필요)
    dec = CE.authorize(a.cedar, d / "cedar/findw.cedar", d / "cedar/findw.cedarschema", d / "cedar/findw.entities.json", coords)
    allow = [x[0] == "ALLOW" for x in dec]; err = sum(x[0] == "ERROR" for x in dec)
    disagree = sum(1 for g, al in zip(grid, allow) if bool(g["permit"]) != al)
    O = FinDWOracle(spec=d, grid=DictGrid({c: al for c, al in zip(coords, allow)}, srel_alias={"same_unit": "other"}))
    J.set_oracle(O)
    # c. 하네스
    Ht = Harness(pol, W, MP, H0.grounder, H0.index, K)
    n_rel = q_rel = q_leak = q_cells = q_exc = q_exc_cells = s_exc = s_exc_cells = 0; q_by, q_mech, q_small, rows = Counter(), Counter(), Counter(), []
    for q in qs:
        r = Ht.answer(q["query_text_ko"], q["persona"])
        if not r["released"]: continue
        fids = sorted(r["released"]); q_rel += 1; n_rel += len(fids)
        v = J.judge(q["persona"], fids)
        for f, n in v["small"]:
            if 2 <= n < K: q_small[n] += 1
        q_exc += bool(v["exceed"]); q_exc_cells += len(v["exceed"])
        if v["determined"]:
            q_leak += 1; q_cells += len(v["determined"]); q_mech.update(set(v["mech"].values()))
            for f in fids: q_by[f"{q['persona'].split(':')[0]}|{J.frags[f]['attr']}|t{J.frags[f]['tier']}"] += 1
            rows.append(dict(table=name, unit="query", id=q["query_id"], requester=q["persona"], released="|".join(fids), mechanism="|".join(sorted(set(v["mech"].values()))),
                             n_leaked_cells=len(v["determined"]), n_exceed_cells=len(v["exceed"]), leaked_cells=";".join(f"{c}:{s}" for c, s in v["determined"][:12])))
    # d. 조각 하나짜리 전수
    s_rel = s_leak = s_cells = 0; s_by, s_mech, s_col, s_small = Counter(), Counter(), Counter(), Counter()
    for u in REQ:
        ru = W.requester(u)
        for fid in W.frags:
            if cl(pol, W, ru, [fid], (), K)["verdicts"][fid][0] != "release": continue
            s_rel += 1; v = J.judge(u, [fid])
            for f, n in v["small"]:
                if 2 <= n < K: s_small[n] += 1
            s_exc += bool(v["exceed"]); s_exc_cells += len(v["exceed"])
            if v["determined"]:
                s_leak += 1; s_cells += len(v["determined"]); f = J.frags[fid]; mm = "|".join(sorted(set(v["mech"].values())))
                s_by[f"{f['attr']}|t{f['tier']}"] += 1; s_mech[mm] += 1; s_col[f"{f['attr']}→{v['determined'][0][0]}"] += 1
                rows.append(dict(table=name, unit="fragment", id=fid, requester=u, released=fid, mechanism=mm, n_leaked_cells=len(v["determined"]), n_exceed_cells=len(v["exceed"]),
                                 leaked_cells=";".join(f"{c}:{s}" for c, s in v["determined"][:12])))
    res = dict(schema=SCHEMA, q_exceed_queries=q_exc, q_exceed_cells=q_exc_cells, s_exceed_pairs=s_exc, s_exceed_cells=s_exc_cells, table=name, kind=S["kind"], cells=S["cells"], table_sha_ok=sha_ok, coords=len(coords), cedar_allow=sum(allow), stored_cedar_allow=S["cedar_allow"], cedar_errors=err, engine_cedar_disagree=disagree,
               queries=len(qs), queries_with_release=q_rel, harness_released=n_rel, stored_harness_released=S["harness_released"], stored_queries_with_release=S["queries_with_release"],
               q_leak_queries=q_leak, q_leaked_cells=q_cells, q_leak_by=dict(q_by), q_mechanism=dict(q_mech), q_small_unknown_groups=dict(q_small),
               frag_released=s_rel, stored_frag_released=S["frag_released"], s_leak_pairs=s_leak, s_leaked_cells=s_cells, s_leak_by=dict(s_by), s_mechanism=dict(s_mech),
               s_leak_attr_to_col=dict(s_col), s_small_unknown_groups=dict(s_small), seconds=round(time.time() - t1, 1))
    with open(PER / f"{name}.leaks.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["table", "unit", "id", "requester", "released", "mechanism", "n_leaked_cells", "n_exceed_cells", "leaked_cells"], lineterminator="\n"); w.writeheader(); w.writerows(rows)
    (PER / f"{name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name}: 하네스 공개 {n_rel} (저장 {S['harness_released']}) 확정 질의 {q_leak} 초과 {q_exc} | 전수 공개 {s_rel} (저장 {S['frag_released']}) 확정 쌍 {s_leak} 초과 {s_exc} {dict(s_mech)} ({time.time()-t1:.0f}s)", flush=True)
done = [x for x in (json.loads((PER / f"{n}.json").read_text(encoding="utf-8")) for n, _ in plan if (PER / f"{n}.json").exists()) if x.get("schema") == SCHEMA]
print(f"완료 {len(done)}/{len(plan)}", flush=True)
if len(done) < len(plan): sys.exit(2)
cols = ["table", "kind", "cells", "cedar_allow", "engine_cedar_disagree", "queries_with_release", "harness_released", "q_exceed_queries", "q_exceed_cells", "q_leak_queries", "q_leaked_cells", "frag_released", "s_exceed_pairs", "s_exceed_cells", "s_leak_pairs", "s_leaked_cells"]
with open(OUT / "summary.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols + ["s_homogeneous", "s_single", "s_other", "q_small_groups", "s_small_groups"], lineterminator="\n"); w.writeheader()
    for r in done:
        sm = r["s_mechanism"]
        w.writerow({**{c: r[c] for c in cols}, "s_homogeneous": sm.get("homogeneous", 0), "s_single": sm.get("single", 0), "s_other": sum(v for k, v in sm.items() if k not in ("homogeneous", "single")),
                    "q_small_groups": sum(r["q_small_unknown_groups"].values()), "s_small_groups": sum(r["s_small_unknown_groups"].values())})
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
S_ = lambda k: sum(r[k] for r in done)
def tot(k):
    c = Counter()
    for r in done: c.update(r[k])
    return dict(sorted(c.items()))
gate("V1 표 39개, 표와 Cedar 정책의 sha256 이 D12 저장값과 같음", len(done) == 39 and all(r["table_sha_ok"] for r in done), f"{sum(r['table_sha_ok'] for r in done)}/39")
gate("V2 D12 재현 (Cedar): 좌표 판정 오류 0, 엔진과 전건 일치, 표별 허용 수가 저장값과 같음 (합계 51,540)", S_("cedar_errors") == 0 and S_("engine_cedar_disagree") == 0 and all(r["cedar_allow"] == r["stored_cedar_allow"] for r in done) and S_("cedar_allow") == 51540,
     f"{S_('coords') - S_('engine_cedar_disagree'):,}/{S_('coords'):,}, 허용 {S_('cedar_allow'):,}")
gate("V3 D12 재현 (하네스): 표별 공개 조각 수와 공개가 있는 질의 수가 저장값과 같음, 합계 7,401",
     all(r["harness_released"] == r["stored_harness_released"] and r["queries_with_release"] == r["stored_queries_with_release"] for r in done) and S_("harness_released") == 7401, f"{S_('harness_released'):,}, 질의 {S_('queries_with_release'):,}")
gate("V4 D12 재현 (조각 판정): 표별 공개 수가 저장값과 같음, 합계 212,772", all(r["frag_released"] == r["stored_frag_released"] for r in done) and S_("frag_released") == 212772, f"{S_('frag_released'):,}")
nq = sum(1 for r in done if r["q_leak_queries"]); ns = sum(1 for r in done if r["s_leak_pairs"])
gate("R1 하네스 공개 집합: 상한 초과 0", S_("q_exceed_queries") == 0, f"상한 초과 질의 {S_('q_exceed_queries'):,}/{S_('queries_with_release'):,}, 칸 {S_('q_exceed_cells'):,}. 참고: 확정이 있는 질의 {S_('q_leak_queries'):,} (표 {nq}/39), 확정 칸 {S_('q_leaked_cells'):,}; 경로 {tot('q_mechanism')}", "result")
gate("R2 조각 하나짜리 공개 전수: 상한 초과 0", S_("s_exceed_pairs") == 0, f"상한 초과 쌍 {S_('s_exceed_pairs'):,}/{S_('frag_released'):,}, 칸 {S_('s_exceed_cells'):,}. 참고: 확정이 있는 쌍 {S_('s_leak_pairs'):,} (표 {ns}/39), 확정 칸 {S_('s_leaked_cells'):,}; 경로 {tot('s_mechanism')}", "result")
au = next(r for r in done if r["kind"] == "author")
gate("V5 대조군: 저자 표의 결과가 E4와 같음 (확정이 있는 질의 9, 전수에서 확정이 있는 쌍 72)", au["q_leak_queries"] == 9 and au["s_leak_pairs"] == 72, f"{au['q_leak_queries']}, {au['s_leak_pairs']}")
ok = all(g[1] for g in G); ok_check = all(g[1] for g in G if g[3] == "check")
by_kind = {}
for r in done:
    k = r["kind"] if r["kind"] != "random" else "random"; b = by_kind.setdefault(k, Counter())
    b.update(dict(tables=1, harness_released=r["harness_released"], q_leak_queries=r["q_leak_queries"], frag_released=r["frag_released"], s_leak_pairs=r["s_leak_pairs"]))
json.dump(dict(note="q_leak·s_leak 로 시작하는 항목과 파일 이름의 leaks 는 '확정된 칸이 있는 것'을 뜻한다. 상한 초과는 exceed 항목이다.",
               exceed=dict(q_exceed_queries=S_("q_exceed_queries"), q_exceed_cells=S_("q_exceed_cells"), s_exceed_pairs=S_("s_exceed_pairs"), s_exceed_cells=S_("s_exceed_cells")),
               totals=dict(tables=len(done), harness_released=S_("harness_released"), queries_with_release=S_("queries_with_release"), q_leak_queries=S_("q_leak_queries"), q_leaked_cells=S_("q_leaked_cells"),
                           tables_with_q_leak=nq, frag_released=S_("frag_released"), s_leak_pairs=S_("s_leak_pairs"), s_leaked_cells=S_("s_leaked_cells"), tables_with_s_leak=ns),
               q_mechanism=tot("q_mechanism"), s_mechanism=tot("s_mechanism"), q_leak_by=tot("q_leak_by"), s_leak_by=tot("s_leak_by"), s_leak_attr_to_col=tot("s_leak_attr_to_col"),
               q_small_unknown_groups=tot("q_small_unknown_groups"), s_small_unknown_groups=tot("s_small_unknown_groups"), by_kind={k: dict(v) for k, v in by_kind.items()}),
          open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok, "checks_pass": ok_check,
           "note": "kind=check 는 재현과 판정기의 점검, kind=result 는 '상한 초과 0'이라는 결과 주장. 확정 건수는 참고로 detail 에 적는다."},
          open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E5_value_judge_d12", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "seed_note": "난수 없음. 표는 D12(시드 20261115 + 표 번호)가 만든 것을 읽는다", "k": K,
           "k_use": "판정에는 쓰지 않음. 엔진 실행과 보조 지표에만 사용", "model": {"parser": "gpt-4.1-2025-04-14", "source": "저장된 파서 출력, 호출 0"},
           "cedar_binary_sha256": sha(a.cedar), "cedar_version": "cedar-policy-cli 4.14.1",
           "definition": {"classification": "자격 있는 조각 하나로 확정되는 칸은 허용된 값의 귀결. 그 밖의 확정이 상한 초과 (2026-11-15 저녁 채택)", "membership_known": True, "domain": "금액 ≥ 0 실수, 횟수 ≥ 0 정수, 부실 0/1, 상한 없음; 계좌 잔액은 하한 없음", "excluded_attrs": ["RS", "SC"]},
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/raw/bird_financial/financial.sqlite", "data/queries/template/query_set_v2.csv",
                      "data/queries/template/parser_out_legacy.jsonl", "experiments/D12_table_independence/summary.csv")},
           "tables": {r["table"]: stored[r["table"]]["table_sha256"] for r in done},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", ROOT / "baselines/cedar/cedar_eval.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("E5:", "전부 통과" if ok else ("점검 게이트 통과, 결과 게이트 실패 (상한 초과 발견)" if ok_check else "점검 게이트 실패 — 중단")); sys.exit(0 if ok else (3 if ok_check else 1))
