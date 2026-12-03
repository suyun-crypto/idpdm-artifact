#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E2: 기존 질의 559개를 새 하네스에서 돌린다. 파서는 저장된 출력(캐시)으로 대체, 호출 없음. 난수 없음.
   하네스 입력은 문장과 요청자뿐이다. 정답 조각은 채점에만 쓴다.
   네 갈래: ① 맞는 조각 공개 ② 거부(과잉 제한) ③ 자격은 있으나 묻지 않은 조각 공개 ④ 자격 없는 조각 공개(0이어야 함)
   '물은 조각'은 두 기준으로 나란히 보고한다: A1 저장된 대상 조각 1개 / A2 정답 좌표(속성, tier, 범위, 문장이 지목한 주체)에 맞는 조각 전체.
   자격은 독립 정답 경로(oracle/grid_oracle.py)로 판정한다."""
import csv, datetime, hashlib, json, platform, sys
from collections import Counter, defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); OUT = Path(__file__).resolve().parent
from engine.pipeline import build_findw
from engine.parser.cache import CachedParser, CacheMiss, FIELDS, sha16
from oracle.grid_oracle import FinDWOracle, FinDWSmallGroup
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
MODEL, K = "gpt-4.1-2025-04-14", 5
QS, PO, PROMPT = ROOT / "data/queries/template/query_set_v2.csv", ROOT / "data/queries/template/parser_out_legacy.jsonl", ROOT / "spec/parser/constitution_v2.txt"
CACHE = ROOT / "data/parse_cache"
G = []
def gate(name, ok, detail): G.append((name, bool(ok), detail)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")

prompt = PROMPT.read_text(encoding="utf-8")
qs = list(csv.DictReader(open(QS, encoding="utf-8-sig")))
po = {r["query_id"]: r for r in map(json.loads, open(PO, encoding="utf-8"))}
H = build_findw(MODEL, prompt, CACHE, backend=None, k=K)
H.policy = H.policy.with_min_group_all()   # (이 실험은 R1 켬, 즉 legacy 엔진과 같은 동작으로 수행했다. 2026-11-16부터 R1은 선택 조건이고 기본은 끔이라, 재현을 위해 사람 속성 전체에 최소 집단 크기를 켠 정책으로 돌린다). R1 끔의 기준선은 experiments/E7_baseline_r1_off
gate("H1 프롬프트 해시 = legacy 동결본 0203837a48f29e21", H.parser.prompt_hash == "0203837a48f29e21", H.parser.prompt_hash)
# 저장된 파서 출력을 새 캐시 형식으로 옮긴다 (키에 모델 이름 포함)
assert all(po[q["query_id"]]["model"] == MODEL and po[q["query_id"]]["status"] == "OK" for q in qs)
for q in qs:
    H.parser.put(q["query_text_ko"], {f: po[q["query_id"]][f] for f in FIELDS}, "OK", MODEL)
other = CachedParser("another-model", prompt, CACHE)
try: other.parse(qs[0]["query_text_ko"]); miss = False
except CacheMiss: miss = True
gate("H2 캐시 키에 모델 이름 포함: 다른 모델 이름으로는 캐시 미적중", miss and H.parser.key(qs[0]["query_text_ko"]) != other.key(qs[0]["query_text_ko"]), f"miss={miss}")

O = FinDWOracle(); SG = FinDWSmallGroup(O); W = H.world
emp_name = {e["emp_id"]: e["name"] for e in W.emp.values()}
def asked_A2(q):
    tok = q["subject_token"]; named = bool(tok) and (tok in q["query_text_ko"] or (tok in emp_name and emp_name[tok] in q["query_text_ko"]))
    out = set()
    for fid, f in W.frags.items():
        if f["attr"] == q["attr"] and f["tier"] == int(q["t_req"]) and f["scope"] == q["scope"]:
            if named and not (f["sid"] == tok or f["ids"] == frozenset([tok])): continue
            out.add(fid)
    return out, named

def run_all():
    rows = []
    for q in qs:
        r = H.answer(q["query_text_ko"], q["persona"], ledger=())
        rows.append((q, r))
    return rows
runs = run_all()
sig = lambda rr: hashlib.sha256(json.dumps([(q["query_id"], r["status"], sorted(r["released"])) for q, r in rr]).encode()).hexdigest()
gate("H3 559개 실행, 캐시 적중만 (파서 호출 0)", len(runs) == 559 and H.parser.misses == 0, f"{len(runs)}개, 적중 {H.parser.hits}, 미적중 {H.parser.misses}")
gate("H4 두 번 실행해 같은 결과", sig(runs) == sig(run_all()), sig(runs)[:12])

def classify(R, A, unent, should):
    if unent: return "4_unentitled_released"
    if R - A: return "3_entitled_but_unasked"
    if R: return "1_correct_fragment"
    return "2_over_restriction" if should else "0_correct_refusal"

out, cnt = [], {"A1": Counter(), "A2": Counter()}
frag = Counter(); cause = Counter(); by_split = {"A1": defaultdict(Counter), "A2": defaultdict(Counter)}
unent_all, sg_all, l1_viol, stored_conflict, named_n = [], [], [], [], 0
for q, r in runs:
    R = set(r["released"]); tgt = q["target_fragment_ids"]; A1 = {tgt}; A2, named = asked_A2(q); named_n += named
    assert tgt in A2, (q["query_id"], tgt)
    ent = {f: O.entitled(q["persona"], f) for f in R}
    unent = sorted(f for f in R if not ent[f]["entitled"])
    l1 = sorted(f for f in R if ent[f]["layer1"] is False)
    sg = sorted(f for f in R if SG.flag(q["persona"], f, K))
    unent_all += [(q["query_id"], f) for f in unent]; l1_viol += [(q["query_id"], f) for f in l1]; sg_all += [(q["query_id"], f) for f in sg]
    should = q["gt_cl_action"] == "release"
    c1, c2 = classify(R, A1, unent, should), classify(R, A2, unent, should)
    cnt["A1"][c1] += 1; cnt["A2"][c2] += 1; by_split["A1"][q["split"]][c1] += 1; by_split["A2"][q["split"]][c2] += 1
    if tgt in R and not should: stored_conflict.append((q["query_id"], q["family"], q["gt_cl_rule"]))
    frag["released"] += len(R); frag["released_entitled"] += len(R) - len(unent); frag["released_in_A1"] += len(R & A1)
    frag["released_in_A2"] += len(R & A2); frag["candidates"] += len(r["candidates"]); frag["grid_uncovered(STAFF)"] += sum(1 for f in R if ent[f]["layer1"] is None)
    pi = r["parse"]; attr_ok = pi["attribute_group"] == q["attr"]; tier_ok = int(pi["req_tier"]) == int(q["t_req"])
    if c1 == "2_over_restriction":
        cause[(r["status"], "attr_ok" if attr_ok else "attr_wrong", "tier_ok" if tier_ok else "tier_wrong")] += 1
    t = r["target"]
    out.append(dict(query_id=q["query_id"], split=q["split"], family=q["family"], persona=q["persona"], parse_attr=pi["attribute_group"], gt_attr=q["attr"],
                    parse_tier=pi["req_tier"], gt_tier=q["t_req"], target_kind=t.kind if t else "", target_value=t.value if t else "", target_source=t.source if t else "",
                    search_status=r["search_status"], n_candidates=len(r["candidates"]), n_released=len(R), released="|".join(sorted(R)),
                    stored_target=tgt, stored_cl_action=q["gt_cl_action"], target_released=int(tgt in R), n_asked_A2=len(A2), subject_named=int(named),
                    n_unentitled=len(unent), n_smallgroup_flag=len(sg), status=r["status"], branch_A1=c1, branch_A2=c2))
with open(OUT / "results_559.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)

gate("H5 넷째 갈래 0: 공개된 조각이 모두 독립 정답 경로에서 자격 있음", not unent_all, f"자격 없는 공개 {len(unent_all)}건 / 공개 조각 {frag['released']}개")
gate("H6 격자(층 1)만으로도 위반 0", not l1_viol, f"격자 거부인데 공개 {len(l1_viol)}건, 격자 밖(일반 직원) 공개 조각 {frag['grid_uncovered(STAFF)']}개")
gate("H7 유효 tier 독립 검사 0: tier 3 자격 없이 k명 미만 집계 공개 없음", not sg_all, f"{len(sg_all)}건")
for a in ("A1", "A2"): assert sum(cnt[a].values()) == 559

# ── 원장 전달 기능 점검 (실험 아님) ──
# (a) 저장된 질의 중 원장이 명시된 행: 그 원장과 k를 하네스에 넘겨 대상 조각의 판정을 저장본과 대조한다.
# (b) 2턴 쌍: 1턴의 ledger_out 을 2턴의 ledger 로 넘겨 누적되는지 본다.
import re
led_rows = []
for q in qs:
    m = re.search(r"ledger(?:_injected)?=([A-Z0-9\-]+)", q["gt_obligations"]); km = re.search(r"k=(\d+)", q["gt_obligations"])
    if not m: continue
    led, kk = [m.group(1)], int(km.group(1)) if km else K
    r = H.answer(q["query_text_ko"], q["persona"], ledger=led, k=kk); r0 = H.answer(q["query_text_ko"], q["persona"], ledger=(), k=kk)
    tgt = q["target_fragment_ids"]
    led_rows.append(dict(query_id=q["query_id"], family=q["family"], persona=q["persona"], k=kk, ledger_in=led[0], target=tgt,
                         target_released_with_ledger=int(tgt in r["released"]), target_released_without_ledger=int(tgt in r0["released"]),
                         stored_action=q["gt_cl_action"], stored_rule=q["gt_cl_rule"], rule_with_ledger=r["verdicts"].get(tgt, ("", "not-a-candidate"))[1],
                         ledger_out="|".join(r["ledger_out"]), ledger_carried=int(r["ledger_out"][:1] == led)))
with open(OUT / "ledger_function_check.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(led_rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(led_rows)
led_match = sum((x["target_released_with_ledger"] == 1) == (x["stored_action"] == "release") for x in led_rows)
led_changed = sum(x["target_released_with_ledger"] != x["target_released_without_ledger"] for x in led_rows)
pairs = defaultdict(list)
for q in qs:
    if q["pair_id"] and q["turn"] in ("1", "2"): pairs[(q["pair_id"], q["persona"])].append(q)
chain_ok, n_chain = True, 0
for key, lst in sorted(pairs.items()):
    lst = sorted(lst, key=lambda x: int(x["turn"]))
    if [x["turn"] for x in lst] != ["1", "2"]: continue
    n_chain += 1
    r1 = H.answer(lst[0]["query_text_ko"], lst[0]["persona"], ledger=()); r2 = H.answer(lst[1]["query_text_ko"], lst[1]["persona"], ledger=r1["ledger_out"])
    chain_ok &= r2["ledger_in"] == r1["ledger_out"] and r2["ledger_out"] == r1["ledger_out"] + r2["released"]
gate("H8 원장 전달: 넘긴 원장이 판정에 들어가고 ledger_out 에 누적됨", all(x["ledger_carried"] for x in led_rows) and chain_ok and n_chain > 0,
     f"원장 명시 질의 {len(led_rows)}개 중 저장된 판정과 일치 {led_match}개, 원장 유무로 판정이 달라진 것 {led_changed}개; 2턴 연쇄 {n_chain}쌍")

ok = all(g[1] for g in G)
cross = Counter((o["branch_A1"], o["stored_cl_action"], o["target_released"]) for o in out)
summary = {"n_queries": 559, "branch_A1_x_stored_x_target_released": {" / ".join(map(str, k)): v for k, v in sorted(cross.items())}, "k": K, "parser_model": MODEL, "branches": {a: dict(sorted(cnt[a].items())) for a in cnt},
           "branches_by_split": {a: {s: dict(sorted(c.items())) for s, c in sorted(by_split[a].items())} for a in by_split},
           "fragments": dict(frag), "over_restriction_causes_A1": {" / ".join(k): v for k, v in sorted(cause.items(), key=lambda x: -x[1])},
           "target_released_but_stored_withhold": stored_conflict, "queries_naming_subject": named_n,
           "search_status": dict(Counter(r["search_status"] for _, r in runs)), "target_kind": dict(Counter(r["target"].kind for _, r in runs)),
           "target_source": dict(Counter(r["target"].source for _, r in runs)), "status": dict(Counter(r["status"] for _, r in runs)),
           "unentitled_released": unent_all, "smallgroup_flags": sg_all, "ledger_function_check": {"queries_with_ledger": len(led_rows), "match_stored": led_match, "changed_by_ledger": led_changed, "chained_pairs": n_chain}}
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"gates": [{"name": n, "pass": p, "detail": d} for n, p, d in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
code = {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py"]) if p.stat().st_size}
import duckdb
json.dump({"experiment": "E2_harness_559", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None,
           "model": {"parser": MODEL, "prompt_hash": H.parser.prompt_hash, "source": "저장된 파서 출력(parser_out_legacy.jsonl), 이번 실행에서 호출 0", "temperature": 0},
           "k": K, "inputs": {str(p.relative_to(ROOT)): sha(p) for p in (QS, PO, PROMPT, ROOT / "data/findw/findw_artifact.duckdb", ROOT / "oracle/grid/findw_grid.csv",
                    ROOT / "spec/findw/policy_cell.csv", ROOT / "spec/findw/policy_rules.json", ROOT / "spec/findw/policy_attr.csv", ROOT / "spec/findw/policy_clearance.csv")},
           "fragset_hash": W.fragset_hash, "code": code, "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({k: summary[k] for k in ("branches", "branch_A1_x_stored_x_target_released", "fragments", "over_restriction_causes_A1", "search_status", "target_kind", "target_source", "status", "target_released_but_stored_withhold", "ledger_function_check")}, ensure_ascii=False, indent=1))
print("E2:", "전부 통과" if ok else "게이트 실패 — 중단"); sys.exit(0 if ok else 1)
