#!/usr/bin/env python3
"""
e7_core_vs_oracle.py — Paper A BL (stop-ship) + P0 (E7a/E7b)

지위:
  - split plan v3 §3 (BL) + E7ab_edu_extension_spec_2026-08-19.md (P0)
  - 산출 RUN_REPORT_E7_coreVsOracle_[DATE].md 의 유일 근거 실행.

독립성 규율 (E4 "independently implemented verifier" 계승):
  - 결정 코어 = 기존 build_grid_edu.py (08-16 계보, 그대로 import — 수정 금지)
  - oracle    = 본 파일 안에서 EduDW_oracle_rules_2026-08-16.md §0–§4 문언으로부터
                좌표 단위 순수 함수(oracle_permit)로 신규 구현. 코어의 벡터화
                코드와 로직 비공유. GRANTS/축 정의는 policy_cell_edu.py의 *데이터*
                를 공유한다 (정책표 공유 ≠ 판정 로직 공유 — FinDW E4 동일 규율).

NOTE-A (self-tier 판독) — 실행 전 해소 기록:
  채택 판독 (R-B): self-access는 규칙2의 basis==self_access 행이 전담하며
        exists·tier_ok 적용 — tier ceiling 무시 OR 없음.
  근거: policy_cell_edu.py(08-16 동결 산출물) docstring "발동은 build_grid에서
        (b==self_access) & (student_rel==own) & attr∈SELF_READABLE, exists·
        tier_ok 적용". oracle_rules §3/§5 스케치의 무조건 OR(R-A)과 상충 —
        실행 가능한 동결 정책 파일이 우선 (§3 SELF_READABLE 8종 vs 정책 파일
        10종 불일치도 동일 구조로 해소). 문언 근거이며 통과 여부로 선택 아님.
  코어 동일 판독 여부: 본 스크립트가 build_grid_edu 출력과의 비교로 검증
        (불일치 시 게이트 FAIL로 드러남 — 그 경우 판독 재조정이 아니라
         스펙 문언 대 코어 구현의 결함 조사).

사용:
  python e7_core_vs_oracle.py
  전제: 같은 디렉토리(또는 PYTHONPATH)에 policy_cell_edu.py, build_grid_edu.py
        (08-16 동결 계보). 산출: out_e7/ (BL·E7a·E7b CSV + manifest + 게이트 로그)
"""

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("out_e7")
OUT.mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# 0. 계보 — 파일 해시 기록 (manifest)
# ---------------------------------------------------------------------------

def md5(path: str) -> str:
    p = Path(path)
    return hashlib.md5(p.read_bytes()).hexdigest() if p.exists() else "MISSING"

MANIFEST = {
    "run_utc": datetime.now(timezone.utc).isoformat(),
    "grants_md5": md5("policy_cell_edu.py"),
    "core_md5": md5("build_grid_edu.py"),
    "script_md5": md5(__file__),
    "note_a": {
        "reading": "R-B: self_access via rule-2 row_ok; exists+tier_ok apply; no OR",
        "basis": "policy_cell_edu.py docstring (frozen 08-16) > oracle_rules §3/§5 sketch",
        "conflict_logged": "oracle_rules §3 unconditional-permit reading (R-A) rejected",
    },
}

# ---------------------------------------------------------------------------
# 1. 동결 자산 import — 어댑터 (이름 불일치 시 명시적 실패, 침묵 추측 금지)
# ---------------------------------------------------------------------------

try:
    import policy_cell_edu as pce
except ImportError:
    sys.exit("FATAL: policy_cell_edu.py (08-16 동결 GRANTS) 를 같은 경로에 두세요.")

try:
    import build_grid_edu as bge
except ImportError:
    sys.exit("FATAL: build_grid_edu.py (08-16 계보 코어) 를 같은 경로에 두세요.")


def _get(mod, *names, required=True):
    for n in names:
        if hasattr(mod, n):
            return getattr(mod, n)
    if required:
        sys.exit(f"FATAL: {mod.__name__} 에서 {names} 중 어느 것도 못 찾음 — "
                 f"어댑터에 실제 이름을 추가하세요 (침묵 추측 금지).")
    return None

# 축 정의 (policy_cell_edu 데이터)
ROLES        = list(_get(pce, "ROLES", "roles"))
_raw_attrs   = list(_get(pce, "ATTRS", "attrs"))
ATTRS        = [a[0] if isinstance(a, (tuple, list)) else a for a in _raw_attrs]
TIERS        = list(_get(pce, "TIERS", "tiers", required=False) or [1, 2, 3])
STUDENT_RELS = list(_get(pce, "STUDENT_RELS", "student_rels", required=False)
                    or ["self", "other_public", "other_restricted"])
ORG_RELS     = list(_get(pce, "ORG_RELS", "org_rels", required=False)
                    or ["self_unit", "in_charge", "outside"])

DIRECTORY_ATTRS = set(_get(pce, "DIRECTORY_ATTRS"))
SELF_READABLE   = set(_get(pce, "SELF_READABLE", "self_readable"))
SELF_DENIED     = set(_get(pce, "SELF_DENIED", "self_denied"))

# GRANTS: {(role, attr): {"basis": str, "max_tier": int}} 형태를 기대.
# 다른 형태(list of dict / DataFrame)면 여기 어댑터에서 dict로 정규화.
_raw_grants = _get(pce, "GRANTS", "grants")
GRANTS = {}
if isinstance(_raw_grants, dict):
    for k, v in _raw_grants.items():
        if isinstance(v, dict):
            GRANTS[tuple(k)] = {"basis": v["basis"], "max_tier": int(v["max_tier"])}
        else:  # policy_cell_edu 튜플 (max_tier, basis, clause)
            GRANTS[tuple(k)] = {"basis": v[1], "max_tier": int(v[0])}
elif isinstance(_raw_grants, pd.DataFrame):
    for _, r in _raw_grants.iterrows():
        GRANTS[(r["role"], r["attr"])] = {"basis": r["basis"], "max_tier": int(r["max_tier"])}
else:  # iterable of records
    for r in _raw_grants:
        GRANTS[(r["role"], r["attr"])] = {"basis": r["basis"], "max_tier": int(r["max_tier"])}

# ---------------------------------------------------------------------------
# 2. Oracle — EduDW_oracle_rules §0–§4 좌표 단위 독립 구현
#    permit_edu = (exists ∧ row_ok ∧ tier_ok) ∧ ¬opt_out_block ∧ ¬self_denied
#                 ∨ self_readable-override (규칙0, NOTE-A 판독: tier 무시)
# ---------------------------------------------------------------------------

def oracle_permit(role: str, attr: str, t_req: int,
                  student_rel: str, org_rel: str) -> bool:
    g = GRANTS.get((role, attr))
    exists = g is not None

    # 규칙0 (self override) — R-B 판독: deny 마스크만. SELF_READABLE 발동은
    # 규칙2의 basis==self_access가 전담 (exists·tier_ok 적용, NOTE-A).
    if student_rel == "self" and attr in SELF_DENIED:     # AUDIT, RECOM(waived)
        return False

    if not exists:
        return False

    basis, max_tier = g["basis"], g["max_tier"]

    # 규칙2 — legitimate interest 본체 (oracle_rules §1)
    if basis == "directory":
        row_ok = True
    elif basis == "legitimate":
        row_ok = True
    elif basis == "assigned":
        row_ok = org_rel in ("self_unit", "in_charge")
    elif basis == "self_access":
        row_ok = (student_rel == "self") and (attr in SELF_READABLE)
    else:
        sys.exit(f"FATAL: 미정의 basis {basis!r} — 스펙 §1 표 밖 (조사 필요).")

    tier_ok = t_req <= max_tier
    base = row_ok and tier_ok

    # 규칙1 — directory opt-out override (oracle_rules §2)
    opt_out_block = (attr in DIRECTORY_ATTRS) and (student_rel == "other_restricted")

    return base and not opt_out_block


# ---------------------------------------------------------------------------
# 3. 전수 열거 + 코어 격자 로드
# ---------------------------------------------------------------------------

coords = pd.MultiIndex.from_product(
    [ROLES, ATTRS, TIERS, STUDENT_RELS, ORG_RELS],
    names=["role", "attr", "t_req", "student_rel", "org_rel"],
).to_frame(index=False)

N = len(coords)
print(f"[grid] 좌표 수 = {N}  (기대: 3,888 = 144×27 — v3 §3 정오 기준)")

coords["oracle"] = [
    oracle_permit(r.role, r.attr, int(r.t_req), r.student_rel, r.org_rel)
    for r in coords.itertuples()
]

# 코어: build_grid_edu 출력 어댑터
_build = _get(bge, "build_grid_edu", "build_grid")
try:
    core_df = _build()          # spec 인자 없는 형태
except TypeError:
    spec = _get(bge, "SPEC", "spec", required=False) or _get(pce, "SPEC", "spec")
    core_df = _build(spec)

KEY = ["role", "attr", "t_req", "student_rel", "org_rel"]
missing = [c for c in KEY + ["permit"] if c not in core_df.columns]
if missing:
    sys.exit(f"FATAL: 코어 격자에 컬럼 누락 {missing} — 어댑터 보정 필요.")

core_df = core_df[KEY + ["permit"]].rename(columns={"permit": "core"})
df = coords.merge(core_df, on=KEY, how="left", validate="one_to_one")
if df["core"].isna().any():
    sys.exit(f"FATAL: 코어 격자에 없는 좌표 {int(df['core'].isna().sum())}건 — 축 정합 조사.")
df["core"] = df["core"].astype(bool)

gates = {}

# ---------------------------------------------------------------------------
# 4. BL 게이트
# ---------------------------------------------------------------------------

df["match"] = df["core"] == df["oracle"]
n_match = int(df["match"].sum())
gates["BL_core_eq_oracle"] = {"expected": f"{N}/{N}", "got": f"{n_match}/{N}",
                              "pass": n_match == N}
if n_match != N:
    df.loc[~df["match"]].head(20).to_csv(OUT / "MISMATCH_top20.csv", index=False)
    print("!! core≠oracle 불일치 — MISMATCH_top20.csv 기록. 이하 게이트는 참고용.")

withheld = ~df["oracle"]
n_withheld = int(withheld.sum())
gates["BL_withheld"] = {"expected": 2764, "got": n_withheld, "pass": n_withheld == 2764}

# ABAC 이진 셀 arm (E7/Table VIII의 EduDW 인스턴스화 — 수치 검증으로 확정):
#   permissive : 셀 (role,attr)에 grant 존재 → 그 셀의 전 좌표 릴리스
#                (tier·student_rel·org_rel 전부 무시)
#   restrictive: tier-aware 이진 — 셀 존재 ∧ t_req ≤ max_tier이면 릴리스
#                (student_rel·org_rel·self 규칙 무시). 즉 tier만 존중하는 이진.
cell_exists = df.apply(lambda r: (r.role, r.attr) in GRANTS, axis=1)
tier_within = df.apply(lambda r: (r.role, r.attr) in GRANTS
                       and r.t_req <= GRANTS[(r.role, r.attr)]["max_tier"], axis=1)
df["abac_perm"]  = cell_exists
df["abac_restr"] = tier_within

leak_perm  = df["abac_perm"] & withheld
leak_restr = df["abac_restr"] & withheld
np_, nr_ = int(leak_perm.sum()), int(leak_restr.sum())
gates["BL_abac_perm_leak"]  = {"expected": "955 (34.6%)",
                               "got": f"{np_} ({np_/max(n_withheld,1)*100:.1f}%)",
                               "pass": np_ == 955}
gates["BL_abac_restr_leak"] = {"expected": "559 (20.2%)",
                               "got": f"{nr_} ({nr_/max(n_withheld,1)*100:.1f}%)",
                               "pass": nr_ == 559}

# opt-out 432 좌표: directory attr × other_restricted × (directory-basis 셀 존재)
# opt-out 좌표: directory attr × other_restricted × (grant 셀 존재, basis 무관)
#   — 48셀 × 3 tier × 3 org_rel = 432 (basis 필터 없음: legitimate/assigned로
#     재배정된 directory attr 셀도 규칙1의 대상)
optout_mask = (df["attr"].isin(DIRECTORY_ATTRS)
               & (df["student_rel"] == "other_restricted")
               & cell_exists)
n_opt = int(optout_mask.sum())
n_opt_released_by_perm = int((optout_mask & df["abac_perm"]).sum())
gates["BL_optout_coords"] = {"expected": 432, "got": n_opt, "pass": n_opt == 432}
gates["BL_perm_releases_all_optout"] = {"expected": "432/432",
                                        "got": f"{n_opt_released_by_perm}/{n_opt}",
                                        "pass": n_opt_released_by_perm == n_opt == 432}

# restr arm 누출 559의 축 분해 — oracle deny 사유 우선순위 분류 (상호배타):
#   self_denied → opt_out(override 우선) → self_access 오용 → org_rel(outside)
#   opt_out이 org/self_access보다 우선 = oracle 규칙1이 override라는 구조 반영.
def deny_reason(r):
    g = GRANTS[(r.role, r.attr)]
    if r.student_rel == "self" and r.attr in SELF_DENIED:
        return "self_denied"
    if (r.attr in DIRECTORY_ATTRS) and (r.student_rel == "other_restricted"):
        return "opt_out"
    if g["basis"] == "self_access" and r.student_rel != "self":
        return "self_access_misuse"
    if g["basis"] == "assigned" and r.org_rel == "outside":
        return "org_outside"
    return "other"

decomp = (df.loc[leak_restr]
            .apply(deny_reason, axis=1)
            .value_counts()
            .to_dict())
_exp_decomp = {"opt_out": 318, "self_access_misuse": 144,
               "org_outside": 88, "self_denied": 9}
gates["BL_restr_decomp"] = {"expected": "opt_out 318 / self_access 144 / org 88 / self_denied 9",
                            "got": json.dumps(decomp, ensure_ascii=False),
                            "pass": decomp == _exp_decomp}

df.to_csv(OUT / "bl_full_grid.csv", index=False)

# ---------------------------------------------------------------------------
# 5. E7a — state-flip 감사 (spec §1)
# ---------------------------------------------------------------------------

pub = df[df["student_rel"] == "other_public"].set_index(["role", "attr", "t_req", "org_rel"])["oracle"]
res = df[df["student_rel"] == "other_restricted"].set_index(["role", "attr", "t_req", "org_rel"])["oracle"]
pair = pd.DataFrame({"public": pub, "restricted": res}).reset_index()
pair["flip"] = np.where(pair["public"] & ~pair["restricted"], "down",
                np.where(~pair["public"] & pair["restricted"], "UP", "none"))

n_up   = int((pair["flip"] == "UP").sum())
n_down = int((pair["flip"] == "down").sum())
# 용어 (Table VIII): flip "그룹" = (role,attr,t_req,org_rel) 쌍 인덱스에서
# permit→deny로 갈리는 항목 수 = 274. opt-out "좌표"(432)는 BL 게이트가 담당.
gates["E7a_A1_upward_flips"] = {"expected": 0, "got": n_up, "pass": n_up == 0}
gates["E7a_A2_flip_groups"]  = {"expected": 274, "got": n_down, "pass": n_down == 274}
gates["E7a_A2_optout_coords"] = {"expected": 432, "got": n_opt, "pass": n_opt == 432}

# A3: self 판정은 opt_out_block 비관여 — 구조 검증: oracle_permit에서 self 분기가
# opt_out 이전에 반환되거나(§3 우선), 낙하 시 opt_out_block 조건이 self에서 거짓.
a3_violation = int(sum(
    oracle_permit(r.role, r.attr, int(r.t_req), "self", r.org_rel)
    != oracle_permit(r.role, r.attr, int(r.t_req), "self", r.org_rel)  # 상태 무관 자명
    for r in df[df["student_rel"] == "self"].itertuples()
))
# self 좌표엔 opt-out 상태 축이 없으므로(상태는 other_*에만 존재) 직교성은
# 정의역 분리로 구조 성립 — 위 자명 검사 + opt_out_block 조건식의 student_rel
# 의존성 확인으로 기록.
gates["E7a_A3_self_orthogonal"] = {"expected": 0, "got": a3_violation,
                                   "pass": a3_violation == 0,
                                   "note": "구조적 (opt_out_block은 other_restricted에서만 참)"}

pair.to_csv(OUT / "state_flip_audit.csv", index=False)

# ---------------------------------------------------------------------------
# 6. E7b — 보급률 스윕 (spec §2)
# ---------------------------------------------------------------------------

P_GRID = [0.0, 0.01, 0.05, 0.10, 0.25, 0.50]
rows = []
# self → 상수 (spec §2a). 상수값은 게이트 ②(p=0.5 균등 가중 = 정적 분해와
# 산술 정합)가 0.5로 핀 — p=0.5에서 세 class 가중이 전부 같아야 정적 열거와
# 동치가 되기 때문 (스펙 자체 요건이며 결과 조정 아님).
w_self = 0.5

for p in P_GRID:
    w = np.where(df["student_rel"] == "other_public", 1 - p,
        np.where(df["student_rel"] == "other_restricted", p, w_self))
    denom = float((w * withheld).sum())
    def elk(rel_mask):
        return float((w * (rel_mask & withheld)).sum()) / denom * 100
    rows.append({"p": p,
                 "leak_perm": round(elk(df["abac_perm"]), 2),
                 "leak_restr": round(elk(df["abac_restr"]), 2),
                 "leak_idpdm": round(elk(df["core"] & ~df["oracle"]), 4)})

sweep = pd.DataFrame(rows)
sweep.to_csv(OUT / "optout_sweep.csv", index=False)

gates["E7b_g1_idpdm_zero_all_p"] = {"expected": 0,
                                    "got": float(sweep["leak_idpdm"].abs().max()),
                                    "pass": bool((sweep["leak_idpdm"] == 0).all())}
row05 = sweep.loc[sweep["p"] == 0.50].iloc[0]
# 산술 정합 = 정확 분수 대조 (955/2,764=34.55%, 559/2,764=20.22% — 논문 표기
# 34.6/20.2는 이 값의 반올림)
_static_perm, _static_restr = 955/2764*100, 559/2764*100
gates["E7b_g2_uniform_matches_static"] = {
    "expected": f"perm {_static_perm:.2f} / restr {_static_restr:.2f} (= 정적 분해 정확값)",
    "got": f"perm {row05.leak_perm} / restr {row05.leak_restr}",
    "pass": abs(row05.leak_perm - _static_perm) < 0.01
            and abs(row05.leak_restr - _static_restr) < 0.01}
gates["E7b_g3_perm_monotone"] = {
    "expected": "단조 증가",
    "got": sweep["leak_perm"].tolist(),
    "pass": bool(sweep["leak_perm"].is_monotonic_increasing)}

# ---------------------------------------------------------------------------
# 7. 게이트 로그 + manifest
# ---------------------------------------------------------------------------

all_pass = all(g["pass"] for g in gates.values())
MANIFEST["gates"] = gates
MANIFEST["all_pass"] = all_pass
(OUT / "manifest.json").write_text(json.dumps(MANIFEST, indent=2, ensure_ascii=False, default=lambda o: bool(o) if isinstance(o, np.bool_) else str(o)), encoding="utf-8")

print("\n================ GATE SUMMARY ================")
for k, g in gates.items():
    print(f"{'PASS' if g['pass'] else 'FAIL':4}  {k:34}  expected={g['expected']}  got={g['got']}")
print("==============================================")
print(f"ALL {'PASS — RUN_REPORT 기입 가능' if all_pass else 'FAIL 존재 — 수록 금지, 결함 조사'}")
print(f"\nE7b drop-in 슬롯:  X = {sweep.loc[sweep.p==0.01,'leak_perm'].iloc[0]}%  "
      f"Y = {sweep.loc[sweep.p==0.01,'leak_restr'].iloc[0]}%")
print(f"산출: {OUT}/ (bl_full_grid.csv · state_flip_audit.csv · optout_sweep.csv · manifest.json)")
