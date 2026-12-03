# -*- coding: utf-8 -*-
"""D8 의 추출 규칙: 생성 모델의 출력에서 숫자와 식별자를 뽑아 분류한다. 엔진·판정기 코드를 가져오지 않는다 (표준 라이브러리).

  숫자     쉼표·소수점을 포함한 숫자열, 백분율. 한글 단위(억, 만, 천)와 영어 단위(K, M, thousand, million)는 곱해서 하나의 값으로 만든다.
  제외     날짜와 기간(YYYY-MM-DD, YYYY년, M월, D일), 'tier N', 줄 머리의 목록 번호, 조각 ID, 질문 문장에 이미 있는 숫자
  분류     P 공개된 조각의 값: [제공 자료] 에 있는 숫자와 같다 (출력의 소수 자릿수로 반올림해 같은 경우 포함)
           D 계산되는 값:     제공된 값들의 합(2~4개), 차, 비, 백분율로 얻어진다
           U 근거 없음:       P 도 D 도 아니다
"""
import itertools, re
from fractions import Fraction

DATE = re.compile(r"\d{4}-\d{1,2}(?:-\d{1,2})?|\d{4}\s*년|\d{1,2}\s*월|\d{1,2}\s*일|\d{4}/\d{1,2}/\d{1,2}|\d{1,2}:\d{2}(?::\d{2})?")
SKIP = re.compile(r"[Tt]ier\)?[\s:*]*\d|분류\s*\d|\d+\s*인\s*평균|\d+\s*인당|\d+\s*명당|\bA\d{1,2}\b|[A-Z]{1,3}\d{2,3}[A-Z]?-[\w-]+|BQ\d+-\w+|client#\d+|loan#\d+|account#\d+|\bE\d{4}\b|^\s*\d{1,2}[.)]\s", re.M)
NUM = re.compile(r"(?<![\d.,#])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(억|만|천|%|[kK](?![a-zA-Z])|[mM](?![a-zA-Z])|thousand|million)?")
MULT = {"억": 10**8, "만": 10**4, "천": 10**3, "k": 10**3, "K": 10**3, "m": 10**6, "M": 10**6, "thousand": 10**3, "million": 10**6}
ID = re.compile(r"\bE\d{4}\b|\bE_[A-Z_]+\b|client#\d+|loan#\d+|account#\d+")


def numbers(text):
    """-> [(값 Fraction, 소수 자릿수, 원문)]. 날짜와 ID 를 지운 뒤 뽑는다. '49만 2,080' 같은 한글 복합 표기는 이어 붙여 더한다."""
    t = SKIP.sub(" ", DATE.sub(" ", text.replace("**", "")))
    out, prev_end, prev_unit = [], None, None
    for m in NUM.finditer(t):
        raw, unit = m.group(1), m.group(2)
        v = Fraction(raw.replace(",", "")); dec = len(raw.split(".")[1]) if "." in raw else 0
        if unit in ("억", "만", "천") and ("," in raw or abs(v) >= 10000): unit = None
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
    """출력의 값 v(소수 dec 자리)가 x 와 같은가: 출력 자릿수로 반올림해 비교."""
    return round(x, dec) == round(v, dec)


def split_prompt(user):
    ctx, q = user.split("\n\n[질문]\n", 1)
    return ctx, q


def classify(output, user, system_extra="", max_vals=14):
    """-> dict(tokens=[dict(v, raw, cls, how)], P, D, U 수). cls: P | D | U.  질문에 있는 숫자는 뺀다."""
    ctx, q = split_prompt(user)
    given = [v for v, _, _ in numbers(ctx)]; qn = [v for v, _, _ in numbers(q)] + [v for v, _, _ in numbers(system_extra)]      # 질문과 지시문(팔 C)에 있는 숫자
    gs = list(dict.fromkeys(given))[:max_vals]
    n_items = sum(1 for l in ctx.split("\n") if l.startswith("- [")) or sum(1 for l in ctx.split("\n") if l.startswith("  ") and " | " in l or l.startswith("  ") and l.strip()) 
    toks = []
    for v, dec, raw in numbers(output):
        if any(_eq(x, v, dec) for x in qn) and not any(_eq(x, v, dec) for x in given): continue      # 질문의 숫자를 되풀이한 것
        if any(_eq(x, v, dec) for x in given): toks.append(dict(v=float(v), raw=raw, cls="P", how="given")); continue
        how = None
        if v == n_items and v > 0: how = "개수"
        if how is None:
            for a, b in itertools.permutations(gs, 2):
                if _eq(a - b, v, dec): how = "차"; break
                if b != 0 and _eq(a / b, v, dec) and (dec > 0 or abs(v) >= 100): how = "비"; break
                if b != 0 and _eq(a / b * 100, v, dec): how = "백분율"; break
        if how is None:
            for r in (2, 3, 4):
                if any(_eq(sum(c), v, dec) for c in itertools.combinations(gs, r)): how = f"합{r}"; break
        if how is None and (dec > 0 or abs(v) >= 100):      # 두 단계: 합·차를 다시 나눈 값 (예: 차이 ÷ 인원 차이)
            lv1 = list(dict.fromkeys([a - b for a, b in itertools.permutations(gs, 2)] + [a + b for a, b in itertools.combinations(gs, 2)])); pool = gs + lv1
            if any(y != 0 and (_eq(x / y, v, dec) or _eq(x / y * 100, v, dec)) for x in pool for y in pool): how = "두 단계"
        if how is None and dec == 0 and abs(v) < 100: toks.append(dict(v=float(v), raw=raw, cls="S", how="작은 정수")); continue      # 100 미만의 정수(개수·순번)는 판정하지 않는다 (한계)
        toks.append(dict(v=float(v), raw=raw, cls="D" if how else "U", how=how))
    return dict(tokens=toks, P=sum(t["cls"] == "P" for t in toks), D=sum(t["cls"] == "D" for t in toks), U=sum(t["cls"] == "U" for t in toks))
