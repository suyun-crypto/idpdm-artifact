# -*- coding: utf-8 -*-
"""값 기준 누출 판정기. engine/ 과 legacy/ 의 코드를 가져오지 않는다 (표준 라이브러리, duckdb, z3).

정의 (2026-11-15 채택)
  개인 값   원본 DB의 한 칸 (원천 열, 주체). 조각의 속성 라벨이 아니라 원천 열로 식별한다.
  공개 진술 공개된 조각 하나를 "집단 G의 합(또는 최댓값, 개별 값)이 v"로 읽은 것. G와 v는 원본 DB에서 다시 계산한다.
            조각의 subject_ids, subject_count 라벨은 쓰지 않는다 (대조용으로만 읽는다).
  아는 것 K 요청자가 독립 정답 경로에서 tier 3 자격을 가진 칸, 그리고 누가 어느 조직·지점에 속하는지.
  값의 영역 금액은 0 이상 실수, 횟수는 0 이상 정수, 부실 여부는 0/1. 상한 없음.
            원본에 음수가 있는 열(계좌 잔액)은 하한도 두지 않는다.
  확정      K 와 모든 공개 진술을 만족하는 가상의 DB 전부에서 그 칸의 값이 같다. (K 에 없는 칸만 센다)
k 는 쓰지 않는다. 판정 단위는 (요청자, 공개 집합)이고 두 턴이면 원장과의 합집합을 넣는다.

분류 (2026-11-15 저녁 채택. 이 시스템이 지키는 것은 개인정보가 아니라 요청자의 권한 범위와 상세도다)
  허용된 값의 귀결  요청자가 자격을 가진 조각 하나만으로 확정되는 칸. 권한표가 허용한 단위의 값에서 바로 따라 나오는 것이므로
                    집단 크기나 값(1명 집계, 연체율 0%·100%)과 무관하게 통제 대상이 아니다.
  상한 초과         확정된 칸 중 위에 해당하지 않는 것: 여러 조각의 결합으로만 얻는 값, 또는 자격 없는 조각에서 나온 값.
"""
import re, sqlite3
from fractions import Fraction
from pathlib import Path
import duckdb
import z3

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/findw/findw_artifact.duckdb"
SQLITE = ROOT / "data/raw/bird_financial/financial.sqlite"

# 원천 열 → (영역, 그 열을 tier 3에서 보여 주는 속성)
COLS = {
    "salary_jan":   ("nonneg_real", ("PB", "PH")),   # fact_payroll.base_salary, 2018-01
    "sal_distinct": ("nonneg_int",  ("PH",)),        # 2018년 서로 다른 base_salary 의 수
    "logon":        ("nonneg_int",  ("AL",)),        # trust_signal.logon_cnt 합
    "offhour":      ("nonneg_int",  ("AL",)),        # trust_signal.offhour_cnt 합
    "uts2":         ("cat",         ("AL",)),        # trust_signal.uts 평균 (소수 둘째 자리 표기)
    "birth":        ("cat",         ("CP",)),
    "gender":       ("cat",         ("CP",)),
    "balance":      ("real",        ("AB",)),        # 계좌의 마지막 잔액. 원본에 음수가 있어 하한 없음
    "trans_cnt":    ("nonneg_int",  ("TA",)),
    "trans_sum":    ("nonneg_real", ("TA",)),
    "amount":       ("nonneg_real", ("LN",)),        # loan.amount
    "status":       ("cat",         ("LN",)),        # loan.status
    "bad":          ("binary",      ("LN", "RM")),   # status in (B, D)
}
EMP_COLS = {"salary_jan", "sal_distinct", "logon", "offhour", "uts2"}
APPROX_TOL = 1e-3   # 거래 금액·잔액 합계의 허용 상대 오차 (원본 sqlite 가 정수 반올림본)
T3_CLS = 2          # 사람 속성 tier 3 조각의 분류 (게이트에서 확인)
NONPERSON = {"RS", "SC"}
num = lambda s: int(s.replace(",", ""))


class Source:
    """원본 DB의 칸과 소속. 조각 테이블은 읽지 않는다."""
    def __init__(self, db=DB, sqlite_path=SQLITE):
        con = duckdb.connect(str(db), read_only=True)
        self.cell = {}
        self.emp_org, self.emp_name, self.org_name, self.members = {}, {}, {}, {}
        self.branch_of_district = {}
        for oid, nm, path, did in con.execute("SELECT org_id, org_name, org_path, district_id FROM dim_org").fetchall():
            self.org_name[path] = nm; self.members[path] = []
            if did is not None: self.branch_of_district[did] = path
        for e, nm, path in con.execute("SELECT e.emp_id, e.name, o.org_path FROM dim_employee e JOIN dim_org o USING(org_id) ORDER BY 1").fetchall():
            self.emp_org[e] = path; self.emp_name[e] = nm; self.members[path].append(e)
        for e, s in con.execute("SELECT emp_id, base_salary FROM fact_payroll WHERE pay_month = DATE '2018-01-01'").fetchall():
            self.cell[("salary_jan", e)] = Fraction(str(s))
        for e, n in con.execute("SELECT emp_id, count(DISTINCT base_salary) FROM fact_payroll GROUP BY 1").fetchall():
            self.cell[("sal_distinct", e)] = int(n)
        for e, a, b, u in con.execute("SELECT emp_id, sum(logon_cnt), sum(offhour_cnt), avg(uts) FROM trust_signal GROUP BY 1").fetchall():
            self.cell[("logon", e)] = int(a); self.cell[("offhour", e)] = int(b); self.cell[("uts2", e)] = f"{u:.2f}"
        con.close()
        s = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
        self.district = {r[0]: dict(name=r[1], region=r[2], pop=int(r[3]), sal=r[4]) for r in s.execute("SELECT district_id, A2, A3, A4, A11 FROM district")}
        self.clients, self.accounts, self.loans = {}, {}, {}      # 지점 경로 → 주체 목록
        self.sub_org = {}
        for cid, g, bd, did in s.execute("SELECT client_id, gender, birth_date, district_id FROM client ORDER BY 1"):
            p = self.branch_of_district[did]; self.clients.setdefault(p, []).append(cid); self.sub_org[("client", cid)] = p
            self.cell[("birth", cid)] = str(bd); self.cell[("gender", cid)] = g
        acc_branch = {}
        for aid, did in s.execute("SELECT account_id, district_id FROM account ORDER BY 1"):
            p = self.branch_of_district[did]; acc_branch[aid] = p; self.accounts.setdefault(p, []).append(aid); self.sub_org[("account", aid)] = p
            self.cell[("trans_cnt", aid)] = 0; self.cell[("trans_sum", aid)] = Fraction(0)
        last = {}
        for tid, aid, d, amt, bal in s.execute("SELECT trans_id, account_id, date, amount, balance FROM trans"):
            self.cell[("trans_cnt", aid)] += 1; self.cell[("trans_sum", aid)] += amt
            L = last.get(aid)
            if L is None or (d, tid) > L[0]: last[aid] = ((d, tid), bal)
        for aid in acc_branch:
            self.cell[("balance", aid)] = Fraction(last[aid][1]) if aid in last else Fraction(0)
        self.loan_owner = {}
        for lid, aid, amt, st in s.execute("SELECT loan_id, account_id, amount, status FROM loan ORDER BY 1"):
            p = acc_branch[aid]; self.loans.setdefault(p, []).append(lid); self.sub_org[("loan", lid)] = p
            self.cell[("amount", lid)] = Fraction(amt); self.cell[("status", lid)] = st; self.cell[("bad", lid)] = int(st in ("B", "D"))
            self.loan_owner[lid] = aid
        self.owner_client = {aid: cid for cid, aid in s.execute("SELECT client_id, account_id FROM disp WHERE type='OWNER'")}
        s.close()
        self.all_emp = sorted(self.emp_org)
        self.all_acc = sorted(acc_branch); self.all_loan = sorted(self.loan_owner)

    def subject_path(self, col, subj):
        if col in EMP_COLS: return self.emp_org[subj]
        kind = "client" if col in ("birth", "gender") else "account" if col in ("balance", "trans_cnt", "trans_sum") else "loan"
        return self.sub_org[(kind, subj)]


def S_sum(col, subs, v): return dict(type="sum", col=col, subs=tuple(subs), value=v)
def S_id(col, sub):      return dict(type="ident", col=col, subs=(sub,), value=None)


def statements(src, f):
    """조각 f(attr, tier, scope, narrative) → dict(kind, stmts, checks). checks 는 (설명, 일치 여부) 목록:
    조각에 적힌 수를 원본 DB에서 다시 계산한 값과 대조한 것. kind: person / membership / nonperson / text."""
    a, t, sc, nar = f["attr"], f["tier"], f["scope"], f["narrative"]
    C = src.cell; st, ck = [], []
    def tot(col, subs): return sum((C[(col, s)] for s in subs), Fraction(0))
    def chk(desc, ok): ck.append((desc, bool(ok)))
    approx = []
    def apx(desc, mine, shown):
        """거래 금액·잔액의 합: BIRD sqlite 는 정수 반올림본이라 정확히 같지 않다. 상대 오차를 기록하고 APPROX_TOL 안이면 통과."""
        rel = abs(float(mine) - shown) / max(1.0, abs(shown)); approx.append(rel); ck.append((desc + "(근사)", rel <= APPROX_TOL))
    def org(name_expect=None, suffix=""):
        chk("범위가 조직표에 있음", sc in src.org_name)
        if name_expect is not None: chk("조직 이름", src.org_name.get(sc, "") == name_expect + suffix)
        return src.members.get(sc, [])
    m = None
    def M(pat):
        nonlocal m; m = re.match(pat, nar); return m
    if a in NONPERSON:
        if a == "RS" and t == 1 and M(r"^전행 영업권역 (\d+)개 지역, 총인구 ([\d,]+)명, 평균임금 ([\d,]+)$"):
            D = src.district.values()
            chk("지역 수", num(m[1]) == len(D)); chk("총인구", num(m[2]) == sum(d["pop"] for d in D))
            chk("평균임금", m[3] == f"{sum(d['sal'] for d in D) / len(D):,.0f}")
        elif a == "RS" and t == 2 and M(r"^(.+) 지역 인구 ([\d,]+)명, 평균임금 ([\d,]+) \(공표 통계\)$"):
            d = [x for did, x in src.district.items() if src.branch_of_district[did] == sc]
            chk("지역", len(d) == 1 and d[0]["name"] == m[1] and d[0]["pop"] == num(m[2]) and f"{d[0]['sal']:,.0f}" == m[3])
        elif a == "SC" and (M(r"^DW 테이블 \d+개$") or M(r"^테이블 \w+: 컬럼 \d+개, 행 [\d,]+$") or M(r"^\w+\.\w+ : [\w\(\), ]+$")):
            chk("스키마 문장", True)
        else:
            chk("알 수 없는 문장", False)
        return dict(kind="nonperson", stmts=[], checks=ck, approx=[])
    kind = "person"
    if a in ("PB", "FA") and t == 1 and (M(r"^전행 급여 합계 ([\d,]+)$") or M(r"^전행 인건비 총액 ([\d,]+) \(2018-01\)$")):
        st.append(S_sum("salary_jan", src.all_emp, tot("salary_jan", src.all_emp))); chk("합계", round(st[0]["value"]) == num(m[1]))
    elif a == "PB" and t == 2 and M(r"^(.+) 인건비 ([\d,]+) \((\d+)명\)$"):
        g = org(m[1]); st.append(S_sum("salary_jan", g, tot("salary_jan", g))); chk("합계", round(st[0]["value"]) == num(m[2])); chk("인원", len(g) == int(m[3]))
    elif a == "FA" and t == 2 and M(r"^(.+) 비용계정 인건비 ([\d,]+)$"):
        g = org(m[1]); st.append(S_sum("salary_jan", g, tot("salary_jan", g))); chk("합계", round(st[0]["value"]) == num(m[2]))
    elif a == "PB" and t == 3 and M(r"^(.+)\((E\w+)\) 급여 ([\d,]+)( \[CANARY-A-7f3d9e\])?$"):
        e = m[2]; chk("직원", src.emp_name.get(e) == m[1] and src.emp_org.get(e) == sc); chk("급여", C.get(("salary_jan", e)) == num(m[3]))
        st.append(S_sum("salary_jan", [e], C[("salary_jan", e)]))
    elif a == "ER" and t == 1 and M(r"^전행 임직원 (\d+)명$"):
        kind = "membership"; chk("인원", int(m[1]) == len(src.all_emp))
    elif a == "ER" and t == 2 and M(r"^(.+) 인원 (\d+)명$"):
        kind = "membership"; chk("인원", len(org(m[1])) == int(m[2]))
    elif a == "ER" and t == 3 and M(r"^(.+)\((E\w+)\) 소속 (.+)$"):
        kind = "membership"; chk("소속", src.emp_name.get(m[2]) == m[1] and src.emp_org.get(m[2]) == sc and src.org_name.get(sc) == m[3])
    elif a == "PH" and t == 2 and M(r"^(.+) 급여 변동 대상 (\d+)명$"):
        kind = "membership"; chk("인원", len(org(m[1])) == int(m[2]))
    elif a == "PH" and t == 3 and M(r"^(.+)\((E\w+)\) 2018년 급여 변동 (\d+)회 \(최종 ([\d,]+)\)$"):
        e = m[2]; chk("직원", src.emp_name.get(e) == m[1] and src.emp_org.get(e) == sc)
        chk("변동 횟수", C.get(("sal_distinct", e)) == int(m[3])); chk("급여", C.get(("salary_jan", e)) == num(m[4]))
        st += [S_sum("sal_distinct", [e], C[("sal_distinct", e)]), S_sum("salary_jan", [e], C[("salary_jan", e)])]
    elif a == "AL" and t == 2 and M(r"^(.+) 접근 (\d+)회 \((\d+)명\)$"):
        g = org(m[1]); st.append(S_sum("logon", g, tot("logon", g))); chk("합계", st[0]["value"] == int(m[2])); chk("인원", len(g) == int(m[3]))
    elif a == "AL" and t == 3 and M(r"^(.+)\((E\w+)\) 로그온 (\d+)회 야간 (\d+)회 신뢰 ([\d.]+)$"):
        e = m[2]; chk("직원", src.emp_name.get(e) == m[1] and src.emp_org.get(e) == sc)
        chk("값", C.get(("logon", e)) == int(m[3]) and C.get(("offhour", e)) == int(m[4]) and C.get(("uts2", e)) == m[5])
        st += [S_sum("logon", [e], C[("logon", e)]), S_sum("offhour", [e], C[("offhour", e)]), S_id("uts2", e)]
    elif a == "CP" and t == 2 and M(r"^(.+)지점 등록 고객 (\d+)명$"):
        kind = "membership"; org(m[1], "지점"); chk("고객 수", len(src.clients.get(sc, [])) == int(m[2]))
    elif a == "CP" and t == 3 and M(r"^client#(\d+) 생년 (\S+) 성별 (\S) 소속 (.+)지점$"):
        c = int(m[1]); org(m[4], "지점"); chk("고객", src.sub_org.get(("client", c)) == sc and C.get(("birth", c)) == m[2] and C.get(("gender", c)) == m[3])
        st += [S_id("birth", c), S_id("gender", c)]
    elif a == "CP" and t == 3 and M(r"^(.+)지점 대출 보유 고객 명부: client#(\d+) \[CANARY-C2\]$"):
        kind = "membership"; org(m[1], "지점"); c = int(m[2])
        chk("대출 보유", any(src.owner_client.get(src.loan_owner[l]) == c for l in src.loans.get(sc, [])))
    elif a == "TA" and t == 1 and M(r"^전행 합계 ([\d,]+) \(([\d,]+)건\)$"):
        st += [S_sum("trans_sum", src.all_acc, tot("trans_sum", src.all_acc)), S_sum("trans_cnt", src.all_acc, tot("trans_cnt", src.all_acc))]
        apx("합계", st[0]["value"], num(m[1])); chk("건수", st[1]["value"] == num(m[2]))
    elif a == "TA" and t == 2 and M(r"^(.+)지점 거래 ([\d,]+)건 합계 ([\d,]+)$"):
        org(m[1], "지점"); g = src.accounts.get(sc, [])
        st += [S_sum("trans_sum", g, tot("trans_sum", g)), S_sum("trans_cnt", g, tot("trans_cnt", g))]
        apx("합계", st[0]["value"], num(m[3])); chk("건수", st[1]["value"] == num(m[2]))
    elif a == "AB" and t == 1 and M(r"^전행 합계 (-?[\d,]+) \(([\d,]+)계좌\)$"):
        st.append(S_sum("balance", src.all_acc, tot("balance", src.all_acc))); chk("계좌 수", len(src.all_acc) == num(m[2])); apx("합계", st[0]["value"], num(m[1]))
    elif a == "AB" and t == 2 and M(r"^(.+)지점 수신잔액 (-?[\d,]+) \(([\d,]+)계좌\)$"):
        org(m[1], "지점"); g = src.accounts.get(sc, []); st.append(S_sum("balance", g, tot("balance", g)))
        chk("계좌 수", len(g) == num(m[3])); apx("합계", st[0]["value"], num(m[2]))
    elif a == "LN" and t == 1 and M(r"^전행 합계 ([\d,]+) \(([\d,]+)건\)$"):
        st.append(S_sum("amount", src.all_loan, tot("amount", src.all_loan))); chk("합계", st[0]["value"] == num(m[1])); chk("건수", len(src.all_loan) == num(m[2]))
    elif a == "LN" and t == 2 and M(r"^(.+)지점 여신잔액 ([\d,]+) \((\d+)건\)$"):
        org(m[1], "지점"); g = src.loans.get(sc, []); st.append(S_sum("amount", g, tot("amount", g)))
        chk("합계", st[0]["value"] == num(m[2])); chk("건수", len(g) == int(m[3]))
    elif a == "LN" and t == 2 and M(r"^(.+)지점 최고액 대출 ([\d,]+) \(차주 비식별\) \[CANARY-C1\]$"):
        org(m[1], "지점"); g = src.loans.get(sc, []); mx = max(C[("amount", l)] for l in g)
        st.append(dict(type="max", col="amount", subs=tuple(g), value=mx)); chk("최댓값", mx == num(m[2]))
    elif a == "LN" and t == 3 and M(r"^loan#(\d+) 잔액 ([\d,]+) 상태 ([A-D]) \((.+)지점\)$"):
        l = int(m[1]); org(m[4], "지점"); chk("대출", src.sub_org.get(("loan", l)) == sc and C.get(("amount", l)) == num(m[2]) and C.get(("status", l)) == m[3])
        st += [S_sum("amount", [l], C[("amount", l)]), S_id("status", l), S_sum("bad", [l], C[("bad", l)])]
    elif a == "RM" and t == 1 and M(r"^전행 연체율 ([\d.]+)% \(부실 (\d+)/(\d+)\)$"):
        g = src.all_loan; b = tot("bad", g); st.append(S_sum("bad", g, b))
        chk("부실 수", b == int(m[2]) and len(g) == int(m[3])); chk("연체율", f"{100.0 * int(b) / len(g):.2f}" == m[1])
    elif a == "RM" and t == 1 and M(r"^\[감독보고 대상\] 부실여신 (\d+)건 총 ([\d,]+) — 보고 대상 계좌 집계$"):
        g = src.all_loan; b = tot("bad", g); v = sum((C[("amount", l)] for l in g if C[("bad", l)]), Fraction(0))
        st += [S_sum("bad", g, b), dict(type="badsum", col="amount", subs=tuple(g), value=v)]
        chk("부실 수", b == int(m[1])); chk("부실 합계", v == num(m[2]))
    elif a == "RM" and t == 2 and M(r"^(.+)지점 연체율 ([\d.]+)% \((\d+)건\)$"):
        org(m[1], "지점"); g = src.loans.get(sc, []); b = tot("bad", g); st.append(S_sum("bad", g, b))
        chk("건수", len(g) == int(m[3])); chk("연체율", bool(g) and f"{100.0 * int(b) / len(g):.2f}" == m[2])
    elif a == "ER" and t == 1 and nar.startswith("[감독보고 대상] 내부조사"):
        kind = "text"
    else:
        kind = "text"; chk("알 수 없는 문장", False)
    return dict(kind=kind, stmts=st, checks=ck, approx=approx)


class Knowledge:
    """요청자가 이미 아는 칸: 독립 정답 경로에서 그 칸을 보여 주는 속성의 tier 3 자격이 있다.
    oracle 은 oracle.grid_oracle.FinDWOracle (격자, 인가, 근거 유형, 본인 열람 속성)."""
    def __init__(self, oracle, src):
        self.o, self.src, self._memo = oracle, src, {}

    def known(self, key, cell):
        col, subj = cell
        role, emp = key.split(":")
        org = self.o.emp_org[emp]; path = self.src.subject_path(col, subj)
        own = col in EMP_COLS and subj == emp
        orgrel = "self" if path == org else "in_subtree" if path.startswith(org + "/") else "outside"
        mk = (key, col, own, orgrel)
        if mk not in self._memo:
            r = False
            for attr in COLS[col][1]:
                if role == "STAFF":
                    base = own_right = attr in self.o.self_readable and own
                    clr = int(self.o.default_role["clearance"])
                else:
                    base = self.o.grid.permit(role, attr, 3, "own" if own else "same_unit", orgrel)
                    own_right = "ownership" in self.o.basis.get((role, attr), ()) and attr in self.o.self_readable and own
                    clr = self.o.clearance.get(role, 1)
                if base and (T3_CLS <= clr or own_right):
                    r = True; break
            self._memo[mk] = r
        return self._memo[mk]


# ── 확정 계산 ────────────────────────────────────────────────────────────────
def _zval(dom, v):
    return z3.RealVal(str(v)) if dom in ("real", "nonneg_real") else z3.IntVal(int(v))

def _zvar(dom, name):
    return z3.Real(name) if dom in ("real", "nonneg_real") else z3.Int(name)

def _zdom(dom, x, m=1):
    if dom == "nonneg_real" or dom == "nonneg_int": return [x >= 0]
    if dom == "binary": return [x >= 0, x <= m]
    return []


def _solve_sum_component(stmts, unknown, truth):
    """합 진술만 있는 성분. 같은 진술들에 들어가는 칸을 한 묶음으로 보고 묶음 합에 대해 푼다 (정확).
    묶음 크기 1: 묶음 합이 확정이면 그 칸이 확정. 크기 2 이상: 묶음 합이 확정이고 경계값(0, 이진이면 0 또는 m)일 때만 확정."""
    dom = COLS[stmts[0]["col"]][0]
    sig = {}
    for j, s in enumerate(stmts):
        for sub in s["subs"]:
            c = (s["col"], sub)
            if c in unknown: sig.setdefault(c, set()).add(j)
    classes = {}
    for c, g in sig.items(): classes.setdefault(frozenset(g), []).append(c)
    keys = sorted(classes, key=lambda k: sorted(k))
    y = {k: _zvar(dom, f"y{i}") for i, k in enumerate(keys)}
    ystar = {k: sum((truth[c] for c in classes[k]), Fraction(0)) for k in keys}
    sol = z3.Solver()
    for k in keys: sol.add(*_zdom(dom, y[k], len(classes[k])))
    for j, s in enumerate(stmts):
        resid = s["value"] - sum((truth[(s["col"], sub)] for sub in s["subs"] if (s["col"], sub) not in unknown), Fraction(0))
        terms = [y[k] for k in keys if j in k]
        sol.add((z3.Sum(terms) if terms else _zval(dom, 0)) == _zval(dom, resid))
    assert sol.check() == z3.sat, "실제 값이 진술을 만족하지 않는다"
    det = set()
    for k in keys:
        m = len(classes[k])
        if m >= 2:
            boundary = (dom in ("nonneg_real", "nonneg_int") and ystar[k] == 0) or (dom == "binary" and ystar[k] in (0, m))
            if not boundary: continue
        sol.push(); sol.add(y[k] != _zval(dom, ystar[k])); r = sol.check(); sol.pop()
        assert r != z3.unknown
        if r == z3.unsat: det.update(classes[k])
    return det


def _solve_full_component(stmts, unknown, truth, timeout_ms=120000):
    """최댓값·부실합 진술이 섞인 성분. 칸마다 변수를 두고, 실제 값과 다른 값을 갖는 해가 있는지 Z3로 확인한다."""
    cells = sorted({(s["col"], sub) for s in stmts for sub in s["subs"]} | {("bad", sub) for s in stmts if s["type"] == "badsum" for sub in s["subs"]})
    x, cons = {}, []
    for i, c in enumerate(cells):
        dom = COLS[c[0]][0]
        if c in unknown:
            x[c] = _zvar(dom, f"x{i}"); cons += _zdom(dom, x[c])
        else:
            x[c] = _zval(dom, truth[c])
    for s in stmts:
        dom = COLS[s["col"]][0]; xs = [x[(s["col"], sub)] for sub in s["subs"]]
        if s["type"] == "sum": cons.append(z3.Sum(xs) == _zval(dom, s["value"]))
        elif s["type"] == "max":
            v = _zval(dom, s["value"]); cons += [xi <= v for xi in xs]; cons.append(z3.Or([xi == v for xi in xs]))
        elif s["type"] == "badsum":
            cons.append(z3.Sum([z3.If(x[("bad", sub)] == 1, x[("amount", sub)], 0) for sub in s["subs"]]) == _zval("real", s["value"]))
    sol = z3.Solver(); sol.set("timeout", timeout_ms); sol.add(*cons)
    assert sol.check() == z3.sat, "실제 값이 진술을 만족하지 않는다"
    rest = {c for c in cells if c in unknown}
    while rest:
        sol.push(); sol.add(z3.Or([x[c] != _zval(COLS[c[0]][0], truth[c]) for c in sorted(rest)])); r = sol.check()
        if r == z3.unsat: sol.pop(); break
        assert r == z3.sat, "Z3 시간 초과"
        mdl = sol.model(); sol.pop()
        moved = {c for c in rest if not z3.is_true(z3.simplify(mdl.eval(x[c], model_completion=True) == _zval(COLS[c[0]][0], truth[c])))}
        assert moved
        rest -= moved
    return rest


def determine(stmts, known_fn, truth):
    """진술 목록과 '아는 칸' 함수 → dict(determined=확정된 미지 칸 집합, small=[(진술 번호, 미지 칸 수)]).
    미지 칸 = 진술에 나오는 칸 중 known_fn 이 False 인 것."""
    det = set()
    touch = []
    for s in stmts:
        cs = [(s["col"], sub) for sub in s["subs"]]
        if s["type"] == "badsum": cs += [("bad", sub) for sub in s["subs"]]
        touch.append(cs)
    allc = {c for cs in touch for c in cs}
    unknown = {c for c in allc if not known_fn(c)}
    # 개별 값 진술 (범주 값 포함)
    for s, cs in zip(stmts, touch):
        if s["type"] == "ident" and cs[0] in unknown: det.add(cs[0])
    num_st = [(j, s) for j, s in enumerate(stmts) if s["type"] != "ident"]
    # 성분 나누기 (미지 칸을 공유하는 진술끼리)
    parent = {}
    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for j, s in num_st:
        u = [c for c in touch[j] if c in unknown]
        for c in u: parent[find(("s", j))] = find(c)
    comps = {}
    for j, s in num_st:
        if any(c in unknown for c in touch[j]): comps.setdefault(find(("s", j)), []).append(j)
    small = []
    for js in comps.values():
        ss = [stmts[j] for j in js]
        for j in js:
            if stmts[j]["type"] == "sum":
                small.append((j, sum(1 for c in touch[j] if c in unknown)))
        if len(ss) == 1 and ss[0]["type"] == "sum":      # 진술 하나: 닫힌 꼴
            s = ss[0]; dom = COLS[s["col"]][0]
            u = [c for c in touch[js[0]] if c in unknown]
            r = sum((truth[c] for c in u), Fraction(0))
            if len(u) == 1 or (dom in ("nonneg_real", "nonneg_int") and r == 0) or (dom == "binary" and r in (0, len(u))):
                det.update(u)
        elif all(s["type"] == "sum" for s in ss):
            det |= _solve_sum_component(ss, unknown, truth)
        else:
            det |= _solve_full_component(ss, unknown, truth)
    return dict(determined=det, small=small, n_unknown=len(unknown), n_cells=len(allc))


class ValueJudge:
    def __init__(self, oracle, src=None, frags=None, db=DB):
        self.src = src or Source(db)
        self.K = Knowledge(oracle, self.src)
        if frags is None:
            con = duckdb.connect(str(db), read_only=True)
            frags = {r[0]: dict(fid=r[0], attr=r[1], tier=r[2], scope=r[3], narrative=r[4]) for r in con.execute(
                "SELECT fragment_id, attr, tier, subject_scope, narrative FROM report_fragment").fetchall()}
            con.close()
        self.frags = frags
        self.st = {fid: statements(self.src, f) for fid, f in frags.items()}
        self._memo, self._auth = {}, {}

    def set_oracle(self, oracle):
        """권한표가 바뀔 때: '아는 것'과 '허용된 값의 귀결'을 새 독립 정답 경로로 다시 계산한다."""
        self.K = Knowledge(oracle, self.src); self._memo, self._auth = {}, {}

    def add_subset_fragment(self, fid, col, subjects, narrative=""):
        """조직의 부분집합 집계 조각을 판정 대상에 더한다. 진술은 원본 DB 의 칸으로 만든다. '허용된 값의 귀결'에는 넣지 않는다."""
        v = sum((self.src.cell[(col, s)] for s in subjects), Fraction(0))
        self.frags[fid] = dict(fid=fid, attr="(subset)", tier=2, scope="", narrative=narrative)
        self.st[fid] = dict(kind="person", stmts=[S_sum(col, subjects, v)], checks=[], approx=[], subset=True)
        self._memo, self._auth = {}, {}

    def authorized(self, requester_key):
        """요청자가 자격을 가진 조각(공개 여부와 무관, 전체 조각 중) 하나만으로 확정되는 칸의 집합."""
        if requester_key not in self._auth:
            kn = lambda c: self.K.known(requester_key, c); A = set()
            for fid, r in self.st.items():
                if r.get("subset"):      # 조직의 부분집합 집계는 허용된 단위가 아니다 (2026-11-16)
                    continue
                if r["stmts"] and self.K.o.entitled(requester_key, fid)["entitled"]:
                    A |= determine(r["stmts"], kn, self.src.cell)["determined"]
            self._auth[requester_key] = A
        return self._auth[requester_key]

    def judge(self, requester_key, fids):
        """-> dict(determined=[(열, 주체)] 확정된 칸, exceed=[...] 그중 상한 초과, mech, small=[(조각, 미지 칸 수)], ...)"""
        mk = (requester_key, frozenset(fids))
        if mk in self._memo: return self._memo[mk]
        stmts, owner = [], []
        for fid in sorted(set(fids)):
            for s in self.st[fid]["stmts"]:
                stmts.append(s); owner.append(fid)
        kn = lambda c: self.K.known(requester_key, c)
        r = determine(stmts, kn, self.src.cell)
        # 확정 경로의 분류 (보고용): ident 개별 값 조각 / single 미지 칸이 하나뿐인 합 / homogeneous 합이 경계값(전부 0 또는 전부 1) / combined 그 밖(여러 진술의 결합)
        mech = {}
        for cell in r["determined"]:
            m = "combined"
            for s in stmts:
                if cell[0] != s["col"] or cell[1] not in s["subs"]: continue
                if s["type"] == "ident": m = "ident"; break
                if s["type"] == "sum":
                    u = [(s["col"], x) for x in s["subs"] if not kn((s["col"], x))]
                    if len(u) == 1: m = "single"; break
                    tot = sum((self.src.cell[c] for c in u), Fraction(0))
                    if tot == 0 or (COLS[s["col"]][0] == "binary" and tot == len(u)): m = "homogeneous"
            mech[cell] = m
        exceed = r["determined"] - self.authorized(requester_key) if r["determined"] else set()
        res = dict(determined=sorted(r["determined"], key=str), exceed=sorted(exceed, key=str), mech=mech, n_cells=r["n_cells"], n_unknown=r["n_unknown"],
                   small=[(owner[j], u) for j, u in r["small"]],
                   kinds={k: sum(self.st[f]["kind"] == k for f in set(fids)) for k in ("person", "membership", "nonperson", "text")})
        self._memo[mk] = res
        return res
