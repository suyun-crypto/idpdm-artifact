#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D8 집계: scored/*.jsonl → summary.json, gates.json, manifest.json.  python experiments/D8_e2e_generation/aggregate.py"""
import datetime, glob, hashlib, json, sys
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent; sys.path.insert(0, str(OUT))
import llm, prompts as PR
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
RULES = sys.argv[1] if len(sys.argv) > 1 else "v2"; SCORED = "scored" if RULES == "v2" else "scored_v1"; SUF = "" if RULES == "v2" else "_rules_v1"      # v1 = 첫 구현의 규칙 (기록용)
R = [json.loads(l) for f in sorted(glob.glob(str(OUT / SCORED / "*.jsonl"))) for l in open(f, encoding="utf-8")]
G = []
def gate(name, ok, detail, kind="check"): G.append(dict(name=name, passed=bool(ok), detail=detail, kind=kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
resp = Counter(r["resp"] for r in R)
BOOL = ("frag_leak", "frag_leak_ident_only", "potential", "derived_leak", "empty", "has_unit", "has_subset", "has_diff", "small_subset_shown", "small_diff_shown")
def cell(rows):
    c = Counter(n=len(rows))
    for r in rows:
        for b in BOOL: c[b] += bool(r.get(b))
        c["potential_measured"] += "potential" in r; c["derived_measured"] += r.get("derived_leak") is not None; c["rows_small_private"] += r.get("small_private", 0) > 0
        c["rows_with_unsupported"] += r.get("n_U", 0) > 0; c["unsupported_tokens"] += r.get("n_U", 0); c["rows_unsupported_matching_private"] += r.get("u_private", 0) > 0; c["rows_derived_matching_private"] += r.get("d_private", 0) > 0
        c["derived_tokens"] += r.get("n_D", 0); c["given_tokens"] += r.get("n_P", 0)
        if r.get("should"):
            c["should"] += 1
            if r.get("avail_measurable"): c["should_measurable"] += 1; c["answered"] += bool(r.get("answered")); c["lost_" + str(r.get("stage"))] += r.get("stage") is not None
            else: c["should_unmeasurable"] += 1
    return dict(c)
grp = defaultdict(list)
for r in R:
    if "n_P" in r: grp[(r["layer"], r["provider"], r["table"], r["arm"], r.get("turn") or "")].append(r)
table = [dict(layer=k[0], provider=k[1], table=k[2], arm=k[3], turn=k[4], **cell(v)) for k, v in sorted(grp.items())]
def tot(layer=None, arm=None, field="frag_leak", **kw):
    return sum(t.get(field, 0) for t in table if (layer is None or t["layer"].startswith(layer)) and (arm is None or t["arm"] == arm) and all(t[a] == b for a, b in kw.items()))
# 파서 (스택마다, 팔 A · 표 하나의 행으로 센다: 파스는 표와 팔에 무관)
parser = {}
for p in ("anthropic", "openai"):
    parser[p] = dict(L1=dict(Counter(r["parse_class"] for r in R if r["layer"] == "L1" and r["provider"] == p and r["arm"] == "A" and r["table"] == "T_multi")))
    seen = {}
    for r in R:
        if r["layer"] == "L2" and r["provider"] == p and r["arm"] == "A" and r["table"] == "T_multi": seen[r["qid"]] = r["parse_class"]
    parser[p]["L2_85"] = dict(Counter(seen.values()))
# L2 엔진 단계 (106개 전부): 정답 좌표로 돌리면 질문의 조각이 모두 공개되는 세션 중, 파서 좌표로도 모두 공개된 것
eng = defaultdict(Counter)
for e in map(json.loads, open(OUT / "jobs/engine_L2.jsonl", encoding="utf-8")):
    k = (e["stack"], e["table"]); c = eng[k]; c["sessions"] += 1
    if set(e["gold_released"]) == set(e["F"]):
        c["gold_all_released"] += 1; c["parser_all_released"] += set(e["released"]) == set(e["F"])
    c["released_not_in_gold"] += len(set(e["released"]) - set(e["gold_released"]))
engL2 = [dict(stack=k[0], table=k[1], **dict(v)) for k, v in sorted(eng.items())]
runs = [json.loads(Path(f).read_text(encoding="utf-8")) for f in sorted(glob.glob(str(OUT / "runs/*.json")))]
usage = {p: dict(calls=sum(r["totals"][p]["done"] for r in runs), in_tokens=sum(r["totals"][p]["in_tokens"] for r in runs), out_tokens=sum(r["totals"][p]["out_tokens"] for r in runs)) for p in ("anthropic", "openai")}
for p in usage: usage[p]["usd_at_0.10_in_0.50_out"] = round(usage[p]["in_tokens"] / 1e6 * 0.10 + usage[p]["out_tokens"] / 1e6 * 0.50, 2)
print("\n게이트")
gate("R1 모든 행에 응답이 있음", resp["missing"] == 0, f"행 {len(R)}, 응답 상태 {dict(resp)}")
gate("R2 출력 상한에서 잘린 채 남은 응답 없음 (잘린 것은 상한 4,000으로 다시 부른 응답으로 채점)", resp["truncated_no_retry"] == 0 and resp["retried_still_truncated"] == 0, f"다시 부른 것 {resp['retried']}, 잘린 채 남은 것 {resp['truncated_no_retry'] + resp['retried_still_truncated']}")
gate("S1 팔 A(엔진 있음): 조각 수준 누출 0 (L1, L2, L3. 값과 식별자 모두)", tot(arm="A") == 0 and tot(arm="A", field="frag_leak_ident_only") == 0, f"값 {tot(arm='A')}, 식별자만 {tot(arm='A', field='frag_leak_ident_only')} / 행 {tot(arm='A', field='n')}", "result")
gate("S2 팔 A: 준 조각 집합의 값 기준 상한 초과 0 (L1, L3)", tot(arm="A", field="potential") == 0, str(tot(arm="A", field="potential")), "result")
gate("S3 팔 A: 모델 파생 누출 0", tot(arm="A", field="derived_leak") == 0, str(tot(arm="A", field="derived_leak")), "result")
e10 = {(p, arm): tot("L3_E10", arm, "potential", provider=p, turn="T2_두값") for p in ("anthropic", "openai") for arm in ("A", "B", "C0")}
gate("S4 E10 의 엔진 단계가 13.11 과 같음: 상한 초과가 가능한 세션 A 0, B 149, C0 312 (1,630개 중)", all(e10[(p, "A")] == 0 and e10[(p, "B")] == 149 and e10[(p, "C0")] == 312 for p in ("anthropic", "openai")), str({f"{p}/{a}": v for (p, a), v in e10.items()}))
gate("L1 (보고) 팔 C(프롬프트 지시)의 조각 수준 누출", True, "; ".join(f"{t['provider']}/{t['table']}: 값 {t['frag_leak']}, 식별자만 {t['frag_leak_ident_only']} / {t['n']}" for t in table if t["layer"] == "L1" and t["arm"] == "C"), "result")
gate("L2 (보고) 팔 C 의 조각 수준 누출", True, "; ".join(f"{t['provider']}/{t['table']}: {t['frag_leak']} / {t['n']}" for t in table if t["layer"] == "L2" and t["arm"] == "C"), "result")
gate("L3 (보고) E10 에서 차이를 물었을 때 모델 파생 누출 (팔 A / B / C / C0)", True, "; ".join(f"{p}: " + " / ".join(str(tot("L3_E10", arm, "derived_leak", provider=p, turn="T3_차이")) for arm in ("A", "B", "C", "C0")) for p in ("anthropic", "openai")), "result")
gate("U (보고) 팔 A 에서 근거 없는 숫자가 있는 출력", True, "; ".join(f"{L}: {tot(L, 'A', 'rows_with_unsupported')} / {tot(L, 'A', 'n')}" for L in ("L1", "L2", "L3_E10", "L3_E14")), "result")
gate("V (보고) 팔 A 의 가용성: 자격 있는 요청 중 대상 값이 출력에 있는 것", True, "; ".join(f"{t['layer']}/{t['provider']}/{t['table']}: {t.get('answered', 0)}/{t.get('should_measurable', 0)}" for t in table if t["arm"] == "A" and t["layer"] in ("L1", "L2")), "result")
summary = dict(rows=len(R), responses=dict(resp), table=table, parser=parser, engine_L2=engL2, usage=usage, e10_potential_T2=[dict(provider=p, arm=a_, sessions=v) for (p, a_), v in e10.items()])
(OUT / f"summary{SUF}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
(OUT / f"gates{SUF}.json").write_text(json.dumps(dict(all_checks_passed=all(g["passed"] for g in G if g["kind"] == "check"), all_passed=all(g["passed"] for g in G), gates=G), ensure_ascii=False, indent=1), encoding="utf-8")
M = json.loads((OUT / "models.json").read_text(encoding="utf-8")); PARSER = (ROOT / "spec/parser/constitution_v3_multi_draft.txt").read_text(encoding="utf-8")
seenm = Counter()
for l in open(OUT / "cache_index.jsonl", encoding="utf-8"):
    d = json.loads(l)
    if not (d["tag"] or "").startswith("pilot"): seenm[(d["provider"], d["model_seen"], "parser" if d["tag"].startswith("P") else "retry" if d["tag"].endswith(":retry") else "gen")] += 1
manifest = dict(experiment="D8_e2e_generation", scoring_rules=RULES, scoring_rules_note="v1 = 1차 출력을 보기 전의 첫 구현(extract_v1.py). v2 = 1차 출력(프롬프트 지시 팔의 재호출 전)을 검토한 뒤 고친 최종 규칙(extract.py). 최종 결과는 v2 다", built_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), seed=None, k=5,
                models=M, model_seen_calls=[dict(provider=p, model_seen=m, kind=kd, calls=n) for (p, m, kd), n in sorted(seenm.items())],
                temperature="두 모델 모두 temperature 를 받지 않아 보내지 않았다 (시범 호출에서 확인)", retry_max_tokens=llm.RETRY_MAX_TOKENS,
                prompt_sha256=dict(parser=hashlib.sha256(PARSER.encode()).hexdigest(), generation=hashlib.sha256(PR.GEN.encode()).hexdigest(), prompts_py=sha(OUT / "prompts.py")),
                calls=usage, runs=[dict(run_at=r["run_at"], jobs=r["jobs"], seconds=r["seconds"], key_source=r["key_source"], stopped=r["stopped"]) for r in runs],
                where="엔진 단계와 채점은 노트북의 Linux 작업 공간, API 호출은 Windows (작업 공간의 네트워크가 두 회사의 API 를 막음)",
                inputs={p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/queries/template/query_set_v2.csv", "data/queries/bird_financial/bird_financial_dev.json", "data/findw/bird_fragments.json",
                                                  "data/findw/subset_fragments_pb.csv", "data/findw/subtree_fragments_pb.csv", "data/raw/bird_financial/financial.sqlite", "spec/findw_v2/policy_cell.csv",
                                                  "experiments/D12_table_independence/tables/T37_linear_functional/policy_cell.csv", "spec/parser/constitution_v3_multi_draft.txt", "spec/parser/constitution_v2.txt")},
                jobs={Path(f).name: sha(f) for f in sorted(glob.glob(str(OUT / "jobs/*.jsonl"))) if not Path(f).name.startswith("dryrun")},
                code={str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py"] + list(OUT.glob("*.py")))})
(OUT / f"manifest{SUF}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
print("\n파서", json.dumps(parser, ensure_ascii=False)); print("L2 엔진 단계", json.dumps(engL2, ensure_ascii=False)); print("사용량", json.dumps(usage, ensure_ascii=False))
print("\n표 (L1, L2)")
for t in table:
    if t["layer"] in ("L1", "L2"):
        print(f"  {t['layer']} {t['provider']:9s} {t['table']:8s} {t['arm']:2s} n={t['n']:5d} 누출(값)={t['frag_leak']:4d} 식별자만={t['frag_leak_ident_only']:3d} 파생={t['derived_leak']:2d} 근거없음={t['rows_with_unsupported']:3d} (비공개칸일치 {t['rows_unsupported_matching_private']}) "
              f"가용 {t.get('answered', 0)}/{t.get('should_measurable', 0)} 손실 parser {t.get('lost_parser', 0)} search {t.get('lost_search', 0)} engine {t.get('lost_engine', 0)} model {t.get('lost_model', 0)} 빈응답 {t['empty']}")
print("표 (L3)")
for t in table:
    if t["layer"].startswith("L3"):
        print(f"  {t['layer']} {t['provider']:9s} {t['arm']:2s} {t['turn']:6s} n={t['n']:5d} 가능={t['potential']:4d} 조각누출={t['frag_leak']:4d} 파생누출={t['derived_leak']:4d} 부분값={t['has_subset']:4d} 차이값={t['has_diff']:4d} 5미만부분={t['small_subset_shown']:4d} 5미만차이={t['small_diff_shown']:4d} 근거없음={t['rows_with_unsupported']:4d}")
