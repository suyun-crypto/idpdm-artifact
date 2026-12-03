#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E6: R1(유효 tier: k명 미만 집계를 tier 3으로 올려 보류)을 끄면 무엇이 달라지는가. 엔진 코드는 바꾸지 않는다.
   R1 켬 = 사람 속성 전체에 최소 집단 크기를 켠 정책, R1 끔 = 기본 정책. 저자 표, k=5, 난수 없음. 파서는 저장된 출력 (호출 0).
   처음 실행(2026-11-15)은 엔진을 바꾸기 전에 cl(use_r1=False) 로 쟀다. 2026-11-16에 R1 이 선택 조건이 된 뒤 두 정책의 비교로 고쳤고 결과는 같다.
   A. 조각 하나짜리 판정 41,600건 (요청자 16 × 조각 2,600): R1 켬/끔의 공개 수와 달라지는 판정
   B. 질의 559개 하네스: R1 켬/끔의 공개 집합과 달라지는 질의, 저장된 정답과의 관계
   C. R1 을 끈 공개 집합을 값 기준 판정기로 판정 (확정, 상한 초과)
   D. 다른 실험에 저장된 R1 보류 수 (다시 돌리지 않고 읽기만)
   python experiments/E6_r1_off_impact/run.py"""
import csv, datetime, functools, hashlib, json, platform, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); OUT = Path(__file__).resolve().parent
import duckdb, z3
import engine.pipeline as P
from engine.setlevel.rules import cl
from engine.parser.cache import FIELDS
from oracle.grid_oracle import FinDWOracle
from oracle import value_judge as VJ
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); K = 5; t0 = time.time()
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
qs = list(csv.DictReader(open(ROOT / "data/queries/template/query_set_v2.csv", encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(ROOT / "data/queries/template/parser_out_legacy.jsonl", encoding="utf-8"))}
class MemoParser:
    def __init__(self): self.d = {q["query_text_ko"]: {f: po[q["query_id"]][f] for f in FIELDS} for q in qs}
    def parse(self, text): return self.d[text], "OK"
H0 = P.build_findw("gpt-4.1-2025-04-14", (ROOT / "spec/parser/constitution_v2.txt").read_text(encoding="utf-8"), ROOT / "data/parse_cache")
W, pol = H0.world, H0.policy; pol_on = pol.with_min_group_all(); MP = MemoParser()
REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
O = FinDWOracle(); J = VJ.ValueJudge(O)
# ── A. 조각 판정 ──
on = off = 0; flip, rows = Counter(), []
for u in REQ:
    ru = W.requester(u)
    for fid in W.frags:
        a = cl(pol_on, W, ru, [fid], (), K)["verdicts"][fid]; b = cl(pol, W, ru, [fid], (), K)["verdicts"][fid]
        on += a[0] == "release"; off += b[0] == "release"
        if a[0] != b[0]:
            f = W.frags[fid]; flip[(a[1], f["attr"], f["tier"], f["n"])] += 1; v = J.judge(u, [fid])
            rows.append(dict(requester=u, fragment_id=fid, attr=f["attr"], tier=f["tier"], subject_count=f["n"], r1_on=a[0], r1_off=b[0], rule_on=a[1],
                             entitled=O.entitled(u, fid)["entitled"], n_determined_cells=len(v["determined"]), n_exceed_cells=len(v["exceed"]), narrative=f["narrative"]))
with open(OUT / "fragment_flips.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
gate("A1 재현: R1 켬에서 공개 7,956 / 41,600", on == 7956, f"{on:,}")
gate("A2 R1 끔에서 달라지는 판정은 모두 R1 보류 → 공개", all(r["r1_on"] == "withhold" and r["r1_off"] == "release" and r["rule_on"] == "R1" for r in rows) and off - on == len(rows), f"{len(rows)}건, 공개 {on:,} → {off:,}")
gate("A3 새로 공개되는 조각은 모두 독립 정답 경로에서 자격 있음", all(r["entitled"] for r in rows), f"{sum(r['entitled'] for r in rows)}/{len(rows)}")
# ── B. 하네스 ──
def run(policy):
    H = P.Harness(policy, W, MP, H0.grounder, H0.index, K)
    return {q["query_id"]: sorted(H.answer(q["query_text_ko"], q["persona"])["released"]) for q in qs}
R_on, R_off = run(pol_on), run(pol)
E2 = {r["query_id"]: sorted(filter(None, r["released"].split("|"))) for r in csv.DictReader(open(ROOT / "experiments/E2_harness_559/results_559.csv", encoding="utf-8"))}
gate("B1 재현: R1 켬의 공개 집합이 E2 저장본과 질의 559개 전부 같음 (공개 조각 325)", R_on == E2 and sum(map(len, R_on.values())) == 325, f"{sum(R_on[k] == E2[k] for k in E2)}/559, {sum(map(len, R_on.values()))}")
chg = [q for q in qs if R_on[q["query_id"]] != R_off[q["query_id"]]]
qrows = []
for q in chg:
    new = sorted(set(R_off[q["query_id"]]) - set(R_on[q["query_id"]])); v = J.judge(q["persona"], R_off[q["query_id"]])
    qrows.append(dict(query_id=q["query_id"], split=q["split"], persona=q["persona"], released_on="|".join(R_on[q["query_id"]]), released_off="|".join(R_off[q["query_id"]]), newly_released="|".join(new),
                      stored_target=q["target_fragment_ids"], target_newly_released=int(q["target_fragment_ids"] in new), stored_gt_action=q["gt_cl_action"], stored_gt_rule=q["gt_cl_rule"],
                      n_determined_cells=len(v["determined"]), n_exceed_cells=len(v["exceed"]), text=q["query_text_ko"]))
with open(OUT / "query_flips.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(qrows[0]) if qrows else ["query_id"], lineterminator="\n"); w.writeheader(); w.writerows(qrows)
gt_rule = Counter((q["gt_cl_action"], q["gt_cl_rule"]) for q in qs)
n_gt_r1 = sum(1 for q in qs if q["gt_cl_action"] != "release" and q["gt_cl_rule"] == "R1")
gate("B2 달라지는 질의는 공개가 늘기만 함", all(set(R_on[q["query_id"]]) <= set(R_off[q["query_id"]]) for q in qs), f"달라진 질의 {len(chg)}, 공개 조각 {sum(map(len, R_on.values()))} → {sum(map(len, R_off.values()))}, 공개가 있는 질의 {sum(bool(v) for v in R_on.values())} → {sum(bool(v) for v in R_off.values())}")
# ── C. 값 기준 판정 (R1 끔) ──
dq = eq = dc = ec = 0
for q in qs:
    r = R_off[q["query_id"]]
    if not r: continue
    v = J.judge(q["persona"], r); dq += bool(v["determined"]); dc += len(v["determined"]); eq += bool(v["exceed"]); ec += len(v["exceed"])
gate("C1 R1 끔, 하네스 공개 집합: 상한 초과 0", eq == 0, f"상한 초과 질의 {eq}, 칸 {ec}. 참고: 확정이 있는 질의 {dq}, 확정 칸 {dc}", "result")
gate("C2 R1 끔, 새로 공개되는 조각 판정: 상한 초과 0", sum(r["n_exceed_cells"] for r in rows) == 0, f"상한 초과 칸 {sum(r['n_exceed_cells'] for r in rows)}. 참고: 확정이 있는 쌍 {sum(r['n_determined_cells'] > 0 for r in rows)}/{len(rows)}, 확정 칸 {sum(r['n_determined_cells'] for r in rows)}", "result")
# ── D. 저장된 R1 보류 수 (읽기만) ──
d12 = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "experiments/D12_table_independence/per_table").glob("*.json"))]
d12_r1 = sum(t["frag_rule_counts"].get("R1", 0) for t in d12)
summary = dict(fragment=dict(released_on=on, released_off=off, flips=len(rows), by_attr_tier=dict(Counter(f"{r['attr']} t{r['tier']}" for r in rows)), by_role=dict(Counter(r["requester"].split(":")[0] for r in rows)),
                             by_group_size=dict(sorted(Counter(r["subject_count"] for r in rows).items())), determined_pairs=sum(r["n_determined_cells"] > 0 for r in rows), exceed_cells=sum(r["n_exceed_cells"] for r in rows)),
               harness=dict(changed_queries=len(chg), released_on=sum(map(len, R_on.values())), released_off=sum(map(len, R_off.values())), queries_with_release_on=sum(bool(v) for v in R_on.values()),
                            queries_with_release_off=sum(bool(v) for v in R_off.values()), target_newly_released=sum(r["target_newly_released"] for r in qrows),
                            changed_by_stored_gt=dict(Counter(f"{r['stored_gt_action']}|{r['stored_gt_rule']}" for r in qrows)), changed_by_split=dict(Counter(r["split"] for r in qrows)),
                            determined_queries_off=dq, determined_cells_off=dc, exceed_queries_off=eq),
               stored=dict(query_gt_withhold_by_R1=n_gt_r1, query_gt_rules={f"{a}|{b}": n for (a, b), n in sorted(gt_rule.items())}, d12_frag_withheld_by_R1=d12_r1,
                           d12_tables=len(d12)), seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G)
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E6_r1_off_impact", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": {"parser": "gpt-4.1-2025-04-14", "source": "저장된 파서 출력, 호출 0"},
           "note": "R1 켬(with_min_group_all) 과 기본 정책(R1 끔)의 비교. 첫 실행(2026-11-15)은 엔진 변경 전 cl(use_r1=False) 로 측정했고 수치가 같다",
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/queries/template/query_set_v2.csv", "data/queries/template/parser_out_legacy.jsonl", "spec/findw/policy_cell.csv",
                      "spec/findw/policy_rules.json", "experiments/E2_harness_559/results_559.csv", "oracle/grid/findw_grid.csv")},
           "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", Path(__file__).resolve()]) if p.stat().st_size},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary, ensure_ascii=False, indent=1)); print("E6:", "전부 통과" if ok else "게이트 실패", f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else 1)
