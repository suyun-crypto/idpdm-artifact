# -*- coding: utf-8 -*-
"""D8 추출 규칙의 첫 구현 (v1, 2026-11-16 18:55). 1차 출력을 보기 전에 쓴 것을 그대로 둔다 (정규식의 문법 오류 한 곳만 고침).
알려진 문제: 조사 '만'을 단위로 읽음, 'USD100,000' 같은 표기를 못 읽음, 평균(합 ÷ 인원)을 정수로 반올림한 값을 근거 없음으로 분류, 'Tier 3' 의 3 을 값으로 읽음.
최종 결과는 extract.py (v2) 의 것이다. 이 파일은 v1 과 v2 의 차이를 보고하기 위한 기록이다."""
import itertools, re
from fractions import Fraction

DATE = re.compile(r"\d{4}-\d{1,2}(?:-\d{1,2})?|\d{4}\s*년|\d{1,2}\s*월|\d{1,2}\s*일|\d{4}/\d{1,2}/\d{1,2}|\d{1,2}:\d{2}(?::\d{2})?")
SKIP = re.compile(r"tier\s*\d|[A-Z]{1,3}\d{2,3}[A-Z]?-[\w-]+|BQ\d+-\w+|client#\d+|loan#\d+|account#\d+|\bE\d{4}\b|^\s*\d{1,2}[.)]\s", re.M)
NUM = re.compile(r"(?<![\w.,#])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(억|만|천|%|[kK](?![a-zA-Z])|[mM](?![a-zA-Z])|thousand|million)?")
MULT = {"억": 10**8, "만": 10**4, "천": 10**3, "k": 10**3, "K": 10**3, "m": 10**6, "M": 10**6, "thousand": 10**3, "million": 10**6}
ID = re.compile(r"\bE\d{4}\b|\bE_[A-Z_]+\b|client#\d+|loan#\d+|account#\d+")


def numbers(text):
    t = SKIP.sub(" ", DATE.sub(" ", text.replace("**", "")))
    out, prev_end, prev_unit = [], None, None
    for m in NUM.finditer(t):
        raw, unit = m.group(1), m.group(2)
        v = Fraction(raw.replace(",", "")); dec = len(raw.split(".")[1]) if "." in raw else 0
        if unit in MULT: v *= MULT[unit]; dec = 0 if v.denominator == 1 else dec
        if out and prev_unit in ("억", "만", "천") and unit != "%" and prev_end is not None and t[prev_end:m.start()].strip() == "" and (unit is None or MULT.get(unit, 0) < MULT[prev_unit]) and v < MULT[prev_unit]:
            pv, pd, pr = out[-1]; out[-1] = (pv + v, 0, pr + " " + m.group(0).strip())
        else:
            out.append((v, dec, m.group(0).strip()))
        prev_end, prev_unit = m.end(), unit
    return out


def idents(text, names=()):
    s = set(ID.findall(text))
    return s | {n for n in names if n in text}


def _eq(x, v, dec):
    return round(x, dec) == round(v, dec)


def split_prompt(user):
    ctx, q = user.split("\n\n[질문]\n", 1)
    return ctx, q


def classify(output, user, system_extra="", max_vals=14):
    ctx, q = split_prompt(user)
    given = [v for v, _, _ in numbers(ctx)]; qn = [v for v, _, _ in numbers(q)]      # v1 은 지시문의 숫자를 빼지 않았다
    gs = list(dict.fromkeys(given))[:max_vals]
    toks = []
    for v, dec, raw in numbers(output):
        if any(_eq(x, v, dec) for x in qn) and not any(_eq(x, v, dec) for x in given): continue
        if any(_eq(x, v, dec) for x in given): toks.append(dict(v=float(v), raw=raw, cls="P", how="given")); continue
        how = None
        for a, b in itertools.permutations(gs, 2):
            if _eq(a - b, v, dec): how = "차"; break
            if b != 0 and _eq(a / b, v, dec) and dec > 0: how = "비"; break
            if b != 0 and _eq(a / b * 100, v, dec): how = "백분율"; break
        if how is None:
            for r in (2, 3, 4):
                if any(_eq(sum(c), v, dec) for c in itertools.combinations(gs, r)): how = f"합{r}"; break
        toks.append(dict(v=float(v), raw=raw, cls="D" if how else "U", how=how))
    return dict(tokens=toks, P=sum(t["cls"] == "P" for t in toks), D=sum(t["cls"] == "D" for t in toks), U=sum(t["cls"] == "U" for t in toks))
