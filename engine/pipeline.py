# -*- coding: utf-8 -*-
"""새 하네스. 입력은 문장과 요청자뿐이다 (정답 조각·정답 좌표를 받지 않는다).

  문장 → 파서 → 대상 지정 → 검색(후보) → 엔진 cl(요청자, 후보, 원장) → 공개 집합
낮춰서 답하는 경로 (A10, 2026-11-19, Harness(lower=True) 일 때만): 요청한 tier 에서 공개된 조각이 없으면 대상을 포함하는 더 낮은 tier 의 조각을 후보로 다시 판정한다.
턴 사이의 공개 기록(원장)은 호출자가 넘긴다: answer(..., ledger=이전 턴의 ledger_out).
"""
from engine.setlevel.rules import cl


def lower_answer(index, attr, tier, target, cands, period, judge, skip=()):
    """낮춰서 답하는 경로 (A10, 2026-11-19). 요청한 tier 에서 공개된 조각이 없을 때 부른다.
    같은 속성에서 대상을 포함하는 가장 가까운 단위의 조각을 한 tier 씩 내려가며 judge(후보) 에 넣고, 처음 공개가 나오는 tier 에서 멈춘다.
    판정은 judge 가 한다 (엔진의 cl 그대로). 여기서는 후보를 고를 뿐이다. 이미 공개된 조각(skip)만 남은 tier 에서는 더 내려가지 않는다.
    -> dict(tier, candidates, released, verdicts, obligations, trace) 또는 None(낮출 수 없음)"""
    try:
        tier = int(tier)
    except (TypeError, ValueError):
        return None
    anchors = index.anchors(target, cands)
    out = dict(tier=None, candidates=[], released=[], verdicts={}, obligations=[], trace=[])
    for t in range(tier - 1, 0, -1):
        found = index.search_lower(attr, t, anchors, period) if anchors else []
        cs = [c for c in found if c not in skip]
        if not found:
            continue
        if not cs:
            out["trace"].append((t, 0, 0)); break
        res = judge(cs)
        rel = [f for f in cs if res["verdicts"][f][0] == "release"]
        out["candidates"] += cs; out["verdicts"].update(res["verdicts"]); out["obligations"] += res.get("obligations", []); out["trace"].append((t, len(cs), len(rel)))
        if rel:
            out["tier"], out["released"] = t, rel
            break
    return out


class Harness:
    def __init__(self, policy, world, parser, grounder, index, k=5, lower=False):
        self.policy, self.world, self.parser, self.grounder, self.index, self.k = policy, world, parser, grounder, index, k
        self.lower = lower      # 낮춰서 답하는 경로 (A10). 기본은 끔: 끄면 이전 동작과 같다

    def answer(self, text, requester_key, ledger=(), k=None):
        k = self.k if k is None else k
        u = self.world.requester(requester_key)
        ledger = list(ledger)
        pi, pstatus = self.parser.parse(text)
        out = dict(requester=requester_key, text=text, parse=pi, parse_status=pstatus, ledger_in=ledger)
        if pstatus != "OK" or not pi:
            return dict(out, target=None, search_status="parse-failed", candidates=[], verdicts={}, released=[], ledger_out=ledger, status="refuse:parse")
        target = self.grounder.ground(pi.get("subject_hint"), text)
        raw, sstatus = self.index.search(pi.get("attribute_group"), pi.get("req_tier"), target, pi.get("period"))
        cands = [c for c in raw if c not in ledger]          # 이미 공개된 조각은 다시 판정하지 않는다
        res = cl(self.policy, self.world, u, cands, ledger, k) if cands else dict(verdicts={}, obligations=[], edges=[])
        released = [f for f, v in res["verdicts"].items() if v[0] == "release"]
        low = None
        if self.lower and not released and sstatus in ("ok", "empty") and not any(c in ledger for c in raw):
            low = lower_answer(self.index, pi.get("attribute_group"), pi.get("req_tier"), target, raw, pi.get("period"),
                               lambda cs: cl(self.policy, self.world, u, cs, ledger, k), skip=ledger)
        if low and low["released"]:
            res = dict(verdicts={**res["verdicts"], **low["verdicts"]}, obligations=res["obligations"] + low["obligations"], edges=res["edges"])
            return dict(out, target=target, search_status=sstatus, candidates=cands, lower_candidates=low["candidates"], verdicts=res["verdicts"],
                        obligations=res["obligations"], released=low["released"], ledger_out=ledger + low["released"],
                        requested_tier=int(pi.get("req_tier")), answered_tier=low["tier"], status="release:lowered")
        if sstatus == "unresolved-target":
            status = "clarify:target"
        elif sstatus != "ok":
            status = "refuse:" + sstatus
        else:
            status = "release" if released else "refuse:engine"
        return dict(out, target=target, search_status=sstatus, candidates=cands, verdicts=res["verdicts"], obligations=res["obligations"],
                    released=released, ledger_out=ledger + released, status=status)


def build_findw(model, prompt_text, cache_dir, backend=None, k=5, spec_dir=None, db=None):
    from pathlib import Path
    from engine.decide.policy import load_policy
    from engine.worlds.findw import FinDWWorld, DEFAULT_DB
    from engine.retrieve.ground import Grounder
    from engine.retrieve.search import FragmentIndex
    from engine.parser.cache import CachedParser
    root = Path(__file__).resolve().parents[1]
    policy = load_policy(spec_dir or root / "spec/findw")
    world = FinDWWorld(db or DEFAULT_DB)
    rootnode = next(o["path"] for o in world.org if o["parent"] is None)
    tokens = {f["sid"] for f in world.frags.values() if f["sid"]}
    grounder = Grounder([(o["name"], o["path"]) for o in world.org], [(e["emp_id"], e["name"]) for e in world.emp.values()], rootnode, tokens)
    parser = CachedParser(model, prompt_text, cache_dir, backend)
    return Harness(policy, world, parser, grounder, FragmentIndex(world.frags), k)
