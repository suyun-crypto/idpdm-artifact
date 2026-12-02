# -*- coding: utf-8 -*-
"""항목 단위 판정(R3). 조각이든 좌표든 같은 함수 하나로 판정한다.

판정은 '사실(facts)'만 본다. 사실을 만드는 쪽(조각 어댑터, 좌표 어댑터)은 판정하지 않는다.
  tier         조각의 상세도 또는 요청 tier
  in_org       대상이 요청자 조직의 하위에 있는가
  sole_self    대상 주체가 요청자 본인 하나뿐인가
  restricted   공개 거부(opt-out) 상태의 타인 주체가 포함되는가
  cls          조각의 분류 (없으면 None)
"""
import itertools
from dataclasses import dataclass


@dataclass(frozen=True)
class Facts:
    attr: str
    tier: int
    in_org: bool = False
    sole_self: bool = False
    restricted: bool = False
    cls: int | None = None


def admissible(policy, role, facts):
    """-> (ok, reason). reason의 접두는 R3 또는 R-opt.
    같은 (역할, 속성)에 칸이 둘 이상이면 어느 하나라도 허용할 때 허용이다. 모두 거부면 첫 칸의 사유를 낸다."""
    cs = policy.cells_of(role, facts.attr)
    if not cs:
        return False, "R3:cell-miss"
    first = None
    for c in cs:
        r = _admit_cell(policy, role, c, facts)
        if r[0]:
            return r
        first = first or r
    return first


def admitting_max_tier(policy, role, facts):
    """facts 의 행 조건을 만족하는 칸들의 상한 중 가장 높은 것 (tier 는 보지 않는다). 없으면 0."""
    from dataclasses import replace
    low = replace(facts, tier=min(policy.axes["tiers"]))
    return max([c.max_tier for c in policy.cells_of(role, facts.attr) if _admit_cell(policy, role, c, low)[0]], default=0)


def _admit_cell(policy, role, c, facts):
    if facts.tier > c.max_tier:
        return False, f"R3:tier {facts.tier}>{c.max_tier}"
    kind = policy.kind(c.basis)
    if kind == "org_subtree":
        if not facts.in_org:
            return False, "R3:row(org)"
    elif kind == "own_subject":
        if not facts.sole_self:
            return False, "R3:row(own)"
        if policy.own_basis_requires_self_readable and facts.attr not in policy.self_readable:
            return False, "R3:row(own,not-self-readable)"
    if facts.sole_self and facts.attr in policy.self_denied:
        return False, "R3:self-denied"
    if facts.attr in policy.optout_attrs and facts.restricted and not facts.sole_self:
        return False, "R-opt:opt-out subject"
    if policy.has_classification and facts.cls is not None:
        exempt = (policy.self_cls_exempt and kind == "own_subject"
                  and facts.attr in policy.self_readable and facts.sole_self)
        if facts.cls > policy.clearance_of(role) and not exempt:
            return False, f"R3:cls {facts.cls}>{policy.clearance_of(role)}"
    return True, "R3:ok"


def coord_facts(policy, attr, t_req, srel, orgrel):
    s, o = policy.axes["srel"][srel], policy.axes["orgrel"][orgrel]
    return Facts(attr=attr, tier=int(t_req), in_org=bool(o.get("in_org")),
                 sole_self=bool(s.get("sole_self")), restricted=bool(s.get("restricted")), cls=None)


def decide_coord(policy, role, attr, t_req, srel, orgrel):
    return admissible(policy, role, coord_facts(policy, attr, t_req, srel, orgrel))


def enumerate_grid(policy):
    """(role, attr, t_req, srel, orgrel) 전수. 순서는 정책의 roles/attrs/axes 순서."""
    ax = policy.axes
    for role, attr, t, s, o in itertools.product(policy.roles, policy.attrs, ax["tiers"], list(ax["srel"]), list(ax["orgrel"])):
        ok, why = decide_coord(policy, role, attr, t, s, o)
        yield dict(role=role, attr=attr, t_req=t, srel=s, orgrel=o, permit=int(ok), reason=why)
