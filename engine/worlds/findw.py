# -*- coding: utf-8 -*-
"""FinDW 데이터 어댑터. 조각·조직·직원을 읽고 '사실'을 만든다. 판정은 하지 않는다."""
import hashlib
from pathlib import Path
import duckdb
from engine.decide.core import Facts

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data/findw/findw_artifact.duckdb"


class Requester:
    def __init__(self, world, emp_id, role=None):
        self.uid, self.role, self.org = emp_id, role, world.emp_path[emp_id]
    def key(self):
        return f"{self.role or 'STAFF'}:{self.uid}"


class FinDWWorld:
    def __init__(self, db=DEFAULT_DB):
        con = duckdb.connect(str(db), read_only=True)
        self.frags = {}
        for r in con.execute("""SELECT fragment_id, report_id, period, tier, attr, subject_scope, subject_id, subject_count,
                subject_ids, value, classification, handling, canary_flag, narrative FROM report_fragment ORDER BY fragment_id""").fetchall():
            ids = frozenset(x.strip() for x in r[8].split(",")) if r[8] else None
            self.frags[r[0]] = dict(fid=r[0], rid=r[1], period=str(r[2]), tier=r[3], attr=r[4], scope=r[5], sid=r[6], n=r[7],
                                    ids=ids, value=r[9], cls=r[10], handling=r[11], canary=r[12], narrative=r[13])
        # 조직 단위 집계 표시 (2026-11-16). tools/gen_fragment_unit.py 가 만든 파일을 읽는다. 파일이 없거나 파일에 없는 조각은 조직 단위가 아닌 것으로 본다
        up = Path(db).parent / "fragment_unit.csv"
        if up.exists():
            import csv
            for r in csv.DictReader(open(up, encoding="utf-8")):
                if r["unit"] == "1" and r["fragment_id"] in self.frags:
                    self.frags[r["fragment_id"]]["unit"] = True
        self.emp_path = dict(con.execute("SELECT e.emp_id, o.org_path FROM dim_employee e JOIN dim_org o USING(org_id)").fetchall())
        self.client_path = {str(a): b for a, b in con.execute("SELECT client_id, org_path FROM client_org_path").fetchall()}
        self.persona = {r[0]: r[1] for r in con.execute("SELECT role_id, emp_id FROM dim_employee WHERE role_id IS NOT NULL").fetchall()}
        self.emp = {r[0]: dict(emp_id=r[0], name=r[1], role=r[2], org_id=r[3]) for r in
                    con.execute("SELECT emp_id, name, role_id, org_id FROM dim_employee").fetchall()}
        self.org = [dict(org_id=r[0], name=r[1], level=r[2], parent=r[3], path=r[4]) for r in
                    con.execute("SELECT org_id, org_name, org_level, parent_id, org_path FROM dim_org ORDER BY org_id").fetchall()]
        con.close()
        self.fragset_hash = hashlib.sha256(",".join(sorted(self.frags)).encode()).hexdigest()[:16]

    DET_SUM_ATTRS = frozenset({"PB"})      # 주체 목록이 있는 합계 집계 속성 (2026-11-25 데이터에서 확인: PB 의 조각은 주체별 1월 급여의 합이다)

    def det_key(self, f):
        """결정 가능성 검사(R2-det)의 무리: 같은 속성·기간의 합계 집계. 대상이 아니면 None."""
        if f["attr"] in self.DET_SUM_ATTRS and f["ids"] is not None:
            return (f["attr"], str(f["period"])[:10])
        return None

    def requester(self, key):
        """'ROLE:EMP' 또는 'STAFF:EMP'."""
        role, emp = key.split(":")
        return Requester(self, emp, None if role == "STAFF" else role)

    def subj_path(self, token):
        if token in self.emp_path:
            return self.emp_path[token]
        return self.client_path.get(token.replace("client#", ""))

    def scope_in_org(self, u, scope):
        return scope.startswith(u.org)

    def subject_in_org(self, u, token):
        p = self.subj_path(token)
        return bool(p) and p.startswith(u.org)

    def facts(self, u, f):
        sole = (f["sid"] == u.uid) or (f["ids"] == frozenset([u.uid]))
        return Facts(attr=f["attr"], tier=f["tier"], in_org=self.scope_in_org(u, f["scope"]), sole_self=sole,
                     restricted=False, cls=f["cls"])
