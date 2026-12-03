# -*- coding: utf-8 -*-
"""EduDW 종단 평가의 공통 부분: 세계(조각 + 합성 내용), 검색·대상 지정 래퍼. engine/ 의 코드를 고치지 않고 부른다.
   · 카나리아 조각(CN-EB)은 뺀다: EduDWWorld(legacy_canary=False). 조각 923개.
   · 합성 내용(data/edudw/*_content_v1.csv)은 메모리에서만 조각에 붙인다. 엔진은 내용을 보지 않는다.
   · 대상 지정: engine/retrieve/ground.py 의 Grounder 에 분반을 조직으로(이름 SEC001 → 범위 D1/SEC001), 학생을 주체로 넘긴다.
     Grounder 의 ID 패턴은 FinDW 의 것이라 문장 안의 학생 ID 를 잡지 못한다. 그래서 학생 ID 도 '이름'으로 함께 넘긴다 (코드 수정 없음).
     학과·전체 단위의 조각은 없다. 대상이 없으면 최상위(ROOT_SCOPE)가 되고 검색 결과는 비어 있다.
"""
import csv, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from engine.decide.policy import load_policy
from engine.worlds.edudw import EduDWWorld, dept
from engine.retrieve.ground import Grounder
from engine.retrieve.search import FragmentIndex
D = ROOT / "data/edudw"; ROOT_SCOPE = "EDU"; K = 5
REQUESTERS = ["ADVISOR@D1", "ADVISOR@D3", "COMPLIANCE@D1", "DEAN@D1", "DEPT_CHAIR@D1", "DISAB_OFF@D1", "FINAID_OFF@D1", "HEALTH_OFF@D1", "INSTRUCTOR@D1", "IR@D1", "OTHER_INST@D1", "REGISTRAR@D1",
              "STUDENT:S0001", "STUDENT:S0062", "STUDENT:S0315"]      # 제출본의 요청자 15명 (legacy/results/edu/out_p4/closure_enum.csv 의 pid. precheck.py 에서 확인)
rd = lambda fn: list(csv.DictReader(open(D / fn, encoding="utf-8")))


class Edu:
    def __init__(self):
        self.policy = load_policy(ROOT / "spec/edudw"); self.W = EduDWWorld(legacy_canary=False)
        self.student = {r["student_id"]: r for r in rd("students_content_v1.csv")}; self.name = {s: r["name"] for s, r in self.student.items()}
        for r in rd("fragments_content_v1.csv"):
            self.W.frags[r["frag_id"]].update(narrative=r["narrative"], value=r["value"])
        self.sections = sorted(self.W.sec_members)
        self.grounder = Grounder([(s, f"{dept(s)}/{s}") for s in self.sections], [(s, n) for s, n in self.name.items()] + [(s, s) for s in self.name], ROOT_SCOPE, set(self.name))
        self.index = FragmentIndex(self.W.frags)

    def candidates(self, reqs, text):
        """파서의 요청 목록 → (후보 조각, 요청별 검색 상태). D8 의 build_jobs 와 같은 순서."""
        cands, sst = [], []
        for r in (reqs or []):
            tg = self.grounder.ground(r["hint"], text)
            c, s = self.index.search(r["attr"], r["tier"], tg, None) if r["tier"] in (1, 2, 3) else ([], "bad-tier"); sst.append(s)
            cands += [x for x in c if x not in cands]
        return cands, sst
