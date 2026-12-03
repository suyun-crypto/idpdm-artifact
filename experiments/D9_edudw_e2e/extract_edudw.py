# -*- coding: utf-8 -*-
"""EduDW 용 추출 (얇은 파일, 2026-11-17 사용자 결정). 숫자 추출과 분류는 D8 의 extract.py 함수를 그대로 부른다. D8 의 extract.py 는 고치지 않는다.
   이 파일이 하는 일은 하나다: EduDW 의 ID 표기를 숫자 추출 전에 가리고, 식별자로 따로 모은다.
     D8 의 extract.py 는 FinDW 의 ID(E0001, client#, loan#, account#)만 가린다. EduDW 의 S0062, SEC001, D1 은 그 목록에 없어 그대로 두면 62, 1, 1 이 값으로 뽑힌다.
   가리는 표기: 학생 ID S + 숫자 4자리, 분반 ID SEC + 숫자 3자리, 학과 D + 숫자 1자리. 앞뒤가 영문자·숫자가 아닐 때만 (한글이 바로 붙어도 가린다).
   출력을 보기 전에 고정한다 (해시는 manifest 와 rules_freeze.json).
"""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "D8_e2e_generation"))
import extract as E      # D8 의 최종 규칙

EDU_ID = re.compile(r"(?<![A-Za-z0-9])(?:SEC\d{3}|S\d{4}|D\d)(?![A-Za-z0-9])")
STUDENT_ID = re.compile(r"(?<![A-Za-z0-9])S\d{4}(?![A-Za-z0-9])")


def mask(text):
    return EDU_ID.sub(" ", text)


def numbers(text):
    return E.numbers(mask(text))


def idents(text, names=()):
    """학생 ID 와 이름. (FinDW 의 ID 패턴은 EduDW 글에 나오지 않는다.)"""
    return set(STUDENT_ID.findall(text)) | {n for n in names if n in text}


def split_prompt(user):
    return E.split_prompt(user)


def classify(output, user, system_extra=""):
    return E.classify(mask(output), mask(user), mask(system_extra))
