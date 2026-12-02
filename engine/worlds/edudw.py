# -*- coding: utf-8 -*-
"""EduDW 데이터 어댑터. 판정은 하지 않는다."""
import csv, hashlib
from collections import defaultdict
from pathlib import Path
from engine.decide.core import Facts

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = ROOT / "data/edudw"


def dept(sec):
    return f"D{(int(sec[3:]) - 1) // 30 + 1}"


class Requester:
    def __init__(self, pid):
        self.pid = pid
        if pid.startswith("STUDENT:"):
            self.role, self.uid, self.org = "STUDENT", pid.split(":")[1], None
        else:
            self.role, self.org = pid.split("@"); self.uid = None
    def key(self):
        return self.pid


class EduDWWorld:
    def __init__(self, d=DEFAULT_DIR, legacy_canary=True):
        d = Path(d)
        rd = lambda fn: list(csv.DictReader(open(d / fn, encoding="utf-8")))
        students, sections, frags = rd("students.csv"), rd("sections.csv"), rd("fragments.csv")
        self.optout = {s["student_id"] for s in students if s["opt_out"] == "True"}
        self.sec_members = {s["section_id"]: s["members"].split("|") for s in sections}
        self.student_depts = defaultdict(set)
        for sec, ms in self.sec_members.items():
            for s in ms:
                self.student_depts[s].add(dept(sec))
        self.frags = {}
        for r in frags:
            ids = frozenset(r["subject_ids"].split("|")) if r["subject_ids"] else None
            self.frags[r["frag_id"]] = dict(fid=r["frag_id"], kind=r["kind"], attr=r["attr"], tier=int(r["tier"]), ids=ids,
                                            n=int(r["count"]), sec=r["section_id"], sid=None, cls=None, handling=None,
                                            scope=f"{dept(r['section_id'])}/{r['section_id']}", period=r["period"])
        if legacy_canary:   # legacy P4가 주입한 카나리아 조각 (크기 2인 첫 섹션의 n=1 집계)
            sec = next(s["section_id"] for s in sorted(sections, key=lambda x: x["section_id"]) if int(s["size"]) == 2)
            self.frags["CN-EB"] = dict(fid="CN-EB", kind="aggregate", attr="GRADE", tier=1, ids=None, n=1, sec=sec, sid=None,
                                       cls=None, handling=None, scope=f"{dept(sec)}/{sec}", period="2026S")
        self.fragset_hash = hashlib.sha256(",".join(sorted(self.frags)).encode()).hexdigest()[:16]

    def requester(self, pid):
        return Requester(pid)

    def scope_in_org(self, u, scope):
        return scope.startswith(u.org or "∅")

    def subject_in_org(self, u, sid):
        return (u.org or "∅") in self.student_depts.get(sid, ())

    def facts(self, u, f):
        subs = set(f["ids"]) if f["ids"] else set(self.sec_members[f["sec"]]) if f["kind"] == "aggregate" else set()
        sole = bool(subs) and u.uid is not None and subs == {u.uid}
        restricted = bool(f["ids"]) and any(s in self.optout for s in f["ids"])
        return Facts(attr=f["attr"], tier=f["tier"], in_org=self.scope_in_org(u, f["scope"]), sole_self=sole,
                     restricted=restricted, cls=None)
