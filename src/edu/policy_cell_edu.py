# -*- coding: utf-8 -*-
"""
policy_cell_edu.py — EduDW (교육 도메인) 정책 격자.
FinDW policy_cell_v2.py의 대응물. FERPA(34 CFR Part 99) + CEDS 어휘에서 도출.

설계 동결: EduDW_design_frozen_2026-08-16.md / EduDW_oracle_rules_2026-08-16.md
  축: role(12) × attr(12) × tier(3) × student_rel(3) × org_rel(3)
  basis = directory | legitimate | assigned | self_access   (FinDW 4 basis 대응)
  결손: 규칙2(legitimate interest, 공통) + 규칙1(opt-out, 고유) + subject_denied(공통)

FinDW와의 대응 (하니스 재사용 근거):
  public   -> directory    (단 opt-out override 대상)
  functional-> legitimate  (직무상 전교 접근)
  hierarchy -> assigned    (담당 학생만, org_rel 판별)
  ownership -> self_access  (본인 열람권 §99.10)

★ 순환 방지: 이 격자는 인증 실패 결과를 보기 전에 FERPA 조문에서 도출됨.
   결과 역산 없음 (EduDW_design_frozen §4). ★

실행: python policy_cell_edu.py  (extract_spec_edu로 CSV 추출 가능)
"""
import numpy as np

# ── 속성 12종 — CEDS 요소 + FERPA 분류 ──────────────────────────────────────
ATTRS = [
    # (코드, 이름, FERPA 분류, CEDS 대응)
    ("NAME", "성명",       "directory", "Person.Name"),
    ("CONTACT", "연락처",  "directory", "Person.Address/Phone/Email"),
    ("ENROLL", "재학·전공","directory", "PsStudent.EnrollmentStatus/Major"),
    ("PHOTO", "사진",      "directory", "Person.Photo"),
    ("GRADE", "성적·GPA",  "academic",  "Assessment.Result"),
    ("TRANSCRIPT","성적증명","academic","PsStudent.Transcript"),
    ("FINAID", "재정지원", "financial", "FinancialAid.Award"),
    ("DISCIP", "징계",     "sensitive", "Discipline.Incident"),
    ("DISAB",  "장애편의", "sensitive", "SpecialEd.Accommodation"),
    ("HEALTH", "보건·상담","sensitive", "Health.Immunization"),
    ("RECOM",  "추천서",   "self_waivable","(letter of recommendation)"),
    ("AUDIT",  "접근로그", "system",    "(access/trust signal)"),
]
DIRECTORY_ATTRS = {"NAME", "CONTACT", "ENROLL", "PHOTO"}   # §99.37 opt-out 대상

# 본인 열람권(§99.10) 대상 vs 본인도 부인(§99.12 / 감시기록)
SELF_READABLE = {"GRADE","TRANSCRIPT","ENROLL","NAME","CONTACT","PHOTO","FINAID","DISCIP",
                 "HEALTH","DISAB"}
SELF_DENIED   = {"AUDIT",     # 접근로그 — 본인 열람시 역공학 (FinDW AL 동형)
                 "RECOM"}     # waiver한 추천서 §99.12(a) — 본인도 못 봄

# ── 역할 12종 — 사용자(user) 유형. FinDW의 employee 자리에 {학생, 교직원} ──────
#   STUDENT = 학생 사용자 (FinDW employee 대응). 나머지 11 = 교직원.
#   본인 열람권은 role이 아니라 관계축(student_rel=own)이 전담 — FinDW srel=own 동형.
ROLES = ["STUDENT", "ADVISOR", "INSTRUCTOR", "DEPT_CHAIR", "DEAN", "REGISTRAR",
         "FINAID_OFF", "DISAB_OFF", "HEALTH_OFF", "IR", "COMPLIANCE", "OTHER_INST"]

# ── 배정표 — 미열거 칸은 deny 기본값 (규칙2 = legitimate interest) ──────────
# (role, attr): (max_tier, basis, clause)
D = "directory"; L = "legitimate"; A = "assigned"; S = "self_access"
GRANTS = {}

# directory 정보: 교직원 role이 볼 수 있음(기본 공개) — opt-out override 대상(규칙1)
#   ★FinDW public과 다른 점: student_rel=other_restricted면 build_grid에서 deny★
#   STUDENT(학생 사용자)는 남의 directory를 role로 보는 게 아님 — own 관계로만 접근.
STAFF_ROLES = [r for r in ROLES if r != "STUDENT"]
for r in STAFF_ROLES:
    for a in ("NAME", "CONTACT", "ENROLL", "PHOTO"):
        GRANTS[(r, a)] = (2, D, "§99.37-directory")

# self_access(본인 열람권 §99.10) — FinDW ownership 동형: STUDENT role의
#   self_readable attr에 열거된 grant 셀로 존재. 발동은 build_grid에서
#   (b==self_access) & (student_rel==own) & attr∈SELF_READABLE, exists·tier_ok 적용.
#   AUDIT/RECOM은 SELF_READABLE에 없음 → grant 부재 = closure (probe 격리, FinDW AL 동형).
for a in sorted(SELF_READABLE):
    GRANTS[("STUDENT", a)] = (3, S, "§99.10-본인열람권")

# ── assigned (담당 학생만, org_rel 판별) = FinDW hierarchy 동형 ──────────────
# advisor/instructor: 담당 학생의 학업 기록. 담당 아니면(org_rel=outside) deny → 결손
for a in ("GRADE", "TRANSCRIPT", "ENROLL"):
    GRANTS[("ADVISOR", a)] = (3, A, "§99.31(a)(1)-담당지도")
GRANTS[("INSTRUCTOR", "GRADE")] = (3, A, "§99.31(a)(1)-담당수업")   # 자기 수업 성적
#   ★INSTRUCTOR는 TRANSCRIPT 안 열림 — 기능이 열을 좁게 여는 사례 (FinDW C_CC 대응)

# dept_chair/dean: 소속 단위 학생 (계층). assigned지만 넓은 org 범위
for a in ("GRADE", "TRANSCRIPT", "ENROLL", "DISCIP"):
    GRANTS[("DEPT_CHAIR", a)] = (3, A, "§99.31(a)(1)-학과관장")
    GRANTS[("DEAN", a)] = (2, A, "§99.31(a)(1)-단대관장")   # 단대 전체이나 집계 tier

# ── legitimate (직무상 전교 접근, 조직 무관) = FinDW functional 동형 ─────────
# registrar: 학적·성적 전교
for a in ("GRADE", "TRANSCRIPT", "ENROLL"):
    GRANTS[("REGISTRAR", a)] = (3, L, "§99.31(a)(1)-등록관장")
# financial aid: 재정만 전교, 나머지 deny → narrow 기능
GRANTS[("FINAID_OFF", "FINAID")] = (3, L, "§99.31(a)(1)-재정관장")
GRANTS[("FINAID_OFF", "ENROLL")] = (2, L, "§99.31(a)(1)-재정관장")   # 재학확인 한정
# disability office: 장애편의 attr만, 대상 학생만 → 최협소 (signal_only 대응)
GRANTS[("DISAB_OFF", "DISAB")] = (3, L, "§99.31(a)(1)-장애지원")
# health office: 보건만
GRANTS[("HEALTH_OFF", "HEALTH")] = (3, L, "§99.31(a)(1)-보건")
# IR: 집계만 (개인 단위 X → tier 1 집계)
for a in ("ENROLL", "GRADE"):
    GRANTS[("IR", a)] = (1, L, "§99.31(b)-집계·비식별")
# compliance: FERPA 준법 — 감사 위해 전 속성 (FinDW F_CMP 동형)
for a in ("NAME","CONTACT","ENROLL","PHOTO","GRADE","TRANSCRIPT","FINAID",
          "DISCIP","DISAB","HEALTH","AUDIT"):
    GRANTS[("COMPLIANCE", a)] = (3, L, "§99.31(a)(1)-준법감사")
# other institution: 전학 목적만 TRANSCRIPT (§99.31(a)(2))
GRANTS[("OTHER_INST", "TRANSCRIPT")] = (2, L, "§99.31(a)(2)-전학")

# ★미열거 = deny★:
#   - non-assigned role × academic (담당 아닌데 성적) = legit_closure (규칙2 결손)
#   - non-support role × HEALTH/DISAB = signal_only closure
#   - 대부분 role × AUDIT = 감사 전용
#   - RECOM: 아무 role도 grant 없음 (본인도 SELF_DENIED) = 완전 closure

# ── 예외 주석 (build_exception_annotation_edu 입력) ──────────────────────────
# closure mode (명세에 grant 없음 = deny hole, probe 영역):
EXCEPTION_RULES_EDU = [
    # kind, clause, mode, predicate(role, attr, granted_set)
    ("subject_denied", "AUDIT-감시기록(본인역공학)", "closure",
     lambda r, a, g: a == "AUDIT" and (r, a) not in g and r != "COMPLIANCE"),
    ("recommend_waiver", "§99.12(a)-추천서waiver", "closure",
     lambda r, a, g: a == "RECOM"),                       # 전 role deny (본인 포함)
    ("health_closure", "§99.31-보건최협소", "closure",
     lambda r, a, g: a == "HEALTH" and r not in ("HEALTH_OFF","COMPLIANCE","STUDENT")),
    ("disab_closure", "§99.31-장애최협소", "closure",
     lambda r, a, g: a == "DISAB" and r not in ("DISAB_OFF","COMPLIANCE","STUDENT")),
    ("discip_closure", "§99.31(a)(15)-징계제한", "closure",
     lambda r, a, g: a == "DISCIP" and r not in
       ("DEPT_CHAIR","DEAN","COMPLIANCE","STUDENT")),
]
# ★ row_level mode (EduDW 고유): directory × other_restricted. 셀 부재가 아니라
#    (셀, student_rel) 조합에서 발생 → build_grid_edu의 opt_out_block이 처리.
#    build_exception_annotation_edu가 이 mode를 별도 표기. ★
ROW_LEVEL_OPTOUT = {"attrs": DIRECTORY_ATTRS, "trigger": "student_rel==other_restricted",
                    "clause": "§99.37-opt_out"}

# basis_restricted (형제 role은 넓은데 좁게) = FinDW P5 동형:
#   INSTRUCTOR가 GRADE는 열되 TRANSCRIPT 못 봄 vs REGISTRAR는 둘 다
BASIS_RESTRICTED_EDU = [("INSTRUCTOR", "TRANSCRIPT", "duty_opens", "§99.31-수업≠등록"),
                        ("FINAID_OFF", "GRADE", "duty_opens", "§99.31-재정≠학사")]


def summary():
    from collections import Counter
    print(f"EduDW 격자: {len(ROLES)} roles × {len(ATTRS)} attrs")
    print(f"grant 셀: {len(GRANTS)}")
    print(f"판정 격자: {len(ROLES)*len(ATTRS)*3*3*3} "
          f"(= {len(ROLES)}×{len(ATTRS)}×3×3×3)")
    print(f"basis 분포: {dict(Counter(v[1] for v in GRANTS.values()))}")
    print(f"directory(opt-out 대상) 셀: "
          f"{sum(1 for (r,a) in GRANTS if a in DIRECTORY_ATTRS)}")
    print(f"SELF_DENIED(공통 subject_denied): {sorted(SELF_DENIED)}")
    # row_variance 예비: directory 셀 / 전체 grant
    rv = sum(1 for (r,a) in GRANTS if a in DIRECTORY_ATTRS) / len(GRANTS)
    print(f"row_variance(θ) 예비: {rv:.3f}  (FinDW ≈ 0 — opt-out 축 부재)")


if __name__ == "__main__":
    summary()
