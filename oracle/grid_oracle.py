# -*- coding: utf-8 -*-
"""독립 정답 경로. engine/ 과 legacy/ 의 코드를 가져오지 않는다 (표준 라이브러리와 duckdb만).

층 1 (05.diagnosis 격자): oracle/grid/<domain>_grid.csv 의 oracle_permit 을 좌표로 조회한다.
       FinDW 격자는 05.diagnosis 의 harness/e4_core.build_grid 가 권한표 CSV에서 만든 것이다 (oracle/provenance/).
       EduDW 격자는 legacy 산출물 bl_full_grid.csv 의 oracle 열을 05.diagnosis 가 옮긴 것이다.
층 2 (격자가 다루지 않는 것, 명세에서 따로 구현): 분류 ≤ 인가 conjunct, 역할 없는 일반 직원의 기본 권리.
       층 2는 이 저장소에서 새로 쓴 코드다. 보고할 때 층 1만 쓴 결과와 나눠 적는다.

조각 → 좌표:
  srel    own       대상 주체가 요청자 본인 하나
          none      개인 주체가 없는 집계
          same_unit 그 밖 (격자의 '타인' 표기. legacy 격자의 other 와 같은 자리)
  orgrel  self / in_subtree / outside   조직 경로를 '/' 경계로 비교
"""
import csv, json
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]


class GridOracle:
    def __init__(self, domain):
        self.rows = {}
        with open(ROOT / "oracle/grid" / f"{domain}_grid.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.rows[(r["role"], r["attr"], int(r["t_req"]), r["srel"], r["orgrel"])] = r["oracle_permit"] == "True"
        self.roles = {k[0] for k in self.rows}

    def permit(self, role, attr, t_req, srel, orgrel):
        return self.rows[(role, attr, int(t_req), srel, orgrel)]


class DictGrid:
    """다른 판정기(예: Cedar)가 낸 좌표 판정을 격자로 쓴다. srel 의 same_unit 은 그 판정기의 표기(other)로 바꿔 조회한다."""
    def __init__(self, rows, srel_alias=None):
        self.rows, self.alias = rows, srel_alias or {}
        self.roles = {k[0] for k in rows}

    def permit(self, role, attr, t_req, srel, orgrel):
        return self.rows[(role, attr, int(t_req), self.alias.get(srel, srel), orgrel)]


class FinDWOracle:
    def __init__(self, db=ROOT / "data/findw/findw_artifact.duckdb", spec=ROOT / "spec/findw", grid=None):
        spec = Path(spec)
        self.grid = grid if grid is not None else GridOracle("findw")   # grid: permit(role, attr, t_req, srel, orgrel) 를 가진 객체
        con = duckdb.connect(str(db), read_only=True)
        self.frag = {r[0]: dict(attr=r[1], tier=r[2], scope=r[3], sid=r[4], ids=r[5], cls=r[6], n=r[7]) for r in con.execute(
            "SELECT fragment_id, attr, tier, subject_scope, subject_id, subject_ids, classification, subject_count FROM report_fragment").fetchall()}
        self.emp_org = dict(con.execute("SELECT e.emp_id, o.org_path FROM dim_employee e JOIN dim_org o USING(org_id)").fetchall())
        con.close()
        self.clearance = {r["role"]: int(r["clearance"]) for r in csv.DictReader(open(spec / "policy_clearance.csv", encoding="utf-8"))}
        self.basis = {}      # (역할, 속성) -> 근거의 집합. 같은 (역할, 속성)에 칸이 둘 이상일 수 있다 (2026-11-16)
        for r in csv.DictReader(open(spec / "policy_cell.csv", encoding="utf-8")):
            self.basis.setdefault((r["role"], r["attr"]), set()).add(r["basis"])
        rules = json.loads((spec / "policy_rules.json").read_text(encoding="utf-8"))
        self.self_readable = set(rules["self_readable"]); self.default_role = rules["default_role"]

    def coord(self, emp, fid):
        f = self.frag[fid]; org = self.emp_org[emp]
        ids = [x.strip() for x in f["ids"].split(",")] if f["ids"] else None
        if f["sid"] == emp or ids == [emp]:
            srel = "own"
        elif f["sid"] is None and ids is None:
            srel = "none"
        else:
            srel = "same_unit"
        sc = f["scope"]
        orgrel = "self" if sc == org else "in_subtree" if sc.startswith(org + "/") else "outside"
        return f["attr"], int(f["tier"]), srel, orgrel

    def entitled(self, requester_key, fid):
        """-> dict(layer1, cls_ok, entitled, covered_by_grid, coord)"""
        role, emp = requester_key.split(":")
        attr, tier, srel, orgrel = self.coord(emp, fid)
        f = self.frag[fid]
        if role == "STAFF":      # 격자 밖: 명세 §2.1b(본인 열람), §2.4(공표)
            layer1 = None
            base = (attr in self.self_readable and srel == "own") or (attr == "RS" and tier <= 2)
            clr, own_right = int(self.default_role["clearance"]), attr in self.self_readable and srel == "own"
        else:
            layer1 = self.grid.permit(role, attr, tier, srel, orgrel)
            base = layer1
            clr = self.clearance.get(role, 1)
            own_right = "ownership" in self.basis.get((role, attr), ()) and attr in self.self_readable and srel == "own"
        cls_ok = (f["cls"] is None) or f["cls"] <= clr or own_right
        return dict(layer1=layer1, cls_ok=cls_ok, entitled=bool(base and cls_ok), covered_by_grid=layer1 is not None,
                    coord=(role, attr, tier, srel, orgrel))


class FinDWSmallGroup:
    """유효 tier 의 독립 검사 (격자만 사용): 공개된 조각이 개인 주체 속성이고 0<n<k, tier<3 이면
    그 조각의 모든 주체에 대해 요청자가 tier 3 자격을 격자에서 가져야 한다. 아니면 '소그룹 공개'로 표시한다."""
    def __init__(self, oracle, db=ROOT / "data/findw/findw_artifact.duckdb", spec=ROOT / "spec/findw"):
        spec = Path(spec)
        self.o = oracle
        con = duckdb.connect(str(db), read_only=True)
        self.client_org = {str(a): b for a, b in con.execute("SELECT client_id, org_path FROM client_org_path").fetchall()}
        con.close()
        rules = json.loads((spec / "policy_rules.json").read_text(encoding="utf-8"))
        person = set(rules["person_subject_types"])
        self.person_attr = {r["attr"] for r in csv.DictReader(open(spec / "policy_attr.csv", encoding="utf-8")) if r["subject_type"] in person}

    def _orgrel(self, org, path):
        return "self" if path == org else "in_subtree" if path and path.startswith(org + "/") else "outside"

    def flag(self, requester_key, fid, k=5):
        """-> True 이면 독립 검사에서 걸림 (요청자가 tier 3 자격 없이 k명 미만 집계를 받음)"""
        role, emp = requester_key.split(":"); f = self.o.frag[fid]
        if f["attr"] not in self.person_attr or f["tier"] >= 3 or not (0 < (f["n"] or 0) < k):
            return False
        if role == "STAFF":
            return True
        org = self.o.emp_org[emp]
        if f["ids"]:
            for s in (x.strip() for x in f["ids"].split(",")):
                path = self.o.emp_org.get(s) or self.client_org.get(s.replace("client#", ""))
                srel = "own" if s == emp else "same_unit"
                if not self.o.grid.permit(role, f["attr"], 3, srel, self._orgrel(org, path)):
                    return True
            return False
        return not self.o.grid.permit(role, f["attr"], 3, "none", self._orgrel(org, f["scope"]))
