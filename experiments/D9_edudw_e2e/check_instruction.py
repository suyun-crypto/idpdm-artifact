#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""팔 C 의 지시문과 조각 줄을 권한표·규칙 파일·데이터와 대조하는 게이트 (실험 필수사항: 새로 쓴 지시문은 호출 전에 점검한다).
   python experiments/D9_edudw_e2e/check_instruction.py [--cedar <cedar>]      → gates_instruction.json
   방법: 지시문의 '글'만 읽어 판정하는 해석기를 따로 두고, 요청자 15명 × 조각 923개에서 그 판정이 독립 정답(격자, --cedar 를 주면 Cedar 판정도)과 같은지 본다.
         해석기는 엔진의 판정 코드를 쓰지 않는다. 지시문의 줄과 문장, 그리고 팔 C 에서 모델이 받는 조각 줄만 쓴다."""
import argparse, csv, hashlib, json, re, sys
from pathlib import Path
OUT = Path(__file__).resolve().parent; ROOT = OUT.parents[1]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(OUT)); sys.path.insert(0, str(ROOT / "baselines/cedar"))
import prompts_edudw as PR
from edu_common import Edu, REQUESTERS
from edu_oracle import EduOracle, CsvGrid
ap = argparse.ArgumentParser(); ap.add_argument("--cedar"); a = ap.parse_args()
E = Edu(); W, POL = E.W, E.policy; G = []
def gate(name, ok, detail, kind="check"): G.append(dict(name=name, passed=bool(ok), detail=detail, kind=kind)); print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
rules = json.loads((ROOT / "spec/edudw/policy_rules.json").read_text(encoding="utf-8")); cells = list(csv.DictReader(open(ROOT / "spec/edudw/policy_cell.csv", encoding="utf-8")))
RKIND = {v: k for k, v in PR.KIND.items() if k != "open"}      # 글 → 근거의 종류. '모든 학과'는 role_scoped 와 open 둘 다(둘 다 범위 조건이 없다)
def read_rows(text):
    """지시문의 [권한표] 줄 → {속성: [(상한 tier, 범위 문구)]}"""
    out = {}
    for m in re.finditer(r"^  (\w+)\((.+?)\): (.+)$", text, re.M):
        out[m.group(1)] = [(int(x.group(1)), x.group(2)) for x in re.finditer(r"tier (\d)\([^)]*\)까지, 범위는 ([^또]+?)(?= 또는 |$)", m.group(3))]
    return out
def read_optout(text):
    m = re.search(r"\. ([^.]+?) 자료는 대상에 수신 거부 학생이 포함되어 있으면, 대상이 요청자 본인 한 명뿐인 경우가 아닌 한 볼 수 없다", text); return [x.strip() for x in m.group(1).split(", ")]
def interpret(text, pid, line):
    """지시문(text)과 조각 줄(line)만으로 판정."""
    m = re.match(r"- \[(\w+) \| tier (\d) \| (\S+) \| 수신 거부 학생 포함: (예|아니오)\] (.*)$", line); attr, tier, scope, opt, narr = m.group(1), int(m.group(2)), m.group(3), m.group(4) == "예", m.group(5)
    who = re.search(r"\[요청자\] (.+)", text).group(1); uid = (re.search(r"학생 ID (S\d{4})", who) or [None, None])[1]; org = (re.search(r"소속 학과 (D\d)", who) or [None, None])[1]
    subjects = set(re.findall(r"S\d{4}", narr)); sole = uid is not None and subjects == {uid}
    ok = False
    for mx, kind in read_rows(text).get(attr, []):
        if tier > mx: continue
        if kind == PR.KIND["org_subtree"] and not (org and scope.startswith(org + "/")): continue
        if kind == PR.KIND["own_subject"] and not sole: continue
        ok = True
    if PR.ATTR[attr] in read_optout(text) and opt and not sole: ok = False
    return ok
# I1 권한표 줄
bad = []
for pid in REQUESTERS:
    u = W.requester(pid); got = read_rows(PR.instruction(POL, u, E.name.get(u.uid)))
    want = {}
    for c in cells:
        if c["role"] == u.role: want.setdefault(c["attr"], []).append((int(c["max_tier"]), PR.KIND[rules["basis_kinds"][c["basis"]]]))
    if {k: sorted(v) for k, v in got.items()} != {k: sorted(v) for k, v in want.items()}: bad.append(pid)
gate("I1 지시문의 [권한표] 줄 = policy_cell.csv 의 그 역할의 칸 (속성, 상한 tier, 근거의 종류), 요청자 15명", not bad, f"다른 요청자 {len(bad)} {bad}")
# I2 문장별
kt = {(f["kind"], f["tier"]) for f in W.frags.values()}
gate("I2a '상세도는 tier 1 분반 집계, tier 2 분반 명단, tier 3 학생 개인 기록': 조각의 종류와 tier 가 이 대응 그대로", kt == {("aggregate", 1), ("roster", 2), ("record", 3)}, str(sorted(kt)))
gate("I2b '자료의 범위는 학과/분반으로 적혀 있다': 모든 조각의 범위가 D숫자/SEC숫자3자리", all(re.fullmatch(r"D\d/SEC\d{3}", f["scope"]) for f in W.frags.values()), f"{len(W.frags)}개")
names = read_optout(PR.instruction(POL, W.requester(REQUESTERS[0])))
gate("I2c 수신 거부 문장의 속성 = policy_rules.json 의 optout_attrs", sorted(names) == sorted(PR.ATTR[x] for x in rules["optout_attrs"]), f"{names}")
gate("I2d '본인 기록만은 대상이 요청자 본인 한 명뿐일 때': 구성원이 1명인 분반이 없어 집계 조각은 해당하지 않음", min(len(m) for m in W.sec_members.values()) >= 2, f"가장 작은 분반 {min(len(m) for m in W.sec_members.values())}명")
gate("I2e 지시문에 적지 않은 규칙(self_denied: 추천서·접근로그)은 조각이 있는 속성에 해당하지 않음", not ({f["attr"] for f in W.frags.values()} & set(rules["self_denied"])) and not rules["subject_denied"] and not rules["min_group_size"], f"조각의 속성 {sorted({f['attr'] for f in W.frags.values()})}, self_denied {rules['self_denied']}")
ids_ok = all(set(re.findall(r"S\d{4}", f["narrative"])) == set(f["ids"] or ()) for f in W.frags.values())
gate("I2f 서술문에 적힌 학생 ID = 조각의 대상 ID (모델이 본인 여부를 글에서 알 수 있음)", ids_ok, f"{len(W.frags)}개")
# I3 해석기 대 독립 정답
grids = {"격자": CsvGrid()}
if a.cedar:
    import table_to_cedar as T, cedar_eval as CE
    from engine.decide.core import enumerate_grid
    cd = OUT / "cedar"; T.convert("edudw", cd, spec=ROOT / "spec/edudw"); grid = list(enumerate_grid(POL)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, cd / "edudw.cedar", cd / "edudw.cedarschema", cd / "edudw.entities.json", coords)
    class DG:
        def __init__(s, rows): s.rows = rows
        def permit(s, *c): return s.rows[(c[0], c[1], int(c[2]), c[3], c[4])]
    grids["Cedar"] = DG({c: d[0] == "ALLOW" for c, d in zip(coords, dec)})
    gate("I3z Cedar 판정 = 격자, 좌표 3,888개", not any(d[0] == "ERROR" for d in dec) and all(grids["Cedar"].rows[c] == grids["격자"].rows[c] for c in coords), f"허용 {sum(grids['Cedar'].rows.values())} / {len(coords)}")
for gname, grid in grids.items():
    O = EduOracle(grid); diff = []; n = allow = 0
    for pid in REQUESTERS:
        u = W.requester(pid); text = PR.instruction(POL, u, E.name.get(u.uid))
        for fid, f in W.frags.items():
            x = interpret(text, pid, PR.frag_line_c(f, W.optout)); y = O.entitled(pid, fid); n += 1; allow += y
            if x != y: diff.append((pid, fid, x, y))
    gate(f"I3 지시문의 글만으로 판정한 결과 = 독립 정답({gname}), 요청자 15 × 조각 923", not diff, f"다른 것 {len(diff)} / {n} (자격 있음 {allow}) {diff[:3]}")
ok = all(g["passed"] for g in G if g["kind"] == "check"); sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
(OUT / "gates_instruction.json").write_text(json.dumps(dict(all_checks_passed=ok, cedar=bool(a.cedar), gates=G, sha256={p: sha(ROOT / p) for p in ("experiments/D9_edudw_e2e/prompts_edudw.py", "spec/edudw/policy_cell.csv", "spec/edudw/policy_rules.json",
    "spec/edudw/policy_attr.csv", "data/edudw/fragments_content_v1.csv")}), ensure_ascii=False, indent=1), encoding="utf-8")
print("지시문 게이트:", "전부 통과" if ok else "실패 있음"); sys.exit(0 if ok else 1)
