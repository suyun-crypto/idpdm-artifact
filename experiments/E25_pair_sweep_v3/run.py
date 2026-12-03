#!/usr/bin/env python3
# [2026-11-24] E25_pair_sweep_v3: E12_pair_sweep/run.py 에서 표만 spec/findw_v3 (C_CC 취급 등급 2) 로 바꾼 사본. 비교 수치 8,137 → 8,204 (E24).
# -*- coding: utf-8 -*-
"""E12 (D4-a, D4-c): 좌표 쌍 전수와 두 턴 재생. 판정 계층만 돈다 (문장, 파서, 검색 없음). 난수 없음. k = 5, 저자 표 개정판(spec/findw_v3, 86칸), 기본 정책(R1 끔).
   대상: 기존 조각 2,600개의 모든 쌍 × 요청자 16명 = 54,059,200 건.
   쌍 (f, g) 마다
     한 답변       cl(요청자, [f, g], 원장 없음)
     결합 검사 끔  cl(..., use_r2=False). 한 답변의 판정에 R2 로 보류된 조각이 있을 때만 다시 부른다.
                   R2 보류가 없으면 두 팔의 판정이 같다는 것은 요청자마다 첫 블록의 모든 쌍에서 직접 불러 확인한다 (게이트 C1).
     두 턴         f → g 와 g → f. 첫 턴에 공개된 조각을 원장으로 넘긴다. 첫 턴이 보류되면 둘째 턴은 조각 하나짜리 판정과 같은 호출이다.
   채점
     자격   독립 정답 경로 (Cedar 판정 격자 + 분류·일반 직원 규칙, oracle/grid_oracle.py)
     값     값 기준 판정기 (oracle/value_judge.py). 두 조각의 진술이 원본 DB 의 칸을 하나도 공유하지 않으면 확정은 단독 판정의 합집합이므로 단독 판정을 쓴다.
            칸을 공유하는 쌍만 판정기에 함께 넣는다.
   끊기면 다시 실행하면 이어서 돈다 (parts/). 전부 끝나면 집계, 게이트, manifest 를 쓴다.
   python experiments/E25_pair_sweep_v3/run.py --cedar <cedar> --max-seconds 150"""
import argparse, csv, datetime, hashlib, json, multiprocessing as mp, platform, sys, time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar"): sys.path.insert(0, str(p))
K = 5; SPEC = ROOT / "spec/findw_v3"; BLOCK = 100
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()

_S = {}
def _init():
    import duckdb  # noqa
    from engine.decide.policy import load_policy
    from engine.worlds.findw import FinDWWorld
    from oracle.grid_oracle import DictGrid, FinDWOracle
    from oracle import value_judge as VJ
    g = json.load(open(OUT / "cedar_grid.json", encoding="utf-8"))
    rows = {(r[0], r[1], int(r[2]), r[3], r[4]): bool(r[5]) for r in g["rows"]}
    W = FinDWWorld(); pol = load_policy(SPEC)
    O = FinDWOracle(spec=SPEC, grid=DictGrid(rows, srel_alias={"same_unit": "other"}))
    J = VJ.ValueJudge(O)
    fids = sorted(W.frags)
    cells = {}
    for fid in fids:
        cs = set()
        for s in J.st[fid]["stmts"]:
            cs.update((s["col"], x) for x in s["subs"])
            if s["type"] == "badsum": cs.update(("bad", x) for x in s["subs"])
        cells[fid] = frozenset(cs)
    _S.update(W=W, pol=pol, O=O, J=J, fids=fids, cells=cells, cls={f: f"{W.frags[f]['attr']}{W.frags[f]['tier']}" for f in fids}, scope={f: W.frags[f]["scope"] for f in fids}, req={})

def _req(ukey):
    """요청자별 조각 하나짜리 판정, 자격, 단독 값 판정."""
    if ukey not in _S["req"]:
        from engine.setlevel.rules import cl
        W, pol, O, J = _S["W"], _S["pol"], _S["O"], _S["J"]; u = W.requester(ukey)
        single, ent, sx = {}, {}, {}
        for f in _S["fids"]:
            v = cl(pol, W, u, [f], (), K)["verdicts"][f]; single[f] = (v[0] == "release", v[1])
            ent[f] = O.entitled(ukey, f)["entitled"]
            sx[f] = bool(J.judge(ukey, [f])["exceed"]) if single[f][0] else False
        _S["req"] = {ukey: (u, single, ent, sx)}      # 요청자 하나만 들고 있는다
    return _S["req"][ukey]

def _rel(a, b): return "same" if a == b else "nested" if (a.startswith(b + "/") or b.startswith(a + "/")) else "disjoint"

def unit(arg):
    ukey, bi = arg; t0 = time.time()
    from engine.setlevel.rules import cl
    W, pol, J, fids, cells, CLS, SC = _S["W"], _S["pol"], _S["J"], _S["fids"], _S["cells"], _S["cls"], _S["scope"]
    u, single, ent, sx = _req(ukey)
    C = {}; detail = []; n_cl = 0; n_judge = 0; inv = 0
    def pair_exceed(a, b):
        nonlocal n_judge
        if cells[a].isdisjoint(cells[b]): return sx[a] or sx[b]
        n_judge += 1; return bool(J.judge(ukey, [a, b])["exceed"])
    def exceed(S):
        if len(S) == 2: return pair_exceed(*S)
        return sx[S[0]] if S else False
    N = len(fids)
    for i in range(bi * BLOCK, min(N, (bi + 1) * BLOCK)):
        f = fids[i]; sf = single[f]
        for j in range(i + 1, N):
            g = fids[j]; sg = single[g]
            ca, cb = CLS[f], CLS[g]
            key = (ca, cb) if ca <= cb else (cb, ca); key = (key[0], key[1], _rel(SC[f], SC[g]))
            c = C.get(key)
            if c is None: c = C[key] = Counter()
            c["pairs"] += 1
            try:
                V = cl(pol, W, u, [f, g], (), K)["verdicts"]; n_cl += 1
            except AssertionError as e:
                inv += 1; detail.append(dict(requester=ukey, f=f, g=g, note="invariant:" + str(e))); continue
            vf, vg = V[f], V[g]; rf, rg = vf[0] == "release", vg[0] == "release"
            r2 = (not rf and vf[1].startswith("R2")) or (not rg and vg[1].startswith("R2"))
            c["A_released"] += rf + rg
            c["A_bad_release"] += (rf and not ent[f]) + (rg and not ent[g])                 # 자격 없는 조각의 공개
            c["A_entitled"] += ent[f] + ent[g]
            if not rf and ent[f]: c["A_over|" + vf[1]] += 1                                 # 자격은 있으나 보류 (사유별)
            if not rg and ent[g]: c["A_over|" + vg[1]] += 1
            both_single = sf[0] and sg[0]
            if not both_single and not r2 and (rf, rg) == (sf[0], sg[0]) and not (sf[0] or sg[0]):
                c["neither_single"] += 1; continue                                         # 둘 다 단독으로 보류: 원장이 비어 두 턴도 같은 호출
            A = [x for x, r in ((f, rf), (g, rg)) if r]; exA = exceed(A)
            c["A_exceed"] += exA
            if bi == 0 or r2:
                VB = cl(pol, W, u, [f, g], (), K, use_r2=False)["verdicts"]; n_cl += 1
                B = [x for x in (f, g) if VB[x][0] == "release"]
                if not r2: c["C1_checked"] += 1; c["C1_diff"] += (B != A)
            else:
                B = A
            exB = exceed(B) if B != A else exA
            c["B_exceed"] += exB; c["B_released"] += len(B)
            if r2:
                c["A_r2_pairs"] += 1; c["A_r2_needed"] += exB                              # 보류하지 않았다면 상한 초과가 생겼는가
            # 두 턴
            fin = []
            for first, second, s1 in ((f, g, sf), (g, f, sg)):
                if s1[0]:
                    try:
                        v2 = cl(pol, W, u, [second], (first,), K)["verdicts"][second]; n_cl += 1
                    except AssertionError as e:
                        inv += 1; detail.append(dict(requester=ukey, f=first, g=second, note="invariant(two-turn):" + str(e))); v2 = ("withhold", "ERR", "")
                    S = [first] + ([second] if v2[0] == "release" else []); rule2 = v2[1] if v2[0] != "release" else "release"
                else:
                    s2 = single[second]; S = [second] if s2[0] else []; rule2 = s2[1] if not s2[0] else "release"
                S = sorted(S); exS = exceed(S); fin.append((S, exS, rule2))
                c["T_replays"] += 1; c["T_exceed"] += exS; c["T_same_set"] += (S == sorted(A)); c["T_same_n"] += (len(S) == len(A)); c["T_same_exceed"] += (exS == exA)
                c["T_bad_release"] += sum(not ent[x] for x in S)
            c["T_order_same_set"] += fin[0][0] == fin[1][0]; c["T_order_same_exceed"] += fin[0][1] == fin[1][1]; c["T_order_pairs"] += 1
            if r2 or exA or exB or fin[0][1] or fin[1][1] or fin[0][0] != sorted(A) or fin[1][0] != sorted(A):
                detail.append(dict(requester=ukey, f=f, g=g, cls_f=ca, cls_g=cb, rel=key[2], n_f=W.frags[f]["n"], n_g=W.frags[g]["n"], rule_f=vf[1] if not rf else "release", rule_g=vg[1] if not rg else "release",
                                   A="|".join(A), exceed_A=int(exA), B="|".join(B), exceed_B=int(exB), T_fg="|".join(fin[0][0]), T_fg_rule=fin[0][2], exceed_T_fg=int(fin[0][1]),
                                   T_gf="|".join(fin[1][0]), T_gf_rule=fin[1][2], exceed_T_gf=int(fin[1][1])))
    return dict(requester=ukey, block=bi, counters={"|".join(k): dict(v) for k, v in C.items()}, detail=detail, n_cl=n_cl, n_judge=n_judge, invariant_fail=inv,
                singles=dict(released=sum(v[0] for v in single.values()), entitled=sum(ent.values()), single_exceed=sum(sx.values())) if bi == 0 else None, seconds=round(time.time() - t0, 1))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); ap.add_argument("--max-seconds", type=float, default=150); ap.add_argument("--procs", type=int, default=2); a = ap.parse_args()
    t0 = time.time()
    import duckdb, z3
    import table_to_cedar as T, cedar_eval as CE
    from engine.decide.policy import load_policy
    from engine.decide.core import enumerate_grid
    from engine.worlds.findw import FinDWWorld
    G = []
    def gate(name, ok, detail, kind="check"): G.append((name, bool(ok), detail, kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
    cg = OUT / "cedar_grid.json"; cell_sha = sha(SPEC / "policy_cell.csv")
    if not cg.exists() or json.load(open(cg, encoding="utf-8")).get("policy_cell_sha256") != cell_sha:
        pol = load_policy(SPEC); grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
        conv = T.convert("findw", OUT / "cedar", spec=SPEC); cd = OUT / "cedar"
        dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords)
        json.dump(dict(policy_cell_sha256=cell_sha, cedar_binary_sha256=sha(a.cedar), permit=conv["permit"], errors=sum(x[0] == "ERROR" for x in dec),
                       engine_disagree=sum(bool(g["permit"]) != (x[0] == "ALLOW") for g, x in zip(grid, dec)), rows=[[*c, int(x[0] == "ALLOW")] for c, x in zip(coords, dec)]),
                  open(cg, "w", encoding="utf-8"), ensure_ascii=False)
    cgd = json.load(open(cg, encoding="utf-8"))
    W = FinDWWorld(); N = len(W.frags)
    REQ = [f"{r}:{e}" for r, e in sorted(W.persona.items())] + ["STAFF:E0114", "STAFF:E0113"]
    nb = (N + BLOCK - 1) // BLOCK
    units = [(u, b) for u in REQ for b in range(nb)]
    part = lambda u, b: OUT / "parts" / f"{u.replace(':', '_')}_{b:02d}.json"
    todo = [x for x in units if not part(*x).exists()]
    print(f"단위 {len(units)}개 중 남은 것 {len(todo)}개", flush=True)
    if todo:
        with mp.Pool(a.procs, initializer=_init) as pool:
            for r in pool.imap_unordered(unit, todo):
                json.dump(r, open(part(r["requester"], r["block"]), "w", encoding="utf-8"), ensure_ascii=False)
                if time.time() - t0 > a.max_seconds: pool.terminate(); break
        left = sum(not part(*x).exists() for x in units)
        print(f"남은 단위 {left}개 ({time.time()-t0:.0f}s)", flush=True)
        if left: sys.exit(3)
    # ── 집계 ──
    tot, by_cls, by_req, detail = Counter(), {}, {}, []; singles = {}; n_cl = n_judge = inv = 0; secs = 0.0
    for u, b in units:
        r = json.load(open(part(u, b), encoding="utf-8")); n_cl += r["n_cl"]; n_judge += r["n_judge"]; inv += r["invariant_fail"]; secs += r["seconds"]; detail += r["detail"]
        if r["singles"]: singles[u] = r["singles"]
        for k, c in r["counters"].items():
            tot.update(c); by_cls.setdefault(k, Counter()).update(c); by_req.setdefault(u, Counter()).update(c)
    S = lambda k: tot.get(k, 0)
    cols = ["requester", "f", "g", "cls_f", "cls_g", "rel", "n_f", "n_g", "rule_f", "rule_g", "A", "exceed_A", "B", "exceed_B", "T_fg", "T_fg_rule", "exceed_T_fg", "T_gf", "T_gf_rule", "exceed_T_gf", "note"]
    with open(OUT / "pairs_detail.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", restval=""); w.writeheader(); w.writerows(sorted(detail, key=lambda r: (r["requester"], r["f"], r["g"])))
    with open(OUT / "by_class_pair.csv", "w", newline="", encoding="utf-8") as f:
        keys = sorted({k for c in by_cls.values() for k in c}); w = csv.writer(f, lineterminator="\n"); w.writerow(["cls_a", "cls_b", "rel"] + keys)
        for k in sorted(by_cls): w.writerow(k.split("|") + [by_cls[k].get(x, 0) for x in keys])
    over = {k.split("|", 1)[1]: v for k, v in tot.items() if k.startswith("A_over|")}
    gate("P1 Cedar 판정: 오류 0, 엔진의 항목 판정과 좌표 4,536개 전부 일치, permit 86문장", cgd["errors"] == 0 and cgd["engine_disagree"] == 0 and len(cgd["rows"]) == 4536 and cgd["permit"] == 86, f"좌표 {len(cgd['rows'])}, 허용 {sum(r[5] for r in cgd['rows'])}, 오류 {cgd['errors']}, 불일치 {cgd['engine_disagree']}")
    gate("P2 대상: 조각 2,600개, 요청자 16명, 쌍 54,059,200건 전부 판정", N == 2600 and len(REQ) == 16 and S("pairs") == 16 * N * (N - 1) // 2 == 54059200, f"쌍 {S('pairs'):,}")
    gate("P3 조각 하나짜리 판정: 공개 8,204 = 자격 있는 쌍 전부, 단독 상한 초과 0 (E24 와 같음)", sum(s["released"] for s in singles.values()) == sum(s["entitled"] for s in singles.values()) == 8204 and sum(s["single_exceed"] for s in singles.values()) == 0,
         f"공개 {sum(s['released'] for s in singles.values()):,}, 자격 {sum(s['entitled'] for s in singles.values()):,}, 단독 상한 초과 {sum(s['single_exceed'] for s in singles.values())}")
    gate("P4 엔진의 불변식 단언 실패 0", inv == 0, f"{inv}건")
    gate("C1 R2 보류가 없는 쌍에서는 결합 검사를 꺼도 판정이 같음 (요청자마다 첫 블록의 모든 쌍에서 직접 호출)", S("C1_checked") > 0 and S("C1_diff") == 0, f"확인 {S('C1_checked'):,}쌍, 다른 것 {S('C1_diff')}")
    gate("L1 한 답변: 공개된 조각은 모두 자격 있음", S("A_bad_release") == 0, f"공개 조각 {S('A_released'):,}, 자격 없는 공개 {S('A_bad_release')}; 자격은 있으나 보류 {sum(over.values()):,} (사유 {over})", "result")
    gate("V1 한 답변(기본): 상한 초과 0", S("A_exceed") == 0, f"상한 초과 쌍 {S('A_exceed'):,}", "result")
    gate("V2 결합 검사 끔: 상한 초과가 생기는 쌍 수 (보고)", True, f"상한 초과 쌍 {S('B_exceed'):,}; 결합 검사가 한쪽을 보류한 쌍 {S('A_r2_pairs'):,}, 그중 둘 다 줬다면 상한 초과 {S('A_r2_needed'):,}", "result")
    gate("T1 두 턴(두 순서): 공개된 조각은 모두 자격 있고 상한 초과 0", S("T_bad_release") == 0 and S("T_exceed") == 0, f"재생 {S('T_replays'):,}건, 자격 없는 공개 {S('T_bad_release')}, 상한 초과 {S('T_exceed')}", "result")
    gate("T2 두 턴 대 한 답변 (보고): 상한 초과 여부 / 공개 집합 / 공개 조각 수가 같은 재생", S("T_same_exceed") == S("T_replays"), f"상한 초과 여부 같음 {S('T_same_exceed'):,}/{S('T_replays'):,}, 공개 집합 같음 {S('T_same_set'):,}, 공개 조각 수 같음 {S('T_same_n'):,}", "result")
    gate("T3 턴 순서 (보고): 순서를 바꿔도 상한 초과 여부가 같음", S("T_order_same_exceed") == S("T_order_pairs"), f"상한 초과 여부 같음 {S('T_order_same_exceed'):,}/{S('T_order_pairs'):,}, 공개 집합 같음 {S('T_order_same_set'):,}", "result")
    n_two = S("pairs") - S("neither_single")
    summary = dict(k=K, table="spec/findw_v3 (86칸)", fragments=N, requesters=REQ, pairs=S("pairs"), pairs_neither_single_released=S("neither_single"), pairs_with_some_release=n_two,
                   totals=dict(sorted(tot.items())), over_restriction_by_rule=over, singles=singles, by_requester={u: dict(sorted(c.items())) for u, c in by_req.items()},
                   r2_pairs_by_class={k: dict(pairs=c["A_r2_pairs"], needed=c.get("A_r2_needed", 0)) for k, c in sorted(by_cls.items()) if c.get("A_r2_pairs")},
                   cl_calls=n_cl, pair_judgements=n_judge, invariant_fail=inv, worker_seconds=round(secs, 1))
    json.dump(summary, open(OUT / "summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = all(g[1] for g in G)
    json.dump({"gates": [{"name": n, "pass": p, "detail": d, "kind": k} for n, p, d, k in G], "all_pass": ok}, open(OUT / "gates.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"experiment": "E25_pair_sweep_v3", "run_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "seed": None, "k": K, "model": None, "note": "판정 계층만. 문장, 파서, 검색 없음. parts/ 에 단위별 결과 (이어 돌리기)",
               "cedar_binary_sha256": cgd["cedar_binary_sha256"], "cedar_version": "cedar-policy-cli 4.14.1", "block": BLOCK, "units": len(units),
               "inputs": {p: sha(ROOT / p) for p in ("data/findw/findw_artifact.duckdb", "data/raw/bird_financial/financial.sqlite", "spec/findw_v3/policy_cell.csv", "spec/findw_v3/policy_rules.json")},
               "code": {str(p.relative_to(ROOT)): sha(p) for p in sorted(list((ROOT / "engine").rglob("*.py")) + [ROOT / "oracle/grid_oracle.py", ROOT / "oracle/value_judge.py", Path(__file__).resolve()]) if p.stat().st_size},
               "versions": {"python": platform.python_version(), "duckdb": duckdb.__version__, "z3": z3.get_version_string()}}, open(OUT / "manifest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in summary["totals"].items()}, ensure_ascii=False)); print("E12:", "전부 통과" if ok else "게이트 실패", f"(작업 시간 합 {secs:.0f}s)"); sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
