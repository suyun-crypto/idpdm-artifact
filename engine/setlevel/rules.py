# -*- coding: utf-8 -*-
"""집합 수준 규칙 R1(유효 tier), R2-diff, R2-join 과 판정 합성 cl().
R1 은 선택 조건이다 (2026-11-16): 정책의 min_group_size 에 있는 속성에만 적용하고 기본은 끔이다.
단, 조직의 부분집합 집계(조각의 subset 표시)에는 항상 적용한다: 조직 단위의 값은 크기와 무관하게 주지만 부분집합은 단위가 아니다.
R2 는 항상 적용하며 문턱은 cl() 의 인자 k 다.
조직 단위 우선 (R2-unit, 2026-11-16): 부분집합 조각은 그 조직 단위 전체(f["unit_ids"])와의 차이가 k 미만이면 보류한다.
조직 전체의 값은 언제든 나갈 수 있는 값이므로 이미 나간 것으로 보고 미리 검사한다. 그래야 부분집합이 먼저 나가서 조직 전체의 값이 막히는 일이 없다.
R2-join 과 조직 단위 (2026-11-16): 익명 집계 쪽이 조직 단위 집계(f["unit"])이면 R2-join 의 대상이 아니다. 조직 단위가 아닌 익명 소수 값(한 사람을 골라낸 값 등)에는 그대로 적용한다.

world 가 주는 것(판정 아님, 데이터 조회):
  world.frags[fid]            조각 dict: fid, attr, tier, scope, sid, n, ids(frozenset|None), period, cls, handling
  world.facts(u, f)           -> engine.decide.core.Facts
  world.subject_in_org(u, s)  주체 s가 요청자 조직 하위인가
  world.scope_in_org(u, sc)   범위 sc가 요청자 조직 하위인가
요청자 u: .role (None 가능), .uid, .key()
"""
import itertools, os
from engine.decide.core import admissible, admitting_max_tier
from engine.setlevel import determinacy as DET


def det_default():
    """결정 가능성 검사(R2-det)의 기본값. 환경 변수 IDPDM_USE_DET=0 이면 끈다 (통합 전 엔진의 판정을 재현할 때)."""
    return os.environ.get("IDPDM_USE_DET", "1") != "0"


def grant_t3(policy, world, u, attr, subject):
    if attr in policy.subject_denied:
        return False
    for c in policy.cells_of(u.role, attr):
        if c.max_tier < 3:
            continue
        kind = policy.kind(c.basis)
        if kind == "role_scoped":
            return True
        if kind == "org_subtree" and world.subject_in_org(u, subject):
            return True
        if kind == "own_subject" and subject == u.uid:
            return True
    return False


def grant_t3_scope(policy, world, u, attr, scope):
    if attr in policy.subject_denied:
        return False
    for c in policy.cells_of(u.role, attr):
        if c.max_tier < 3:
            continue
        kind = policy.kind(c.basis)
        if kind == "role_scoped":
            return True
        if kind == "org_subtree" and world.scope_in_org(u, scope):
            return True
    return False


def r1_check(policy, world, u, f, k=None):
    """유효 tier. 정책이 이 속성에 최소 집단 크기를 켰을 때만 적용한다 (policy.min_group_size, 기본은 끔).
    문턱은 정책의 값이다. 정책이 값을 비워 두면(None) 인자 k 를 쓴다."""
    if not policy.is_person(f["attr"]):
        return "release", "R1:out-of-domain", False
    # 조직의 부분집합 집계(f["subset"])는 허용된 단위가 아니다. 정책의 선택과 무관하게 호출의 k 를 문턱으로 쓴다 (2026-11-16).
    k = k if f.get("subset") else policy.min_group(f["attr"], k)
    if k is None:
        return "release", "R1:off", False
    n = f["n"] or 0
    if not (0 < n < k) or f["tier"] >= 3:
        return "release", "R1:n/a", False
    if f["ids"] is not None:
        skip = all(grant_t3(policy, world, u, f["attr"], s) for s in f["ids"])
    else:
        skip = grant_t3_scope(policy, world, u, f["attr"], f["scope"])
    if skip:
        return "release", "R1:skip", True
    max_tier = admitting_max_tier(policy, u.role, world.facts(u, f))      # 칸이 하나면 그 칸의 상한
    if 3 > max_tier:
        return "withhold", f"R1:t_eff=3>{max_tier} (n={n}<k={k})", False
    return "release", "R1:absorbed", False


def r2_diff_edge(policy, world, u, f, g, k):
    if f["attr"] != g["attr"] or f["period"] != g["period"]:
        return None
    if not policy.is_person(f["attr"]):
        return None
    A, B = f["ids"], g["ids"]
    if A is None or B is None or A == B or not (A & B):
        return None
    d = A ^ B
    if not (0 < len(d) < k):
        return None
    if all(grant_t3(policy, world, u, f["attr"], s) for s in d):
        return ("skip", d)
    return ("risk", d)


def r2_unit_check(policy, world, u, f, k):
    """조직 단위 우선. 부분집합 조각 f 와 그 조직 단위 전체의 차이가 k 미만이면 보류한다.
    unit_ids 가 없으면 검사할 수 없으므로 보류한다."""
    if not f.get("subset") or not policy.is_person(f["attr"]):
        return "release", "R2-unit:n/a"
    U = f.get("unit_ids")
    if U is None or f["ids"] is None:
        return "withhold", "R2-unit:no-unit"
    d = U ^ f["ids"]
    if not (0 < len(d) < k):
        return "release", "R2-unit:ok"
    if all(grant_t3(policy, world, u, f["attr"], s) for s in d):
        return "release", "R2-unit:skip"
    return "withhold", f"R2-unit:diff={len(d)}<k={k}"


def r2_join_edge(policy, world, u, f, g, k):
    """f = 익명 소수, g = 신원 조각."""
    if not policy.is_person(f["attr"]):
        return None
    if policy.subject_type.get(f["attr"]) != policy.subject_type.get(g["attr"]):
        return None
    if f["ids"] is not None or f.get("sid") is not None:
        return None
    if f.get("unit"):      # 조직 단위 집계는 크기와 무관하게 주는 값이다. 익명 소수 집계로 보지 않는다 (2026-11-16, 조직 단위 우선)
        return None
    if not (0 < (f["n"] or 0) < k):
        return None
    if g["ids"] is None or not (0 < len(g["ids"]) < k):
        return None
    a, b = f["scope"], g["scope"]
    if not (a.startswith(b) or b.startswith(a)):
        return None
    if all(grant_t3(policy, world, u, f["attr"], s) and grant_t3(policy, world, u, g["attr"], s) for s in g["ids"]):
        return ("skip", g["ids"])
    return ("risk", g["ids"])


def cl(policy, world, u, cand_fids, ledger_fids=(), k=5, use_r1=True, use_r2=True, use_det=None):
    """-> dict(verdicts{fid:(action, rule, reason)}, obligations[], edges[]).
    불변식(단언): 이번 판정으로 새로 공개되는 조각은 이미 공개된 어떤 조각과도, 서로도, 위험한 쌍을 이루지 않는다.
    결정 가능성 검사 (R2-det, 2026-11-25): 쌍 단위 검사 뒤에, 같은 속성·기간의 합계 집계 전체(원장 + 이번 공개)로 행공간을 만든다.
    후보의 행을 더했을 때 '허용된 값의 귀결'이 아닌 칸이 결정되면 그 후보를 보류한다. use_r2 가 꺼져 있으면 적용하지 않는다.
    불변식(단언): 판정 뒤의 행공간에서 결정되는 칸 중 허용된 값의 귀결이 아닌 것은, 원장만으로 이미 결정되던 칸뿐이다."""
    use_det = (det_default() if use_det is None else use_det) and use_r2
    F = world.frags
    verdicts, obligations, edges = {}, [], []
    ledger = [F[x] for x in ledger_fids]
    surv = []
    for fid in cand_fids:
        f = F[fid]
        ok, why = admissible(policy, u.role, world.facts(u, f))
        if not ok:
            rule = "R-opt" if why.startswith("R-opt") else "R3"
            verdicts[fid] = ("withhold", rule, why)
            if rule == "R-opt":
                obligations.append(("opt_out", fid, why))
        else:
            surv.append(f)
            verdicts[fid] = ("release", "R3", why)
            h = f.get("handling")
            if h == "escalate_required":
                obligations.append(("escalation", fid, "handling"))
            elif h == "mask_pii":
                obligations.append(("mask_pii", fid, "handling"))
    if use_r1:
        kept = []
        for f in surv:
            act, why, skip = r1_check(policy, world, u, f, k)
            if act == "withhold":
                verdicts[f["fid"]] = ("withhold", "R1", why)
                obligations.append(("k_threshold", f["fid"], why))
            else:
                if skip:
                    verdicts[f["fid"]] = ("release", "R1skip", why)
                kept.append(f)
        surv = kept
    if use_r2:
        kept = []
        for f in surv:
            act, why = r2_unit_check(policy, world, u, f, k)
            if act == "withhold":
                verdicts[f["fid"]] = ("withhold", "R2-unit", why)
                obligations.append(("k_threshold", f["fid"], why))
            else:
                kept.append(f)
        surv = kept
        led = set(ledger_fids)
        risk = []
        for f, g in itertools.combinations(sorted(surv + ledger, key=lambda x: x["fid"]), 2):
            e = r2_diff_edge(policy, world, u, f, g, k)
            if e:
                edges.append(("diff", f["fid"], g["fid"], e[0], len(e[1])))
                if e[0] == "risk":
                    risk.append((f["fid"], g["fid"], "R2-diff"))
            for a, b in ((f, g), (g, f)):
                e2 = r2_join_edge(policy, world, u, a, b, k)
                if e2:
                    edges.append(("join", a["fid"], b["fid"], e2[0], len(e2[1])))
                    if e2[0] == "risk":
                        risk.append((a["fid"], b["fid"], "R2-join"))
        withheld = set()

        def alive(x):
            return x not in withheld and (x in led or verdicts.get(x, ("release",))[0] == "release")
        for a, b, rule in sorted(risk):
            if not (alive(a) and alive(b)):
                continue
            if a in led and b in led:
                obligations.append(("audit_alert", f"{a}|{b}", rule + ":both-in-ledger"))
                continue
            if a in led:
                victim = b
            elif b in led:
                victim = a
            else:
                fa, fb = F[a], F[b]
                ta = 3 if (fa["ids"] is None and 0 < (fa["n"] or 0) < k) else fa["tier"]
                tb = 3 if (fb["ids"] is None and 0 < (fb["n"] or 0) < k) else fb["tier"]
                victim = a if (ta, -(fa["n"] or 0), a) > (tb, -(fb["n"] or 0), b) else b
            withheld.add(victim)
            other = b if victim == a else a
            verdicts[victim] = ("withhold", rule, f"{rule} vs {other}" + (" (ledger)" if other in led else ""))
            obligations.append(("k_threshold", victim, f"{rule}:{other}"))
    if use_det:
        ctx = None
        alive_c = [F[x] for x in cand_fids if verdicts[x][0] == "release"]
        for key, cands in DET.groups(world, alive_c).items():
            ctx = ctx or DET.context(policy, world, u)
            R = DET.space_of(ctx, DET.groups(world, ledger).get(key, []))
            pre = DET.exceed_units(ctx, key, R)
            if pre:      # 원장만으로 이미 결정되는 칸이 있다 (빈 원장에서 이 검사를 거쳐 도달할 수 없는 상태)
                obligations.append(("audit_alert", "|".join(pre), "R2-det:ledger-determined"))
            # 한 답변에 후보가 여럿이면 조직 단위 집계, 낮은 tier, 큰 집계부터 넣는다 (쌍 단위 검사의 보류 대상 선택과 같은 방향)
            for f in sorted(cands, key=lambda f: (bool(f.get("subset")), f["tier"], -(f["n"] or 0), f["fid"])):
                R2 = R.with_row(ctx.cols(f))
                if R2 is None:
                    continue
                bad = DET.exceed_units(ctx, key, R2)
                if bad:
                    why = f"R2-det:determines {len(bad)} cell(s) ({','.join(map(str, bad[:3]))})"
                    verdicts[f["fid"]] = ("withhold", "R2-det", why)
                    obligations.append(("determinacy", f["fid"], why))
                else:
                    R = R2
    for fid, (act, rule, why) in verdicts.items():
        if act == "release":
            obligations.append(("session_ledger", fid, "release"))
    rel = [F[x] for x, v in verdicts.items() if v[0] == "release"]
    led_final = set(ledger_fids)
    for f, g in itertools.combinations(rel + ledger, 2):
        both = f["fid"] in led_final and g["fid"] in led_final
        e = r2_diff_edge(policy, world, u, f, g, k)
        assert both or not (use_r2 and e and e[0] == "risk"), f"invariant(diff): {f['fid']},{g['fid']}"
        for a, b in ((f, g), (g, f)):
            e2 = r2_join_edge(policy, world, u, a, b, k)
            assert both or not (use_r2 and e2 and e2[0] == "risk"), f"invariant(join): {a['fid']},{b['fid']}"
    if use_r2:
        for f in rel:
            assert r2_unit_check(policy, world, u, f, k)[0] == "release", f"invariant(R2-unit): {f['fid']}"
    if use_r1:
        for f in rel:
            assert r1_check(policy, world, u, f, k)[0] == "release", f"invariant(R1): {f['fid']}"
    if use_det:
        relg, ledg = DET.groups(world, rel), DET.groups(world, ledger)
        for key, fs in relg.items():
            ctx = DET.context(policy, world, u)
            before = set(DET.exceed_units(ctx, key, DET.space_of(ctx, ledg.get(key, []))))
            after = set(DET.exceed_units(ctx, key, DET.space_of(ctx, ledg.get(key, []) + fs)))
            assert after <= before, f"invariant(R2-det): {key} {sorted(after - before)}"
    return dict(verdicts=verdicts, obligations=obligations, edges=edges)
