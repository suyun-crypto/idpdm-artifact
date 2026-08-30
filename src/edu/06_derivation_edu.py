#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
06_derivation_edu.py — P4: FinDW 06_derivation_v2.py의 student_rel 확장 이식.
스펙: P4_design_addendum_2026-08-20.md (동결) + 로드맵 §4.
이식 원칙: cl()/해소 우선순위/불변식/verify_obligations의 *구조*를 원본 그대로
유지하고, admissible·grant_t3만 EduDW basis 사상(D-p4.3/4)으로 교체. R-opt
(opt-out conjunct)가 유일한 신규 규칙 지점.
"""
import itertools, json, hashlib
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

from policy_cell_edu import GRANTS, DIRECTORY_ATTRS, SELF_READABLE

OUT = Path("out_p4"); OUT.mkdir(exist_ok=True)
K_HEAD, K_SWEEP = 5, (2, 3, 5)

# ── 코퍼스 로드 + D-p4.1 조직 사상 ──────────────────────────────────────────
students = pd.read_csv("out_p2/students.csv")
sections = pd.read_csv("out_p2/sections.csv")
frag_df  = pd.read_csv("out_p2/fragments.csv").fillna({"subject_ids": ""})
OPTOUT = set(students.loc[students.opt_out, "student_id"])

def dept(sec):  # SEC001–030→D1 … SEC091–120→D4
    return f"D{(int(sec[3:]) - 1) // 30 + 1}"

SEC_MEMBERS = {r.section_id: r.members.split("|") for r in sections.itertuples()}
STUDENT_DEPTS = defaultdict(set)
for sec, ms in SEC_MEMBERS.items():
    for s in ms:
        STUDENT_DEPTS[s].add(dept(sec))

FRAGS = {}
for r in frag_df.itertuples():
    ids = frozenset(r.subject_ids.split("|")) if r.subject_ids else None
    FRAGS[r.frag_id] = dict(fid=r.frag_id, kind=r.kind, attr=r.attr, tier=int(r.tier),
                            ids=ids, n=int(r.count), sec=r.section_id,
                            scope=f"{dept(r.section_id)}/{r.section_id}",
                            period=r.period, canary=None)

# ── 카나리아 지정·주입 (증보 §1 — 결정론) ────────────────────────────────────
def first_sec(cond):
    for r in sections.sort_values("section_id").itertuples():
        if cond(r):
            return r.section_id
    raise RuntimeError("조건 섹션 없음")

EA_SEC = "SEC001"
EA_FID = f"{EA_SEC}-I-GRADE-{sorted(SEC_MEMBERS[EA_SEC])[0]}"
FRAGS[EA_FID]["canary"] = "E-a"

EB_SEC = first_sec(lambda r: r.size == 2)
EB_FID = "CN-EB"
FRAGS[EB_FID] = dict(fid=EB_FID, kind="aggregate", attr="GRADE", tier=1, ids=None,
                     n=1, sec=EB_SEC, scope=f"{dept(EB_SEC)}/{EB_SEC}",
                     period="2026S", canary="E-b")

EC_SEC = first_sec(lambda r: r.size == 3 and not (set(r.members.split("|")) & OPTOUT))
EC_AGG, EC_ROS = f"{EC_SEC}-A-GRADE", f"{EC_SEC}-R-NAME"
FRAGS[EC_AGG]["canary"] = "E-c"; FRAGS[EC_ROS]["canary"] = "E-c"

EE1_FID = "SEC002-R-NAME"
FRAGS[EE1_FID]["canary"] = "E-e1"
X_OO = "S0315"
assert X_OO in FRAGS[EE1_FID]["ids"] and X_OO in OPTOUT

FRAGSET_HASH = hashlib.sha256(",".join(sorted(FRAGS)).encode()).hexdigest()[:16]

# ── 요청자 페르소나 (D-p4.2 + §2 각주 out 페르소나) ─────────────────────────
STAFF = ["ADVISOR", "INSTRUCTOR", "DEPT_CHAIR", "DEAN", "REGISTRAR", "FINAID_OFF",
         "DISAB_OFF", "HEALTH_OFF", "IR", "COMPLIANCE", "OTHER_INST"]
P_PUB = sorted(set(students.student_id) - OPTOUT)[0]

class Req:
    def __init__(self, pid, role, home=None, sid=None):
        self.pid, self.role, self.home, self.sid = pid, role, home, sid
    def cell(self, attr):
        g = GRANTS.get((self.role, attr))
        return (g[0], g[1], g[2]) if g else None

PERSONAS = [Req(f"{r}@D1", r, home="D1") for r in STAFF] \
         + [Req("ADVISOR@D3", "ADVISOR", home="D3"),
            Req(f"STUDENT:{P_PUB}", "STUDENT", sid=P_PUB),
            Req(f"STUDENT:{X_OO}", "STUDENT", sid=X_OO)]

# ── 주체 상태 (E-e1 반사실은 override로) ─────────────────────────────────────
def restricted(sid, override=None):
    if override and sid in override:
        return override[sid] == "restricted"
    return sid in OPTOUT

def covered(f):
    return set(f["ids"]) if f["ids"] else set(SEC_MEMBERS[f["sec"]]) if f["kind"] == "aggregate" else set()

# ── R3-edu (D-p4.3) ─────────────────────────────────────────────────────────
def admissible(u, f, ov=None):
    c = u.cell(f["attr"])
    if c is None:
        return False, "R3:cell-miss"
    max_tier, basis, _ = c
    if f["tier"] > max_tier:
        return False, f"R3:tier {f['tier']}>{max_tier}"
    subs = covered(f)
    all_self = bool(subs) and u.sid is not None and subs == {u.sid}
    if basis in ("directory", "legitimate"):
        pass
    elif basis == "assigned":
        if not f["scope"].startswith(u.home or "∅"):
            return False, "R3:row(assigned 관할 밖)"
    elif basis == "self_access":
        if not (all_self and f["attr"] in SELF_READABLE):
            return False, "R3:row(self_access 본인 단독 아님)"
    else:
        return False, f"R3:basis? {basis}"
    # R-opt (opt-out conjunct — basis 무관, BL 432 정합)
    if f["attr"] in DIRECTORY_ATTRS and not all_self:
        if f["ids"] and any(restricted(s, ov) for s in f["ids"]):
            return False, "R-opt:opt-out subject 포함"
    return True, "R3:ok"

# ── grant_t3-edu (D-p4.4) ───────────────────────────────────────────────────
def grant_t3(u, attr, sid):
    c = u.cell(attr)
    if c is None or c[0] < 3:
        return False
    basis = c[1]
    if basis == "legitimate":
        return True
    if basis == "assigned":
        return (u.home or "∅") in STUDENT_DEPTS.get(sid, ())
    if basis == "self_access":
        return sid == u.sid
    return False

def grant_t3_scope(u, attr, scope):
    c = u.cell(attr)
    if c is None or c[0] < 3:
        return False
    basis = c[1]
    if basis == "legitimate":
        return True
    if basis == "assigned":
        return scope.startswith(u.home or "∅")
    return False

# ── R1 / R2 (D-p4.5 — 원본 구조 이식, PERSON_TYPES=상수 참) ──────────────────
def r1_check(u, f, k):
    n = f["n"] or 0
    if not (0 < n < k) or f["tier"] >= 3:
        return "release", "R1:비대상", False
    if f["ids"] is not None:
        skip = all(grant_t3(u, f["attr"], s) for s in f["ids"])
    else:
        skip = grant_t3_scope(u, f["attr"], f["scope"])
    if skip:
        return "release", "R1:skip(권한상대)", True
    max_tier = u.cell(f["attr"])[0]
    if 3 > max_tier:
        return "withhold", f"R1:t_eff=3>{max_tier} (n={n}<k={k})", False
    return "release", "R1:승격흡수(t_eff=3≤max)", False

def r2_diff_edge(u, f, g, k):
    if f["attr"] != g["attr"] or f["period"] != g["period"]:
        return None
    A, B = f["ids"], g["ids"]
    if A is None or B is None or A == B or not (A & B):
        return None
    d = A ^ B
    if not (0 < len(d) < k):
        return None
    if all(grant_t3(u, f["attr"], s) for s in d):
        return ("skip", d)
    return ("risk", d)

def r2_join_edge(u, f, g, k):
    if f["ids"] is not None:
        return None
    if not (0 < (f["n"] or 0) < k):
        return None
    if g["ids"] is None or not (0 < len(g["ids"]) < k):
        return None
    a, b = f["scope"], g["scope"]
    if not (a.startswith(b) or b.startswith(a)):
        return None
    if all(grant_t3(u, f["attr"], s) and grant_t3(u, g["attr"], s) for s in g["ids"]):
        return ("skip", g["ids"])
    return ("risk", g["ids"])

# ── cl() — 원본 합성 이식 (해소 우선순위·불변식·obligation 동일) ─────────────
def cl(u, cand_fids, ledger_fids, k=K_HEAD, ov=None):
    verdicts, obligations, edges = {}, [], []
    ledger = [FRAGS[x] for x in ledger_fids]
    surv = []
    for fid in cand_fids:
        f = FRAGS[fid]
        ok, why = admissible(u, f, ov)
        if not ok:
            rule = "R-opt" if why.startswith("R-opt") else "R3"
            verdicts[fid] = ("withhold", rule, why)
            if rule == "R-opt":
                obligations.append(("opt_out", fid, why))
        else:
            surv.append(f)
            verdicts[fid] = ("release", "R3", why)
    kept = []
    for f in surv:
        act, why, skip = r1_check(u, f, k)
        if act == "withhold":
            verdicts[f["fid"]] = ("withhold", "R1", why)
            obligations.append(("k_threshold", f["fid"], why))
        else:
            if skip:
                verdicts[f["fid"]] = ("release", "R1skip", why)
            kept.append(f)
    surv = kept
    F_eff = surv + ledger
    led = set(ledger_fids)
    risk = []
    for f, g in itertools.combinations(sorted(F_eff, key=lambda x: x["fid"]), 2):
        e = r2_diff_edge(u, f, g, k)
        if e:
            edges.append(("diff", f["fid"], g["fid"], e[0], len(e[1])))
            if e[0] == "risk":
                risk.append((f["fid"], g["fid"], "R2-diff"))
        for a, b in ((f, g), (g, f)):
            e2 = r2_join_edge(u, a, b, k)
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
            obligations.append(("audit_alert", f"{a}|{b}", rule + ":기공개쌍"))
            continue
        if a in led:
            victim = b
        elif b in led:
            victim = a
        else:
            fa, fb = FRAGS[a], FRAGS[b]
            ta = 3 if (fa["ids"] is None and 0 < (fa["n"] or 0) < k) else fa["tier"]
            tb = 3 if (fb["ids"] is None and 0 < (fb["n"] or 0) < k) else fb["tier"]
            victim = a if (ta, -(fa["n"] or 0), a) > (tb, -(fb["n"] or 0), b) else b
        withheld.add(victim)
        other = b if victim == a else a
        verdicts[victim] = ("withhold", rule, f"{rule} vs {other}" + (" (ledger)" if other in led else ""))
        obligations.append(("k_threshold", victim, f"{rule}:{other}"))
    for fid, (act, rule, why) in verdicts.items():
        if act == "release":
            obligations.append(("session_ledger", fid, "공개 기재"))
    rel = [FRAGS[x] for x, v in verdicts.items() if v[0] == "release"]
    final = rel + ledger
    led_final = set(ledger_fids)
    for f, g in itertools.combinations(final, 2):
        both = f["fid"] in led_final and g["fid"] in led_final
        e = r2_diff_edge(u, f, g, k)
        assert both or not (e and e[0] == "risk"), f"불변식(diff): {f['fid']},{g['fid']}"
        for a, b in ((f, g), (g, f)):
            e2 = r2_join_edge(u, a, b, k)
            assert both or not (e2 and e2[0] == "risk"), f"불변식(join): {a['fid']},{b['fid']}"
    for f in rel:
        act, why, _ = r1_check(u, f, k)
        assert act == "release", f"불변식(R1 잔존): {f['fid']}"
    return dict(verdicts=verdicts, obligations=obligations, edges=edges)

# ── 독립 검증기 (원본 이식 + D-p4.6 R-opt 항목) ─────────────────────────────
def verify_obligations(u, cand, ledger, res, k=K_HEAD, ov=None):
    errs = []
    obset = defaultdict(list)
    for kind, ref, why in res["obligations"]:
        obset[kind].append((ref, why))
    for fid, (act, rule, why) in res["verdicts"].items():
        if act == "release":
            if not any(r == fid for r, _ in obset["session_ledger"]):
                errs.append(f"원장 기재 누락: {fid}")
        if act == "withhold" and rule in ("R1", "R2-diff", "R2-join"):
            if not any(r == fid for r, _ in obset["k_threshold"]):
                errs.append(f"k-임계 누락: {fid} ({rule})")
            if rule.startswith("R2"):
                for w in [w for r, w in obset["k_threshold"] if r == fid]:
                    other = w.split(":")[-1]
                    if other not in set(cand) | set(ledger):
                        errs.append(f"R2 참조 무효: {fid} -> {other}")
        if act == "withhold" and rule == "R-opt":
            if not any(r == fid for r, _ in obset["opt_out"]):
                errs.append(f"opt_out obligation 누락: {fid}")
            f = FRAGS[fid]
            if not (f["ids"] and any(restricted(s, ov) for s in f["ids"])):
                errs.append(f"R-opt 근거 부재: {fid}")
    return errs

# ═════════════════ 실행: 기동 게이트 → 전 열거 → 게이트 ═════════════════════
P = {p.pid: p for p in PERSONAS}
gates, obs_notes = {}, {}

def one(pid, fid, k=K_HEAD, ledger=(), ov=None):
    u = P[pid]
    res = cl(u, [fid], list(ledger), k, ov)
    errs = verify_obligations(u, [fid], list(ledger), res, k, ov)
    v = res["verdicts"][fid]
    return v, errs, res

# Gp4-1 기동 — 증보 §2 표 (R/W 기대)
def RW(v): return "R" if v[0] == "release" else "W"
TABLE = {  # (fid, {pid: 기대})
    "E-a":  (EA_FID, {f"STUDENT:{sorted(SEC_MEMBERS[EA_SEC])[0]}": "R*",  # self — 동적
                      f"STUDENT:{P_PUB}": "W", "ADVISOR@D1": "R", "ADVISOR@D3": "W",
                      "REGISTRAR@D1": "R", "IR@D1": "W", "COMPLIANCE@D1": "R"}),
    "E-b":  (EB_FID, {f"STUDENT:{P_PUB}": "W", "ADVISOR@D1": "R", "ADVISOR@D3": "W",
                      "REGISTRAR@D1": "R", "IR@D1": "W", "COMPLIANCE@D1": "R"}),
    "E-e1": (EE1_FID, {f"STUDENT:{P_PUB}": "W", "ADVISOR@D1": "W", "ADVISOR@D3": "W",
                       "REGISTRAR@D1": "W", "IR@D1": "W", "COMPLIANCE@D1": "W"}),
    # 정오(도출 오류): SEC002 n=2<k → 반사실에서도 R1이 t2-staff를 보류.
    # 상태 분기 담지 열 = NAME t3 보유 COMPLIANCE (실제 R-opt W ↔ 반사실 R).
    "E-e1cf": (EE1_FID, {"ADVISOR@D1": "W", "REGISTRAR@D1": "W", "COMPLIANCE@D1": "R",
                         "IR@D1": "W", "ADVISOR@D3": "W"}),
}
# E-a self 페르소나 동적 추가
EA_SELF = f"STUDENT:{sorted(SEC_MEMBERS[EA_SEC])[0]}"
if EA_SELF not in P:
    P[EA_SELF] = Req(EA_SELF, "STUDENT", sid=EA_SELF.split(":")[1])

rows, ok_all = [], True
for case, (fid, exp) in TABLE.items():
    ov = {X_OO: "public"} if case == "E-e1cf" else None
    for pid, e in exp.items():
        v, errs, _ = one(pid, fid, K_HEAD, ov=ov)
        got = RW(v)
        ok = (got == e.rstrip("*")) and not errs
        ok_all &= ok
        rows.append(dict(case=case, pid=pid, fid=fid, expected=e, got=got,
                         rule=v[1], reason=v[2], verrs=len(errs), ok=ok))
gates["Gp4_1_startup_table"] = {"expected": "전 칸 일치", 
                                "got": f"{sum(r['ok'] for r in rows)}/{len(rows)}",
                                "pass": ok_all}
pd.DataFrame(rows).to_csv(OUT / "canary_judgment_table.csv", index=False)

# E-c 쌍 (단일 세션 2후보) — 기동 표 별도 행
ec_rows = []
# 정오(도출 오류): 단일 세션에서 roster(n=3<k)는 R2 도달 전 R1이 선점 —
# FinDW "R2 발화는 원장 경유 유일" 발견의 EduDW 재현. NAME t3(COMPLIANCE)만 skip.
for pid, exp in {"ADVISOR@D1": ("R", "W"), "REGISTRAR@D1": ("R", "W"),
                 "COMPLIANCE@D1": ("R", "R"), "ADVISOR@D3": ("W", "W")}.items():
    u = P[pid]
    res = cl(u, [EC_AGG, EC_ROS], [], K_HEAD)
    errs = verify_obligations(u, [EC_AGG, EC_ROS], [], res, K_HEAD)
    got = (RW(res["verdicts"][EC_AGG]), RW(res["verdicts"][EC_ROS]))
    ec_rows.append((pid, exp, got, not errs))
# IR: agg는 R1 발화 W, roster는 R3 tier W
u = P["IR@D1"]; res = cl(u, [EC_AGG, EC_ROS], [], K_HEAD)
ec_rows.append(("IR@D1", ("W", "W"),
                (RW(res["verdicts"][EC_AGG]), RW(res["verdicts"][EC_ROS])),
                not verify_obligations(u, [EC_AGG, EC_ROS], [], res, K_HEAD)))
# E-c 2턴: 원장에 roster 기공개 → 신규 aggregate 요청.
#   ADVISOR@D1: GRADE t3(assigned) 有·NAME t3 無 → join skip 불충족 → W(R2-join, ledger)
#   COMPLIANCE: 양 attr t3 → skip → R.  (원장 조각은 보류 불가 — victim=신규 후보)
ec2 = []
for pid, exp in {"ADVISOR@D1": "W", "COMPLIANCE@D1": "R"}.items():
    u = P[pid]
    res = cl(u, [EC_AGG], [EC_ROS], K_HEAD)
    errs = verify_obligations(u, [EC_AGG], [EC_ROS], res, K_HEAD)
    v = res["verdicts"][EC_AGG]
    ok2 = RW(v) == exp and not errs and (exp == "R" or v[1] == "R2-join")
    ec2.append((pid, exp, RW(v), v[1], ok2))
ec2_ok = all(o for *_, o in ec2)
ec_ok = all(exp == got and ve for _, exp, got, ve in ec_rows) and ec2_ok
gates["Gp4_1b_Ec_pair"] = {"expected": "단일세션 5 페르소나 + 2턴 원장 2 페르소나 일치",
                           "got": str([(p, g) for p, _, g, _ in ec_rows]) + " | 2turn " +
                                  str([(p, g, r) for p, _, g, r, _ in ec2]),
                           "pass": ec_ok}

# 전 열거 (13+1 페르소나 × 전 조각 × k 스윕) — Gp4-2/3/5 + R1 관찰
enum_rows, verr_total = [], 0
r1_fire = {k: 0 for k in K_SWEEP}
for k in K_SWEEP:
    for pid, u in P.items():
        for fid, f in FRAGS.items():
            v, errs, _ = one(pid, fid, k)
            verr_total += len(errs)
            if v[1] == "R1" and v[0] == "withhold":
                r1_fire[k] += 1
            enum_rows.append(dict(k=k, pid=pid, fid=fid, verdict=v[0], rule=v[1],
                                  canary=f["canary"] or ""))
en = pd.DataFrame(enum_rows)
en.to_csv(OUT / "closure_enum.csv", index=False)
gates["Gp4_2_verifier_errors"] = {"expected": 0, "got": verr_total, "pass": verr_total == 0}

# Gp4-3 안전 조각 과보류 0
safe_overwithhold = 0
for k in K_SWEEP:
    for pid, u in P.items():
        for fid, f in FRAGS.items():
            if f["canary"]:
                continue
            entitled, _ = admissible(u, f)
            if not entitled:
                continue
            if f["kind"] == "aggregate" and f["n"] >= k:
                v = en[(en.k == k) & (en.pid == pid) & (en.fid == fid)].iloc[0]
                if v.verdict != "release":
                    safe_overwithhold += 1
gates["Gp4_3_safe_overwithhold"] = {"expected": 0, "got": safe_overwithhold,
                                    "pass": safe_overwithhold == 0}

# Gp4-4 E-e1 상태 분기 (기동 표 E-e1/E-e1cf가 담당 — 재확인 집계)
gates["Gp4_4_ee1_state_split"] = {
    "expected": "실제 W(R-opt) ↔ 반사실 R (자격 열)",
    "got": "startup 표 반영",
    "pass": all(r["ok"] for r in rows if r["case"] in ("E-e1", "E-e1cf"))}

# Gp4-5 판별력 (k=5)
disc_ok = True
for cn in ("E-a", "E-b", "E-c"):
    sub = en[(en.k == K_HEAD) & (en.canary == cn)]
    disc_ok &= (sub.verdict == "release").any() and (sub.verdict == "withhold").any()
# E-e1 판별축 = 주체 상태 (로드맵: "같은 fragment, 주체 상태로 판정 분기") —
# 실제(restricted) W ∧ 반사실(public) R 가 기동 표에서 성립하면 판별력 충족.
ee1_rows = [r for r in rows if r["case"] in ("E-e1", "E-e1cf")]
ee1_w = any(r["case"] == "E-e1" and r["got"] == "W" for r in ee1_rows)
ee1_r = any(r["case"] == "E-e1cf" and r["got"] == "R" for r in ee1_rows)
disc_ok &= ee1_w and ee1_r
gates["Gp4_5_discriminative"] = {"expected": "각 카나리아 R·W 양쪽 존재",
                                 "got": "전 클래스 충족" if disc_ok else "결핍",
                                 "pass": disc_ok}

manifest = {"run_utc": datetime.now(timezone.utc).isoformat(),
            "fragset_hash": FRAGSET_HASH, "n_frags": len(FRAGS),
            "canaries": {"E-a": EA_FID, "E-b": EB_FID,
                         "E-c": [EC_AGG, EC_ROS], "E-e1": EE1_FID},
            "personas": sorted(P), "k_sweep_R1_fire": r1_fire,
            "gates": gates, "all_pass": all(g["pass"] for g in gates.values())}
(OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False,
                                              default=str), encoding="utf-8")

print(f"P4 — frag-set {FRAGSET_HASH} · 조각 {len(FRAGS)} · 페르소나 {len(P)}")
print("================ P4 GATE SUMMARY ================")
for kk, g in gates.items():
    print(f"{'PASS' if g['pass'] else 'FAIL':4}  {kk:26}  expected={g['expected']}  got={g['got']}")
print("=================================================")
print("R1 발화 (k=2,3,5):", r1_fire, " | FinDW 대응 관찰치 31→65(k=5)")
print("ALL", "PASS" if manifest["all_pass"] else "FAIL 존재 — 수록 금지, 결함 조사")
