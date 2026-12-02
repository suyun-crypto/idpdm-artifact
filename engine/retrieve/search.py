# -*- coding: utf-8 -*-
"""검색: 파스 좌표(속성, tier, 대상, 기간)로 조각 저장소에서 후보를 고른다. 요청자를 보지 않는다 (권한 판단 없음).

  속성·tier   파스와 같은 조각만
  대상 org    범위가 그 조직 노드와 정확히 같은 조각 (하위 조직 미포함)
  대상 root   범위가 최상위 노드인 조각
  대상 subject 주체가 그 사람(또는 고객·여신 건) 하나인 조각
  기간        파스에 있으면 거르고, 없으면 거르지 않는다
선택 연산("가장 큰 건")은 파스에 없어 다루지 않는다: 조건에 맞는 조각을 모두 후보로 낸다 (한계).
"""
from collections import defaultdict


class FragmentIndex:
    def __init__(self, frags):
        self.frags = frags
        self.by = defaultdict(list)
        for fid in sorted(frags):
            f = frags[fid]
            self.by[(f["attr"], f["tier"])].append(fid)

    def search(self, attr, tier, target, period=None):
        """-> (fids, status). status: ok | empty | unknown-attr | unresolved-target"""
        if target.kind == "unresolved":
            return [], "unresolved-target"
        if attr in (None, "unknown"):
            return [], "unknown-attr"
        out = []
        for fid in self.by.get((attr, int(tier)), ()):
            f = self.frags[fid]
            if period is not None and f["period"] != period:
                continue
            if target.kind in ("org", "root"):
                if f["scope"] != target.value:
                    continue
            elif target.kind == "subject":
                if not (f.get("sid") == target.value or f["ids"] == frozenset([target.value])):
                    continue
            out.append(fid)
        return out, ("ok" if out else "empty")

    def anchors(self, target, cands):
        """낮춰서 답할 때의 기준 범위. 조직·최상위 대상은 그 노드, 사람 대상은 요청한 tier 에서 찾은 그 사람 조각의 소속 범위.
        사람 대상인데 요청한 tier 의 조각이 없으면 기준이 없다 (낮추지 않는다)."""
        if target.kind in ("org", "root"):
            return [target.value]
        if target.kind == "subject":
            return sorted({self.frags[c]["scope"] for c in cands})
        return []

    def search_lower(self, attr, tier, anchors, period=None):
        """낮춰서 답하는 경로 (A10, 2026-11-19). 같은 속성의 tier 조각 중 범위가 기준 범위와 같거나 그 상위인 것을 찾고,
        기준 범위마다 가장 가까운 단위의 것만 낸다. 요청자를 보지 않는다 (권한 판단 없음). search() 는 바뀌지 않는다."""
        out = []
        for a in anchors:
            best, hit = -1, []
            for fid in self.by.get((attr, int(tier)), ()):
                f = self.frags[fid]
                if period is not None and f["period"] != period:
                    continue
                s = f["scope"]
                if not (a == s or a.startswith(s.rstrip("/") + "/")):
                    continue
                if len(s) > best:
                    best, hit = len(s), [fid]
                elif len(s) == best:
                    hit.append(fid)
            out += [x for x in hit if x not in out]
        return out
