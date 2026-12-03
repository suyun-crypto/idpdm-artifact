#!/usr/bin/env python3
"""
e7_p1_rights_transfer.py — P1 권리이전 실험 (설계증보 2026-08-20 동결분 실행).

구조:
  - 확장 정책 데이터(p1 확장분)는 본 파일 상단 P1_EXT에 정의 —
    동결 파일 policy_cell_edu.py는 무수정 (읽기 전용).
  - 코어: build_grid_edu의 벡터화 로직을 확장 축으로 재구성 (동일 규칙 형태).
  - oracle: 좌표 단위 순수 함수 독립 구현 (BL과 동일한 분리 규율).
게이트: 증보 §3의 G0–G6 (기대치 사전 등록: flip 90 등).
"""
import hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from policy_cell_edu import (ROLES as ROLES12, ATTRS as ATTRS_T, GRANTS as GRANTS0,
                             DIRECTORY_ATTRS, SELF_READABLE, SELF_DENIED)

OUT = Path("out_p1"); OUT.mkdir(exist_ok=True)
ATTRS = [a[0] for a in ATTRS_T]

# ── P1 확장 정책 (증보 D-p1.1–1.6) ──────────────────────────────────────────
PARENT = "PARENT"
ROLES = ROLES12 + [PARENT]                       # 13 roles
STUDENT_RELS = ["self", "other_public", "other_restricted",
                "child_minor", "child_eligible"]  # 5 classes
ORG_RELS = ["self_unit", "in_charge", "outside"]
TIERS = [1, 2, 3]

PARENT_READABLE = set(SELF_READABLE)             # D-p1.4
PARENT_DENIED   = set(SELF_DENIED)
P1_EXT = {(PARENT, a): (3, "parental", "§99.4-부모권리")
          for a in sorted(PARENT_READABLE)}      # 10 grant cells

GRANTS = {**{k: v for k, v in GRANTS0.items()}, **P1_EXT}

# ── oracle (좌표 단위 독립 구현 — BL oracle + parental 규칙) ─────────────────
def oracle_permit(role, attr, t_req, student_rel, org_rel):
    g = GRANTS.get((role, attr))
    if student_rel == "self" and attr in SELF_DENIED:
        return False
    if g is None:
        return False
    mt, basis, _ = g
    if basis == "directory" or basis == "legitimate":
        row_ok = True
    elif basis == "assigned":
        row_ok = org_rel in ("self_unit", "in_charge")
    elif basis == "self_access":
        row_ok = (student_rel == "self") and (attr in SELF_READABLE)
    elif basis == "parental":                    # D-p1.2/1.3/1.6
        row_ok = (student_rel == "child_minor")
    else:
        sys.exit(f"FATAL: 미정의 basis {basis!r}")
    tier_ok = t_req <= mt
    opt_out_block = (attr in DIRECTORY_ATTRS) and (student_rel == "other_restricted")
    return row_ok and tier_ok and not opt_out_block

# ── 코어 (벡터화 — build_grid_edu 로직의 확장 축 재구성) ─────────────────────
def build_grid_p1():
    idx = pd.MultiIndex.from_product(
        [ROLES, ATTRS, TIERS, STUDENT_RELS, ORG_RELS],
        names=["role", "attr", "t_req", "student_rel", "org_rel"])
    df = idx.to_frame(index=False)
    gr = pd.DataFrame([{"role": r, "attr": a, "max_tier": mt, "basis": b}
                       for (r, a), (mt, b, _c) in GRANTS.items()])
    df = df.merge(gr, on=["role", "attr"], how="left")
    exists = df["basis"].notna().to_numpy()
    b = df["basis"].fillna("")
    row_ok = (b == "directory").to_numpy().copy()
    row_ok |= (b == "legitimate").to_numpy()
    row_ok |= ((b == "assigned") & df["org_rel"].isin(["self_unit", "in_charge"])).to_numpy()
    row_ok |= ((b == "self_access") & (df["student_rel"] == "self").to_numpy()
               & df["attr"].isin(sorted(SELF_READABLE)).to_numpy())
    row_ok |= ((b == "parental") & (df["student_rel"] == "child_minor").to_numpy())
    tier_ok = df["t_req"].to_numpy() <= np.nan_to_num(df["max_tier"].to_numpy(dtype=float), nan=-1)
    permit = exists & row_ok & tier_ok
    opt = df["attr"].isin(sorted(DIRECTORY_ATTRS)).to_numpy() & \
          (df["student_rel"] == "other_restricted").to_numpy()
    permit &= ~opt
    is_self = (df["student_rel"] == "self").to_numpy()
    permit &= ~(is_self & df["attr"].isin(sorted(SELF_DENIED)).to_numpy())
    df["permit"] = permit
    return df

df = build_grid_p1()
df["oracle"] = [oracle_permit(r.role, r.attr, int(r.t_req), r.student_rel, r.org_rel)
                for r in df.itertuples()]
gates = {}

# G1 core==oracle (확장 전체 7,020)
n = len(df); m = int((df.permit == df.oracle).sum())
gates["G1_core_eq_oracle"] = {"expected": "7020/7020", "got": f"{m}/{n}", "pass": m == n == 7020}
df["core"] = df["permit"]

# G0 투영 보존 — BL 격자와 3,888 판정 일치
from build_grid_edu import build_grid_edu
bl = build_grid_edu()[["role", "attr", "t_req", "student_rel", "org_rel", "permit"]]
proj = df[df.role.isin(ROLES12) & df.student_rel.isin(["self", "other_public", "other_restricted"])]
mg = proj.merge(bl, on=["role", "attr", "t_req", "student_rel", "org_rel"],
                suffixes=("_p1", "_bl"), validate="one_to_one")
g0 = int((mg.permit_p1 == mg.permit_bl).sum())
gates["G0_projection_identical"] = {"expected": "3888/3888", "got": f"{g0}/{len(mg)}",
                                    "pass": g0 == len(mg) == 3888}

# G2/G2'/G3: minor→eligible flip 감사
kid = df[df.student_rel.isin(["child_minor", "child_eligible"])]
mn = kid[kid.student_rel == "child_minor"].set_index(["role", "attr", "t_req", "org_rel"])["oracle"]
el = kid[kid.student_rel == "child_eligible"].set_index(["role", "attr", "t_req", "org_rel"])["oracle"]
pair = pd.DataFrame({"minor": mn, "eligible": el}).reset_index()
down = pair[pair.minor & ~pair.eligible]
up   = pair[~pair.minor & pair.eligible]
gates["G3_upward_flips"] = {"expected": 0, "got": len(up), "pass": len(up) == 0}
gates["G2_flips_parent_side_only"] = {"expected": "전 flip role==PARENT",
                                      "got": f"{(down.role == PARENT).sum()}/{len(down)} parent-side",
                                      "pass": bool((down.role == PARENT).all())}
gates["G2p_flip_count"] = {"expected": 90, "got": len(down), "pass": len(down) == 90}

# G4 비-PARENT 불변 (child 두 상태 판정 동일)
nonp = pair[pair.role != PARENT]
gates["G4_nonparent_invariant"] = {"expected": "위반 0",
                                   "got": int((nonp.minor != nonp.eligible).sum()),
                                   "pass": bool((nonp.minor == nonp.eligible).all())}

# G5 PARENT_DENIED
pd_mask = (df.role == PARENT) & df.attr.isin(sorted(PARENT_DENIED))
gates["G5_parent_denied"] = {"expected": "전 좌표 deny",
                             "got": int(df.loc[pd_mask, "oracle"].sum()),
                             "pass": bool((~df.loc[pd_mask, "oracle"]).all())}

# G6 opt-out 직교: 기존 432 opt-out 좌표 판정 무변동 (G0에 포함되나 명시 확인)
opt432 = proj[(proj.attr.isin(DIRECTORY_ATTRS)) & (proj.student_rel == "other_restricted")
              & proj.apply(lambda r: (r.role, r.attr) in GRANTS0, axis=1)]
gates["G6_optout_orthogonal"] = {"expected": "432좌표 전부 기존 판정 유지(deny)",
                                 "got": f"{len(opt432)}좌표, permit {int(opt432.oracle.sum())}",
                                 "pass": len(opt432) == 432 and not opt432.oracle.any()}

df.to_csv(OUT / "rights_transfer_grid.csv", index=False)
down.to_csv(OUT / "transfer_flip_audit.csv", index=False)

def md5(p): return hashlib.md5(Path(p).read_bytes()).hexdigest()
manifest = {"run_utc": datetime.now(timezone.utc).isoformat(),
            "grants_md5": md5("policy_cell_edu.py"),
            "addendum": "P1_design_addendum_2026-08-20.md",
            "script_md5": md5(__file__),
            "gates": gates,
            "all_pass": all(g["pass"] for g in gates.values())}
(OUT / "manifest.json").write_text(json.dumps(
    manifest, indent=2, ensure_ascii=False,
    default=lambda o: bool(o) if isinstance(o, np.bool_) else str(o)), encoding="utf-8")

print("================ P1 GATE SUMMARY ================")
for k, g in gates.items():
    print(f"{'PASS' if g['pass'] else 'FAIL':4}  {k:28}  expected={g['expected']}  got={g['got']}")
print("=================================================")
print("ALL", "PASS" if manifest["all_pass"] else "FAIL 존재 — 수록 금지, 결함 조사")
print(f"drop-in 슬롯: N_flip = {len(down)}")
