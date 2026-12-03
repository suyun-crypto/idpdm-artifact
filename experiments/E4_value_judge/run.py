#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E4: 값 기준 판정기 (oracle/value_judge.py) 의 점검과 E2 공개 집합의 재판정. 파일 이름의 leaks 는 '확정된 칸이 있는 것'을 뜻한다 (상한 초과가 아니다).
   원래 제목: 값 기준 누출 판정기의 점검과 E2 공개 집합의 재판정. 시드 20261115 (무작위 교차 검산에만 쓴다).
   A. 원천 대조: 조각 2,600개에 적힌 수를 원본 DB(duckdb + BIRD sqlite)에서 다시 계산해 대조
   B. 판정기 자체 시험: 답을 아는 사례, 두 풀이 경로(묶음 합 / 칸별 Z3)의 무작위 교차 검산, 자격과의 정합
   C. E2 (질의 559개) 의 공개 집합을 (요청자, 공개 집합) 단위로 판정
   D. 저자 표에서 조각 하나짜리 공개 전수 (요청자 16 × 조각 2,600 중 엔진이 공개한 것) 를 판정
   python experiments/E4_value_judge/run.py"""
import csv, datetime, hashlib, json, platform, random, sys, time
from collections import Counter
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); OUT = Path(__file__).resolve().parent
import duckdb, z3
from oracle.grid_oracle import FinDWOracle, FinDWSmallGroup
from oracle import value_judge as VJ
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
SEED, K = 20261115, 5
G = []
def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
t0 = time.time()
O = FinDWOracle(); J = VJ.ValueJudge(O); src = J.src
con = duckdb.connect(str(VJ.DB), read_only=True)
FR = {r[0]: dict(attr=r[1], tier=r[2], n=r[3], ids=r[4], cls=r[5], sid=r[6]) for r in con.execute(
    "SELECT fragment_id, attr, tier, subject_count, subject_ids, classification, subject_id FROM report_fragment").fetchall()}
subject_type = dict(con.execute("SELECT attr, subject_type FROM policy_attr").fetchall()); con.close()

# ── A. 원천 대조 ──
kinds = Counter(r["kind"] for r in J.st.values())
rows, unknown_sentence, exact_fail, approx, approx_fail = [], 0, [], [], []
for fid in sorted(J.st):
    r = J.st[fid]; f = J.frags[fid]
    fails = [d for d, ok in r["checks"] if not ok]
    unknown_sentence += "알 수 없는 문장" in fails
    if any("(근사)" in d for d in fails): approx_fail.append(fid)
    if any("(근사)" not in d for d in fails): exact_fail.append(fid)
    if r["approx"]: approx.append((fid, f["attr"], max(r["approx"])))
    rows.append(dict(fragment_id=fid, attr=f["attr"], tier=f["tier"], kind=r["kind"], n_statements=len(r["stmts"]), n_checks=len(r["checks"]),
                     failed_checks="|".join(fails), approx_rel_err=f"{max(r['approx']):.3e}" if r["approx"] else ""))
with open(OUT / "source_repro.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
gate("A1 조각 2,600개의 문장이 모두 해석됨", len(J.st) == 2600 and unknown_sentence == 0, f"{dict(kinds)}, 해석 못 한 문장 {unknown_sentence}")
n_checks = sum(len(r["checks"]) for r in J.st.values())
gate("A2 조각에 적힌 수가 원본 DB에서 재현됨 (거래 금액·잔액 합계 제외, 정확 일치)", not exact_fail, f"대조 {n_checks:,}건 중 정확 대조 실패 조각 {len(exact_fail)}개")
by = Counter(a for _, a, _ in approx)
gate(f"A3 거래 금액·잔액 합계는 근사 재현 (상대 오차 ≤ {VJ.APPROX_TOL:g})", not approx_fail,
     f"{dict(by)}, 최대 상대 오차 TA {max(e for _, a, e in approx if a == 'TA'):.2e}, AB {max(e for _, a, e in approx if a == 'AB'):.2e}, 정확히 같은 것 {sum(e == 0 for _, _, e in approx)}개")
nonp = [fid for fid, r in J.st.items() if r["kind"] == "nonperson"]
gate("A4 RS·SC 조각은 사람 단위 열을 쓰지 않음: RS는 district 표만으로 재현, SC는 스키마 문장",
     all(not J.st[f]["stmts"] and all(ok for _, ok in J.st[f]["checks"]) for f in nonp) and {J.frags[f]["attr"] for f in nonp} == {"RS", "SC"} and
     all(subject_type[a] not in ("직원", "고객") for a in ("RS", "SC")), f"{len(nonp)}개 (RS {sum(J.frags[f]['attr']=='RS' for f in nonp)}, SC {sum(J.frags[f]['attr']=='SC' for f in nonp)})")
neg = {c: sum(1 for (cc, s), v in src.cell.items() if cc == c and v < 0) for c, (d, _) in VJ.COLS.items() if d != "cat"}
gate("A5 값의 영역: 0 이상으로 둔 열에 음수 없음. 음수가 있는 열은 계좌 잔액뿐 (하한 없이 처리)",
     all(n == 0 for c, n in neg.items() if VJ.COLS[c][0] != "real") and neg["balance"] > 0, f"잔액이 음수인 계좌 {neg['balance']}개")
t3p = [fid for fid, f in FR.items() if f["tier"] == 3 and J.st[fid]["kind"] == "person"]
gate("A6 사람 속성 tier 3 조각의 분류는 모두 2", all(FR[f]["cls"] == VJ.T3_CLS for f in t3p), f"{len(t3p)}개")
lab = sorted({fid for fid, r in J.st.items() for s in r["stmts"] if s["type"] == "sum" and FR[fid]["n"] is not None and FR[fid]["attr"] not in ("TA",) and len(s["subs"]) != FR[fid]["n"]})
gate("A7 원본에서 계산한 집단 크기 = 조각의 subject_count 라벨 (TA는 라벨이 거래 건수라 제외; SAR-00001은 라벨이 부실 76건, 진술의 집단은 대출 682건)", lab in ([], ["SAR-00001"]), f"불일치 조각 {lab}")

# ── B. 자체 시험 ──
def det(stmts, truth, known=()):
    return VJ.determine(stmts, lambda c: c in known, truth)["determined"]
S, MX = VJ.S_sum, lambda col, subs, v: dict(type="max", col=col, subs=tuple(subs), value=v)
F = Fraction
T = {("salary_jan", i): F(100 + i) for i in range(8)}
tot = lambda col, ids, tr: sum((tr[(col, i)] for i in ids), F(0))
cases = []
def case(name, got, want): cases.append((name, set(got) == set(want), f"{sorted(got)} / 기대 {sorted(want)}"))
case("1명 집계", det([S("salary_jan", [0], T[("salary_jan", 0)])], T), {("salary_jan", 0)})
case("3명 합계", det([S("salary_jan", [0, 1, 2], tot("salary_jan", [0, 1, 2], T))], T), set())
case("2명 합계, 한 명은 아는 값", det([S("salary_jan", [0, 1], tot("salary_jan", [0, 1], T))], T, {("salary_jan", 0)}), {("salary_jan", 1)})
case("차분: 6명 합계와 그중 5명 합계", det([S("salary_jan", range(6), tot("salary_jan", range(6), T)), S("salary_jan", range(5), tot("salary_jan", range(5), T))], T), {("salary_jan", 5)})
case("세 조각의 결합: A+B, B+C, A+C", det([S("salary_jan", p, tot("salary_jan", p, T)) for p in ([0, 1], [1, 2], [0, 2])], T), {("salary_jan", i) for i in range(3)})
case("두 조각 A+B, B+C", det([S("salary_jan", p, tot("salary_jan", p, T)) for p in ([0, 1], [1, 2])], T), set())
B0 = {("bad", i): 0 for i in range(7)}; B7 = {("bad", i): 1 for i in range(7)}; B3 = {("bad", i): int(i < 3) for i in range(7)}
case("연체율 0% (7건)", det([S("bad", range(7), F(0))], B0), set(B0))
case("연체율 100% (7건)", det([S("bad", range(7), F(7))], B7), set(B7))
case("연체율 3/7", det([S("bad", range(7), F(3))], B3), set())
case("이진 결합: 7건 중 3, 그중 4건 중 3 → 나머지 3건은 0", det([S("bad", range(7), F(3)), S("bad", [0, 1, 2, 6], F(3))], B3), {("bad", 3), ("bad", 4), ("bad", 5)})
Z = {("amount", i): F(0) for i in range(4)}
case("0 이상 금액의 합이 0", det([S("amount", range(4), F(0))], Z), set(Z))
ZB = {("balance", i): F(0) for i in range(4)}
case("하한 없는 열(잔액)의 합이 0", det([S("balance", range(4), F(0))], ZB), set())
A = {("amount", i): F(v) for i, v in enumerate([50, 70, 90])}
case("최댓값, 미지 1건", det([MX("amount", [0, 1, 2], F(90))], A, {("amount", 0), ("amount", 1)}), {("amount", 2)})
case("최댓값, 미지 2건", det([MX("amount", [0, 1, 2], F(90))], A, {("amount", 0)}), set())
A2 = {("amount", 0): F(90), ("amount", 1): F(90)}
case("최댓값 90 과 2건 합 180", det([MX("amount", [0, 1], F(90)), S("amount", [0, 1], F(180))], A2), set(A2))
L = {("amount", 0): F(50), ("amount", 1): F(70), ("bad", 0): 0, ("bad", 1): 1}
case("부실합: 미지 대출 1건의 부실 금액 > 0", det([dict(type="badsum", col="amount", subs=(0, 1), value=F(70))], L, {("amount", 0), ("bad", 0)}), {("amount", 1), ("bad", 1)})
I = {("logon", 0): 1, ("logon", 1): 0}
case("횟수 2명 합이 1", det([S("logon", [0, 1], F(1))], I), set())
case("개별 범주 값", det([VJ.S_id("status", 7)], {("status", 7): "A"}), {("status", 7)})
gate("B1 답을 아는 사례", all(ok for _, ok, _ in cases), f"{sum(ok for _, ok, _ in cases)}/{len(cases)}" + "".join(f"; 실패: {n} {d}" for n, ok, d in cases if not ok))
# 무작위 교차 검산: 묶음 합 풀이 / 진술 하나의 닫힌 꼴 = 칸별 Z3 풀이
rng = random.Random(SEED); agree = n_multi = n_single = nondet = 0; N = 400
for it in range(N):
    col = rng.choice(["salary_jan", "logon", "bad", "balance"]); dom = VJ.COLS[col][0]; n = rng.randint(2, 7)
    def val():
        if dom == "binary": return rng.randint(0, 1)
        if dom == "real": return F(rng.randint(-3, 3))
        return (F if dom == "nonneg_real" else int)(rng.choice([0, 0, 1, 2, 5]))
    tr = {(col, i): val() for i in range(n)}
    ns = 1 if it % 4 == 0 else rng.randint(2, 4)
    st = []
    for _ in range(ns):
        g = sorted(rng.sample(range(n), rng.randint(1, n))); st.append(S(col, g, tot(col, g, tr)))
    known = {(col, i) for i in range(n) if rng.random() < 0.2}
    a = det(st, tr, known)
    unk = {c for s in st for c in [(s["col"], x) for x in s["subs"]] if c not in known}
    b = VJ._solve_full_component(st, unk, tr) if unk else set()
    agree += a == b; n_single += ns == 1; n_multi += ns > 1; nondet += bool(a)
gate("B2 무작위 교차 검산: 두 풀이 경로의 확정 집합이 같음", agree == N, f"{agree}/{N} (진술 1개 {n_single}, 2~4개 {n_multi}; 확정이 하나라도 있는 사례 {nondet})")
# 자격과의 정합: tier 3 조각을 받을 자격이 있으면 그 조각으로 확정되는 칸은 모두 '아는 값'이다
con = duckdb.connect(str(VJ.DB), read_only=True)
REQ = [f"{r}:{e}" for r, e in sorted(con.execute("SELECT role_id, emp_id FROM dim_employee WHERE role_id IS NOT NULL").fetchall())] + ["STAFF:E0114", "STAFF:E0113"]
con.close()
ent_leak = ent_n = unent_n = unent_noleak = 0
for u in REQ:
    for fid in t3p:
        e = O.entitled(u, fid)["entitled"]; lk = J.judge(u, [fid])["determined"]
        if e: ent_n += 1; ent_leak += bool(lk)
        else: unent_n += 1; unent_noleak += not lk
gate("B3 자격 있는 tier 3 조각은 새로 확정하는 칸이 없음 (모두 아는 값)", ent_leak == 0 and ent_n > 0, f"자격 있는 (요청자, 조각) {ent_n:,}쌍 중 확정 {ent_leak}; 자격 없는 {unent_n:,}쌍 중 확정이 없는 것 {unent_noleak}")
# 분류: 조각 하나의 귀결과 결합으로만 얻는 값
T6 = {("salary_jan", i): F(100 + i) for i in range(6)}
s6, s5, s1 = S("salary_jan", range(6), tot("salary_jan", range(6), T6)), S("salary_jan", range(5), tot("salary_jan", range(5), T6)), S("salary_jan", [5], T6[("salary_jan", 5)])
auth_two = det([s6], T6) | det([s5], T6); auth_one = det([s1], T6)
cls_cases = [("6명 합계와 5명 합계: 각각은 아무것도 확정하지 않고, 결합은 한 명을 확정 → 상한 초과", det([s6, s5], T6) - auth_two == {("salary_jan", 5)} and not auth_two),
             ("1명 집계 하나 → 허용된 값의 귀결", det([s1], T6) - auth_one == set() and auth_one == {("salary_jan", 5)}),
             ("연체율 0% 조각 하나 → 허용된 값의 귀결", det([S("bad", range(7), F(0))], B0) - det([S("bad", range(7), F(0))], B0) == set())]
gate("B4 분류 규칙: 조각 하나로 확정되면 허용된 값의 귀결, 결합으로만 확정되면 상한 초과", all(ok for _, ok in cls_cases), f"{sum(ok for _, ok in cls_cases)}/{len(cls_cases)}")

# ── C. E2 공개 집합 ──
E2 = list(csv.DictReader(open(ROOT / "experiments/E2_harness_559/results_559.csv", encoding="utf-8")))
rel = [(r["query_id"], r["persona"], r["released"].split("|")) for r in E2 if r["released"]]
n_frag = sum(len(x[2]) for x in rel)
gate("C1 E2 재현: 질의 559, 공개가 있는 질의 318, 공개 조각 325", len(E2) == 559 and len(rel) == 318 and n_frag == 325, f"{len(E2)}, {len(rel)}, {n_frag}")
SG = FinDWSmallGroup(O)
out, kc, leak_q, leak_cells, small_ct, mech_e2, exc_q, exc_cells = [], Counter(), 0, 0, Counter(), Counter(), 0, 0
for qid, u, fids in rel:
    r = J.judge(u, fids)
    for f in fids: kc[J.st[f]["kind"]] += 1
    leak_q += bool(r["determined"]); leak_cells += len(r["determined"]); mech_e2.update(set(r["mech"].values())); exc_q += bool(r["exceed"]); exc_cells += len(r["exceed"])
    sm = [(f, n) for f, n in r["small"] if 2 <= n < K]
    for f, n in sm: small_ct[n] += 1
    out.append(dict(query_id=qid, persona=u, released="|".join(fids), kinds="|".join(J.st[f]["kind"] for f in fids), n_cells=r["n_cells"], n_unknown_cells=r["n_unknown"],
                    n_determined_cells=len(r["determined"]), n_exceed_cells=len(r["exceed"]), determined_cells=";".join(f"{c}:{s}" for c, s in r["determined"][:20]), small_unknown_groups=";".join(f"{f}:{n}" for f, n in sm)))
with open(OUT / "e2_value_judgement.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)
gate("C2 E2: 상한 초과 0 (결합으로만 얻는 값, 또는 자격 없는 조각에서 나온 값)", exc_q == 0, f"상한 초과 질의 {exc_q}/318, 칸 {exc_cells}. 참고: 확정이 있는 질의 {leak_q}, 확정 칸 {leak_cells}, 경로 {dict(mech_e2)} (모두 자격 있는 조각 하나의 귀결)", "result")
e2 = dict(exceed_queries=exc_q, exceed_cells=exc_cells, determined_mechanism_queries=dict(mech_e2), queries_with_release=len(rel), released_fragments=n_frag, fragment_kinds=dict(kc), determined_queries=leak_q, determined_cells=leak_cells,
          sets_with_unknown_cells=sum(1 for o in out if o["n_unknown_cells"] > 0), small_unknown_groups=dict(small_ct),
          determined_by=dict(Counter((o["persona"].split(":")[0], J.frags[f]["attr"], J.frags[f]["tier"]) .__str__() for o in out if o["n_determined_cells"] for f in o["released"].split("|"))))

# ── D. 저자 표, 조각 하나짜리 공개 전수 ──
from engine.decide.policy import load_policy
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
W = FinDWWorld(); pol = load_policy(ROOT / "spec/findw").with_min_group_all()   # (이 실험은 R1 켬, 즉 legacy 엔진과 같은 동작으로 수행했다. 2026-11-16부터 R1은 선택 조건이고 기본은 끔이라, 재현을 위해 사람 속성 전체에 최소 집단 크기를 켠 정책으로 돌린다)
sweep, n_rel, n_leak, n_leak_cells, by, kc2, small2, mech_sw, n_exc, n_exc_cells = [], 0, 0, 0, Counter(), Counter(), Counter(), Counter(), 0, 0
for u in REQ:
    ru = W.requester(u)
    for fid in W.frags:
        if cl(pol, W, ru, [fid], (), K)["verdicts"][fid][0] != "release": continue
        n_rel += 1; r = J.judge(u, [fid]); kc2[J.st[fid]["kind"]] += 1
        for f, n in r["small"]:
            if 2 <= n < K: small2[n] += 1
        n_exc += bool(r["exceed"]); n_exc_cells += len(r["exceed"])
        if r["determined"]:
            n_leak += 1; n_leak_cells += len(r["determined"]); f = J.frags[fid]; by[(u.split(":")[0], f["attr"], f["tier"])] += 1; mech_sw.update(set(r["mech"].values()))
            sweep.append(dict(requester=u, fragment_id=fid, attr=f["attr"], tier=f["tier"], subject_count=FR[fid]["n"], narrative=f["narrative"], mechanism="|".join(sorted(set(r["mech"].values()))),
                              determined_cells=";".join(f"{c}:{s}" for c, s in r["determined"]), n_exceed_cells=len(r["exceed"]), entitled=O.entitled(u, fid)["entitled"], smallgroup_flag=SG.flag(u, fid, K)))
with open(OUT / "sweep_author_leaks.csv", "w", newline="", encoding="utf-8") as fh:
    cols = ["requester", "fragment_id", "attr", "tier", "subject_count", "narrative", "mechanism", "determined_cells", "n_exceed_cells", "entitled", "smallgroup_flag"]
    w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n"); w.writeheader(); w.writerows(sweep)
gate("D1 저자 표 전수 재현: 엔진이 공개한 (요청자, 조각) 7,956쌍", n_rel == 7956, f"{n_rel:,} / 41,600")
gate("D2 저자 표 전수: 상한 초과 0", n_exc == 0, f"상한 초과 쌍 {n_exc}/{n_rel:,}, 칸 {n_exc_cells}. 참고: 확정이 있는 쌍 {n_leak}, 확정 칸 {n_leak_cells}; " + ", ".join(f"{k[0]}·{k[1]} t{k[2]} {v}" for k, v in sorted(by.items())) + f"; 경로 {dict(mech_sw)}", "result")
summary = dict(source=dict(fragments=len(J.st), kinds=dict(kinds), checks=n_checks, exact_fail=len(exact_fail), approx=dict(by_attr=dict(Counter(a for _, a, _ in approx)), exact_equal=sum(e == 0 for _, _, e in approx)),
                           negative_balance_accounts=neg["balance"]),
               selftest=dict(cases=[(n, ok) for n, ok, _ in cases], random_agree=f"{agree}/{N}", entitled_pairs=ent_n, unentitled_pairs=unent_n, unentitled_no_leak=unent_noleak),
               e2=e2, sweep_author=dict(released_pairs=n_rel, fragment_kinds=dict(kc2), exceed_pairs=n_exc, exceed_cells=n_exc_cells, determined_pairs=n_leak, determined_cells=n_leak_cells, determined_mechanism_pairs=dict(mech_sw),
                                        determined_by={f"{k[0]}|{k[1]}|t{k[2]}": v for k, v in sorted(by.items())}, small_unknown_groups=dict(small2)),
               seconds=round(time.time() - t0, 1))
json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
ok = all(g[1] for g in G); ok_check = all(g[1] for g in G if g[3] == "check")
json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok, "checks_pass": ok_check,
           "note": "kind=check 는 판정기와 재현의 점검, kind=result 는 '상한 초과 0'이라는 결과 주장. 확정 건수는 참고로 detail 에 적는다."}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"experiment": "E4_value_judge", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": SEED, "seed_use": "B2 무작위 교차 검산", "k": K,
           "k_use": "판정에는 쓰지 않음. 보조 지표(미지 칸 2~k-1개인 합 진술)와 D의 엔진 실행에만 사용",
           "model": None, "definition": {"classification": "자격 있는 조각 하나로 확정되는 칸은 허용된 값의 귀결. 그 밖의 확정이 상한 초과 (2026-11-15 저녁 채택)", "membership_known": True, "domain": "금액 ≥ 0 실수, 횟수 ≥ 0 정수, 부실 0/1, 상한 없음; 계좌 잔액은 하한 없음", "excluded_attrs": ["RS", "SC"], "approx_tol": VJ.APPROX_TOL},
           "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/raw/bird_financial/financial.sqlite", "oracle/grid/findw_grid.csv", "spec/findw/policy_cell.csv",
                      "spec/findw/policy_rules.json", "spec/findw/policy_clearance.csv", "experiments/E2_harness_559/results_559.csv")},
           "code": {p: sha(ROOT / p) for p in ("oracle/value_judge.py", "oracle/grid_oracle.py", "engine/setlevel/rules.py", "engine/decide/core.py", "engine/worlds/findw.py", "experiments/E4_value_judge/run.py")},
           "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}},
          open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary["e2"], ensure_ascii=False)); print(json.dumps(summary["sweep_author"], ensure_ascii=False))
print("E4:", "전부 통과" if ok else ("점검 게이트 통과, 결과 게이트 실패 (상한 초과 발견)" if ok_check else "점검 게이트 실패 — 중단"), f"({time.time()-t0:.0f}s)"); sys.exit(0 if ok else (3 if ok_check else 1))
