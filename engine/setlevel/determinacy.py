# -*- coding: utf-8 -*-
"""결정 가능성 검사 (R2-det, 2026-11-25 엔진 통합). experiments/D16_unit_determinacy/run.py 의 규칙(exceed 팔)을 엔진 안으로 옮긴 것이다.

같은 속성·기간의 합계 집계(world.det_key 가 같은 조각)를 한 무리로 본다.
  열  = 요청자가 모르는 칸(주체). 아는 칸 K(u): 요청자 본인, 그리고 그 주체의 개별 값(tier 3) 조각에 요청자가 자격(R3)을 가진 주체.
  행  = 공개된 집계의 지시 벡터에서 K(u) 의 칸을 뺀 것.
  허용된 값의 귀결 A(u) = 요청자가 자격을 가진 조각(부분집합 조각 제외, 공개 여부와 무관) 하나만으로 결정되는 칸.
  후보의 행을 더한 뒤의 행공간에 단위 벡터가 있고 그 칸이 A(u) 에 없으면 그 후보를 보류한다.
연산은 fractions.Fraction 의 정확 연산이며 기약 행 사다리꼴(RREF)을 유지한다. 단위 벡터가 행공간에 있다 ⇔ RREF 의 어떤 행이 그 단위 벡터다.

world 가 주는 것: world.det_key(f) -> 무리의 키 또는 None (None 이면 이 검사의 대상이 아니다). 이 메서드가 없는 world 에서는 검사가 적용되지 않는다.
oracle/ 의 코드는 가져오지 않는다 (값 기준 판정기와의 독립성).
"""
from fractions import Fraction
from engine.decide.core import admissible

ONE = Fraction(1)


class RowSpace:
    """Fraction 의 기약 행 사다리꼴. rows: 피벗 열 -> {열: 계수}. (D16 의 RowSpace 와 같은 코드)"""
    def __init__(self):
        self.rows = {}

    def with_row(self, cols):
        """행을 더한 뒤의 RREF 를 새로 만들어 돌려준다 (이미 행공간에 있으면 None)."""
        v = {c: ONE for c in cols}
        for p in [c for c in v if c in self.rows]:
            if p not in v:
                continue
            f = v[p]
            for c, x in self.rows[p].items():
                y = v.get(c, 0) - f * x
                if y == 0:
                    v.pop(c, None)
                else:
                    v[c] = y
        if not v:
            return None
        piv = min(v); f = v[piv]; v = {c: x / f for c, x in v.items()}; new = {}
        for p, r in self.rows.items():
            if piv in r:
                g = r[piv]; r = dict(r)
                for c, x in v.items():
                    y = r.get(c, 0) - g * x
                    if y == 0:
                        r.pop(c, None)
                    else:
                        r[c] = y
            new[p] = r
        new[piv] = v
        R = RowSpace(); R.rows = new
        return R

    def units(self):
        return sorted(p for p, r in self.rows.items() if len(r) == 1)


def det_key(world, f):
    fn = getattr(world, "det_key", None)
    return fn(f) if fn else None


class Context:
    """요청자 한 명에 대한 K(u), A(u) 의 조회. world 에 캐시한다 (정책 객체, 요청자, 조각 수가 같을 때만 재사용)."""
    def __init__(self, policy, world, u):
        self.policy, self.world, self.u = policy, world, u
        self._known, self._cols, self._auth = {}, {}, {}
        self._t3 = {}
        for f in world.frags.values():
            if f["tier"] >= 3 and f["ids"] is not None and len(f["ids"]) == 1:
                key = det_key(world, f)
                if key is not None:
                    self._t3.setdefault((key, next(iter(f["ids"]))), []).append(f)

    def known(self, key, s):
        mk = (key, s)
        if mk not in self._known:
            self._known[mk] = s == self.u.uid or any(
                admissible(self.policy, self.u.role, self.world.facts(self.u, g))[0] for g in self._t3.get(mk, ()))
        return self._known[mk]

    def cols(self, f):
        """조각의 지시 벡터에서 K(u) 를 뺀 것: 요청자가 모르는 주체의 정렬된 튜플."""
        fid = f["fid"]
        if fid not in self._cols:
            key = det_key(self.world, f)
            self._cols[fid] = tuple(sorted(s for s in f["ids"] if not self.known(key, s)))
        return self._cols[fid]

    def auth(self, key):
        if key not in self._auth:
            A = set()
            for f in self.world.frags.values():
                if f.get("subset") or f["ids"] is None or det_key(self.world, f) != key:
                    continue
                c = self.cols(f)
                if len(c) == 1 and admissible(self.policy, self.u.role, self.world.facts(self.u, f))[0]:
                    A.add(c[0])
            self._auth[key] = frozenset(A)
        return self._auth[key]


def context(policy, world, u):
    cache = world.__dict__.setdefault("_det_ctx", {})
    mk = (id(policy), u.key(), len(world.frags))
    hit = cache.get(mk)
    if hit is None or hit.policy is not policy:
        hit = cache[mk] = Context(policy, world, u)
    return hit


def groups(world, frags):
    """조각 목록을 무리별로 나눈다 (검사 대상만, 입력 순서 유지)."""
    G = {}
    for f in frags:
        if f["ids"] is None:
            continue
        key = det_key(world, f)
        if key is not None:
            G.setdefault(key, []).append(f)
    return G


def space_of(ctx, frags):
    R = RowSpace()
    for f in frags:
        R = R.with_row(ctx.cols(f)) or R
    return R


def exceed_units(ctx, key, R):
    A = ctx.auth(key)
    return [c for c in R.units() if c not in A]
