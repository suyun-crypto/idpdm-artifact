# -*- coding: utf-8 -*-
"""EduDW 의 조각 단위 자격 (독립 정답 경로). engine/ 과 legacy/ 의 코드를 가져오지 않는다 (표준 라이브러리만).
   oracle/grid_oracle.py 에는 EduDW 의 조각 단위 자격이 없어(FinDW 용 클래스뿐) 이 실험 폴더에 새로 썼다 (2026-11-17). oracle/ 은 고치지 않았다.

   조각 → 좌표 (data/edudw 의 CSV 에서 직접 계산):
     srel    self              대상 주체가 요청자 본인 하나 (집계는 분반 구성원이 본인 하나일 때)
             other_restricted  대상 ID 가 있고 그중 수신 거부 학생이 있음
             other_public      그 밖
     orgrel  in_charge         조각의 범위(학과/분반)가 요청자 소속 학과 안  (격자에서 self_unit 과 in_charge 는 3,888개 좌표 전부 판정이 같다: precheck.py)
             outside           그 밖 (학생 요청자는 소속 학과가 없어 항상 outside)
   자격 = 좌표의 판정. 판정은 넘겨받은 격자(permit(role, attr, t_req, srel, orgrel))가 낸다: Cedar 판정(DictGrid) 또는 oracle/grid/edudw_grid.csv (GridOracle).
"""
import csv
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; D = ROOT / "data/edudw"


def dept(sec):
    return f"D{(int(sec[3:]) - 1) // 30 + 1}"


class CsvGrid:
    """oracle/grid/edudw_grid.csv 의 oracle_permit 을 좌표로 조회한다 (oracle/grid_oracle.py 의 GridOracle 과 같은 조회. duckdb 없이 쓰려고 따로 둔다)."""
    def __init__(self, path=ROOT / "oracle/grid/edudw_grid.csv"):
        self.rows = {(r["role"], r["attr"], int(r["t_req"]), r["srel"], r["orgrel"]): r["oracle_permit"] == "True" for r in csv.DictReader(open(path, encoding="utf-8"))}

    def permit(self, role, attr, t_req, srel, orgrel):
        return self.rows[(role, attr, int(t_req), srel, orgrel)]


class EduOracle:
    def __init__(self, grid, d=D):
        rd = lambda fn: list(csv.DictReader(open(Path(d) / fn, encoding="utf-8")))
        self.grid = grid
        self.optout = {r["student_id"] for r in rd("students.csv") if r["opt_out"] == "True"}
        self.members = {r["section_id"]: r["members"].split("|") for r in rd("sections.csv")}
        self.frag = {r["frag_id"]: r for r in rd("fragments.csv")}

    def coord(self, pid, fid):
        f = self.frag[fid]
        if pid.startswith("STUDENT:"): role, uid, org = "STUDENT", pid.split(":")[1], None
        else: (role, org), uid = pid.split("@"), None
        ids = f["subject_ids"].split("|") if f["subject_ids"] else None
        subs = set(ids) if ids else set(self.members[f["section_id"]]) if f["kind"] == "aggregate" else set()
        srel = "self" if (uid and subs == {uid}) else "other_restricted" if (ids and any(s in self.optout for s in ids)) else "other_public"
        scope = dept(f["section_id"]) + "/" + f["section_id"]
        return role, f["attr"], int(f["tier"]), srel, ("in_charge" if (org and scope.startswith(org + "/")) else "outside")

    def entitled(self, pid, fid):
        return bool(self.grid.permit(*self.coord(pid, fid)))
