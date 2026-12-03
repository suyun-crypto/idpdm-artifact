# -*- coding: utf-8 -*-
"""
build_grid_edu.py — EduDW 결정 코어 (벡터화).

계보: EduDW_oracle_rules_2026-08-16.md §5 코드 스케치(FinDW e4_core.build_grid
316–322행 개조형)를 문언 그대로 구현. Paper A E7의 "결정 코어" 측.
독립성: e7_core_vs_oracle.py 내부의 oracle(좌표 단위 순수 함수, §0–§4 문언
구현)과 판정 코드 비공유 — 본 파일은 pandas/numpy 벡터 연산, oracle은
좌표별 분기. 공유는 policy_cell_edu.py의 정책 *데이터*뿐 (E4 규율).

NOTE-A 판독 (스크립트 헤더와 동일): self-access는 tier ceiling 무시 —
§5 스케치 L119 `permit |= (is_self & self_readable & exists)` 그대로.
"""
import numpy as np
import pandas as pd

from policy_cell_edu import (
    ROLES, ATTRS, GRANTS, DIRECTORY_ATTRS, SELF_READABLE, SELF_DENIED,
)

TIERS = [1, 2, 3]
STUDENT_RELS = ["self", "other_public", "other_restricted"]   # design_frozen D1
ORG_RELS = ["self_unit", "in_charge", "outside"]

ATTR_CODES = [a[0] for a in ATTRS]


def build_grid_edu() -> pd.DataFrame:
    idx = pd.MultiIndex.from_product(
        [ROLES, ATTR_CODES, TIERS, STUDENT_RELS, ORG_RELS],
        names=["role", "attr", "t_req", "student_rel", "org_rel"])
    df = idx.to_frame(index=False)

    # basis / max_tier reindex (FinDW 307–311 동형)
    grant_rows = pd.DataFrame(
        [{"role": r, "attr": a, "max_tier": mt, "basis": b}
         for (r, a), (mt, b, _cl) in GRANTS.items()])
    df = df.merge(grant_rows, on=["role", "attr"], how="left")

    exists = df["basis"].notna().to_numpy()
    b = df["basis"].fillna("")

    # 규칙2 — legitimate interest 본체 (§5 L103–107)
    row_ok = (b == "directory").to_numpy().copy()
    row_ok |= (b == "legitimate").to_numpy()
    row_ok |= ((b == "assigned")
               & df["org_rel"].isin(["self_unit", "in_charge"])).to_numpy()
    row_ok |= ((b == "self_access") & (df["student_rel"] == "self").to_numpy()
               & df["attr"].isin(sorted(SELF_READABLE)).to_numpy())

    tier_ok = df["t_req"].to_numpy() <= np.nan_to_num(
        df["max_tier"].to_numpy(dtype=float), nan=-1)
    permit = exists & row_ok & tier_ok

    # ★ 규칙1: directory opt-out override (§5 L112–114) ★
    opt_block = df["attr"].isin(sorted(DIRECTORY_ATTRS)).to_numpy() & \
                (df["student_rel"] == "other_restricted").to_numpy()
    permit &= ~opt_block

    # ★ 규칙0: self override — R-B 판독 (policy_cell_edu.py docstring 우선) ★
    #   self_access 발동은 규칙2의 basis==self_access 행(row_ok)이 전담하며
    #   exists·tier_ok가 적용된다. 스케치 L119의 무조건 OR은 채택하지 않음
    #   (NOTE-A 해소 — RUN_REPORT §0·§5 기록).
    is_self = (df["student_rel"] == "self").to_numpy()
    permit &= ~(is_self & df["attr"].isin(sorted(SELF_DENIED)).to_numpy())

    df["permit"] = permit
    return df


if __name__ == "__main__":
    g = build_grid_edu()
    print(f"coords={len(g)}  permits={int(g.permit.sum())}  "
          f"withheld={int((~g.permit).sum())}")
