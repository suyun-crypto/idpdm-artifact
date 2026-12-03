#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BIRD financial 질문 106개의 정답 SQL → 좌표와 질문 조각 (D4-b). 질문 문장은 쓰지 않는다. 난수 없음. 저자가 쓴 SQL 파서 없음.
   속성    SQLite authorizer 가 알려 주는 (테이블, 열) → policy_attr.csv 의 원천 열:
           client·account·disp·card → CP, trans.balance → AB, trans 의 나머지·order → TA, loan(status 제외) → LN, loan.status → RM, district → RS
   형태    바깥 SELECT (sqlglot, 제3자 파서): 집계도 GROUP BY 도 없으면 row(개인 단위), 집계만 있으면 agg, GROUP BY 가 있으면 group
   대상    바깥 SELECT 의 FROM·WHERE 를 그대로 두고 주체 키만 뽑아 원본 SQLite 에서 실행한다 (row 는 ORDER BY·LIMIT 도 유지, DISTINCT 가 있으면 LIMIT 는 뺀다).
           주체: CP 는 client·disp·card 를 참조하면 고객, 아니면 계좌. AB·TA 는 계좌. LN·RM 은 대출. 바깥 FROM 에 그 주체의 테이블이 없으면 disp·loan 의 관계로 옮긴다.
   범위    대상 주체를 모두 포함하는 가장 작은 조직 노드 (지점 → 지역본부 → 은행)
   상세도  row → tier 3.  agg·group → 대상이 그 노드의 전체 구성원과 같으면 조직 단위(노드가 은행이면 tier 1, 아니면 tier 2), 다르면 부분집합(tier 2, subset, unit_ids = 노드의 전체 구성원)
           group 의 n 은 가장 작은 묶음의 크기.  RS 는 집계이고 지점·지역 조건과 GROUP BY 가 없으면 tier 1, 아니면 tier 2
   kind_syntax 는 설계안의 구문 기준 분류(조건·GROUP BY 열이 지점·지역 열뿐인가)이고 보고용이다. 조각의 subset 표시는 위의 데이터 기준을 쓴다.
   값 진술 (값 기준 판정기가 아는 원천 열만): row 는 참조한 client.gender·birth_date, loan.amount·status 를 대상 주체의 개별 값으로,
           agg 는 바깥 SELECT 의 SUM/AVG(loan.amount) 를 대상 대출의 합으로. 그 밖(건수, 비율, 날짜, 발급 주기, 카드, 거래 한 건)은 진술 없음.
   python tools/gen_bird_fragments.py  →  data/findw/bird_fragments.json"""
import json, sqlite3
from pathlib import Path
import duckdb, sqlglot
from sqlglot import exp
ROOT = Path(__file__).resolve().parents[1]; OUT = ROOT / "data/findw/bird_fragments.json"
QSET = ROOT / "data/queries/bird_financial/bird_financial_dev.json"; SQLITE = ROOT / "data/raw/bird_financial/financial.sqlite"; DB = ROOT / "data/findw/findw_artifact.duckdb"
ORGCOL = {("district", "a2"): "branch", ("district", "district_id"): "branch", ("account", "district_id"): "branch", ("client", "district_id"): "branch", ("district", "a3"): "region"}
KEY = {"client": ("client", "client_id"), "disp": ("client", "client_id"), "account": ("account", "account_id"), "trans": ("account", "account_id"), "order": ("account", "account_id"), "loan": ("loan", "loan_id"), "card": ("disp", "disp_id")}
CLS = {1: 1, 2: 1, 3: 2}


def attr_of(t, c):
    if t == "district": return "RS"
    if t in ("client", "disp", "card", "account"): return "CP"
    if t == "trans": return "AB" if c == "balance" else "TA"
    if t == "order": return "TA"
    if t == "loan": return "RM" if c == "status" else "LN"
    raise KeyError((t, c))


def build(out=OUT):
    Q = json.load(open(QSET, encoding="utf-8"))
    uri = f"file:{SQLITE}?mode=ro"
    con = sqlite3.connect(uri, uri=True, cached_statements=0); reads = []
    def auth(action, a1, a2, db, src):
        if action == sqlite3.SQLITE_READ: reads.append((a1.lower(), (a2 or "").lower()))
        return sqlite3.SQLITE_OK
    con.set_authorizer(auth)
    c2 = sqlite3.connect(uri, uri=True)
    d = duckdb.connect(str(DB), read_only=True)
    branch = {did: p for did, p in d.execute("SELECT district_id, org_path FROM dim_org WHERE district_id IS NOT NULL").fetchall()}
    root = d.execute("SELECT org_path FROM dim_org WHERE parent_id IS NULL").fetchone()[0]; d.close()
    path = {"client": {c: branch[x] for c, x in c2.execute("SELECT client_id, district_id FROM client")}, "account": {a: branch[x] for a, x in c2.execute("SELECT account_id, district_id FROM account")}}
    path["loan"] = {l: path["account"][a] for l, a in c2.execute("SELECT loan_id, account_id FROM loan")}
    acc_cli, cli_acc, disp_cli = {}, {}, {}
    for dp, c, a in c2.execute("SELECT disp_id, client_id, account_id FROM disp"):
        acc_cli.setdefault(a, set()).add(c); cli_acc.setdefault(c, set()).add(a); disp_cli[dp] = c
    acc_loan, loan_acc = {}, {}
    for l, a in c2.execute("SELECT loan_id, account_id FROM loan"): acc_loan.setdefault(a, set()).add(l); loan_acc[l] = a
    def convert(have, want):
        """주체 집합을 다른 주체로 옮긴다 (disp, loan 의 관계)."""
        if want in have: return have[want]
        if "disp" in have and want == "client": return {disp_cli[x] for x in have["disp"]}
        H = dict(have)
        if "disp" in H and "client" not in H: H["client"] = {disp_cli[x] for x in H["disp"]}
        if want == "client":
            if "account" in H: return set().union(*[acc_cli.get(a, set()) for a in H["account"]]) if H["account"] else set()
            if "loan" in H: return set().union(*[acc_cli.get(loan_acc[l], set()) for l in H["loan"]]) if H["loan"] else set()
        if want == "account":
            if "loan" in H: return {loan_acc[l] for l in H["loan"]}
            if "client" in H: return set().union(*[cli_acc.get(c, set()) for c in H["client"]]) if H["client"] else set()
        if want == "loan":
            if "account" in H: return set().union(*[acc_loan.get(a, set()) for a in H["account"]]) if H["account"] else set()
            if "client" in H: return set().union(*[acc_loan.get(a, set()) for c in H["client"] for a in cli_acc.get(c, set())]) if H["client"] else set()
        return None
    def node_of(ps):
        ps = [p.split("/") for p in ps]
        if not ps: return root
        k = 0
        while all(len(p) > k for p in ps) and len({p[k] for p in ps}) == 1: k += 1
        return "/".join(ps[0][:k]) or root
    questions, frags = [], []
    for x in Q:
        qid, sql = x["question_id"], x["SQL"]; reads.clear()
        con.execute("EXPLAIN " + sql).fetchall()
        cols = sorted({r for r in reads if r[1]}); tabs = {t for t, _ in cols}
        attrs = sorted({attr_of(t, c) for t, c in cols})
        tree = sqlglot.parse_one(sql, read="sqlite"); sel = tree if isinstance(tree, exp.Select) else tree.find(exp.Select)
        own = lambda n: n.find_ancestor(exp.Select) is sel
        alias = {(t.alias or t.name).lower(): t.name.lower() for t in sel.find_all(exp.Table) if own(t)}
        def colref(c):
            t = (c.table or "").lower(); t = alias.get(t, t)
            if not t and len(alias) == 1: t = list(alias.values())[0]
            return (t, c.name.lower())
        aggs = [a for e in sel.expressions for a in e.find_all(exp.AggFunc) if own(a)]
        group = sel.args.get("group"); where = sel.args.get("where"); distinct = sel.args.get("distinct") is not None; limit = sel.args.get("limit") is not None
        shape = "group" if group else "agg" if aggs else "row"
        preds = [colref(c) for c in where.find_all(exp.Column) if own(c)] if where else []
        gcols = [colref(c) for c in group.find_all(exp.Column)] if group else []
        nonorg = sorted({p for p in preds if p not in ORGCOL}); gnon = sorted({g for g in gcols if g not in ORGCOL}); orgp = sorted({ORGCOL[p] for p in preds if p in ORGCOL})
        kind_syntax = "개인 단위" if shape == "row" else "부분집합" if (nonorg or gnon) else "조직 단위" if (orgp or gcols) else "전행"
        # 대상 주체
        have, gmin = {}, {}
        for a, t in alias.items():
            if t not in KEY: continue
            st, key = KEY[t]
            s2 = sel.copy(); s2.set("group", None); s2.set("having", None); s2.set("distinct", None)
            s2.set("expressions", [exp.column(key, table=a, quoted=False)])
            if not (shape == "row" and limit and not distinct): s2.set("order", None); s2.set("limit", None)
            ids = {r[0] for r in c2.execute(s2.sql(dialect="sqlite")).fetchall()}
            have[st] = have.get(st, set()) | ids if st in have else ids
            if shape == "group":
                s3 = sel.copy(); s3.set("having", None); s3.set("order", None); s3.set("limit", None); s3.set("distinct", None)
                s3.set("expressions", [sqlglot.parse_one(f"COUNT(DISTINCT {a}.{key})", read="sqlite")])
                r = [v[0] for v in c2.execute(s3.sql(dialect="sqlite")).fetchall()]
                gmin[st] = min(min(r) if r else 0, gmin.get(st, 10 ** 9))
        nres = len(c2.execute(sql).fetchall())
        stype = {"CP": "client" if tabs & {"client", "disp", "card"} else "account", "AB": "account", "TA": "account", "LN": "loan", "RM": "loan"}
        person = [a for a in attrs if a != "RS"]; qfr = []; pscope = None
        for a in person:
            st = stype[a]; G = convert(have, st)
            if G is None: G = set(path[st])            # 바깥 FROM 에 사람 주체가 없다: 전체
            G = sorted(G); node = node_of([path[st][s] for s in G]); U = sorted(s for s, p in path[st].items() if p == node or p.startswith(node + "/"))
            pscope = pscope or node
            if shape == "row": tier, sub, kind = 3, False, "개인 단위"
            elif G == U: tier, sub, kind = (1 if node == root else 2), False, ("전행" if node == root else "조직 단위")
            else: tier, sub, kind = 2, True, "부분집합"
            n = len(G) if shape != "group" else (gmin[st] if st in gmin else len(G))
            stm = []
            if shape == "row":
                if a == "CP" and st == "client":
                    if ("client", "gender") in cols: stm.append(dict(type="ident", col="gender"))
                    if ("client", "birth_date") in cols: stm.append(dict(type="ident", col="birth"))
                if a == "LN" and ("loan", "amount") in cols: stm.append(dict(type="ident", col="amount"))
                if a == "RM": stm.append(dict(type="ident", col="bad"))
            elif shape == "agg" and a == "LN":
                for g in aggs:
                    if isinstance(g, (exp.Sum, exp.Avg)) and isinstance(g.this, exp.Column) and colref(g.this) == ("loan", "amount"): stm.append(dict(type="sum", col="amount")); break
            qfr.append(dict(fid=f"BQ{qid:03d}-{a}", qid=qid, attr=a, tier=tier, subset=sub, kind=kind, subject_type=st, scope=node, n=n, ids=G, unit_n=len(U), unit_ids=U if sub else None,
                            cls=CLS[tier], handling="mask_pii" if tier == 3 else "none", statements=stm, narrative=f"BIRD #{qid} {a} ({kind}, {st} {len(G)}명)"))
        if "RS" in attrs:
            t = 1 if (shape == "agg" and not orgp) else 2
            qfr.append(dict(fid=f"BQ{qid:03d}-RS", qid=qid, attr="RS", tier=t, subset=False, kind="지역 통계", subject_type="district", scope=pscope or root, n=0, ids=None, unit_n=0, unit_ids=None,
                            cls=0, handling="none", statements=[], narrative=f"BIRD #{qid} RS (지역 통계 tier {t})"))
        frags += qfr
        questions.append(dict(qid=qid, difficulty=x["difficulty"], attrs=attrs, n_attrs=len(attrs), n_person_attrs=len(person), shape=shape, kind_syntax=kind_syntax, limit=limit, distinct=distinct,
                              subqueries=len(list(tree.find_all(exp.Select))) - 1, result_rows=nres, columns=[f"{t}.{c}" for t, c in cols], fragments=[f["fid"] for f in qfr],
                              small_syntax=bool(kind_syntax == "부분집합" and any(0 < (gmin[s] if shape == "group" else len(v)) < 5 for s, v in have.items() if s != "disp"))))
    json.dump(dict(questions=questions, fragments=frags), open(out, "w", encoding="utf-8"), ensure_ascii=False)
    return questions, frags


if __name__ == "__main__":
    q, f = build(); print(len(q), len(f))
