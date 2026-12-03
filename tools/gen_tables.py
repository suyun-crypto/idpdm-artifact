#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C10: 무작위 권한표 생성기와 칸 섭동 도구. FinDW의 틀(역할 14 × 속성 12, 근거 유형 4, tier 1~3) 위에서 만든다. 결정론(시드).
   종류
     author     저자 표 그대로 (대조군)
     random     칸마다 독립으로 존재(밀도 d), 근거 유형 균등, 상한 균등. rules=True 이면 표 밖 규칙(본인 열람권 대상, 본인에게도 닫는 속성)도 무작위
     perturb    저자 표에서 칸 m개를 바꿈: 상한 내림/올림, 삭제, 추가, 근거 변경
     linear     역할 14개를 4단계에 배정. 1단계는 칸 없음, 2·3·4단계는 모든 속성에서 tier 1·2·3. 근거는 하나로 통일
   make_table(...) 은 spec 폴더(권한표, 속성표, 인가표, 표 밖 규칙)를 쓴다."""
import csv, itertools, json, random, shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; BASE = ROOT / "spec/findw"
HDR = ["role", "attr", "basis", "max_tier", "exception_kind", "clause"]


def _base():
    cells = list(csv.DictReader(open(BASE / "policy_cell.csv", encoding="utf-8")))
    rules = json.loads((BASE / "policy_rules.json").read_text(encoding="utf-8"))
    attrs = list(csv.DictReader(open(BASE / "policy_attr.csv", encoding="utf-8")))
    roles = sorted({c["role"] for c in cells})
    return cells, rules, attrs, roles


def make_table(out, kind, seed, density=None, m=None, rules_random=False, linear_basis=None):
    cells, rules, attrs, roles = _base(); rng = random.Random(seed)
    A = [a["attr"] for a in attrs]; bases = sorted(rules["basis_kinds"]); note = {}
    rules = json.loads(json.dumps(rules)); rules["roles"] = roles
    if kind == "author":
        new = [dict(c) for c in cells]
    elif kind == "random":
        new = [dict(role=r, attr=a, basis=rng.choice(bases), max_tier=str(rng.choice([1, 2, 3])), exception_kind="", clause="RANDOM")
               for r in roles for a in A if rng.random() < density]
        if rules_random:
            emp = [a["attr"] for a in attrs if a["subject_type"] == "직원"]; person = [a["attr"] for a in attrs if a["subject_type"] in rules["person_subject_types"]]
            denied = sorted(rng.sample(person, rng.choice([0, 1, 2])))
            cand = [a for a in emp if a not in denied]
            readable = sorted(rng.sample(cand, rng.randint(1, len(cand)))) if cand else []
            rules["subject_denied"], rules["self_readable"] = denied, readable
            note = dict(subject_denied=denied, self_readable=readable)
    elif kind == "perturb":
        new = [dict(c) for c in cells]; have = {(c["role"], c["attr"]) for c in new}; ops = []
        for _ in range(m):
            op = rng.choice(["tier_down", "tier_up", "drop", "add", "basis"])
            if op == "add":
                absent = sorted(set(itertools.product(roles, A)) - {(c["role"], c["attr"]) for c in new})
                r, a = rng.choice(absent); new.append(dict(role=r, attr=a, basis=rng.choice(bases), max_tier=str(rng.choice([1, 2, 3])), exception_kind="", clause="PERTURB"))
            else:
                pool = [c for c in new if (op != "tier_down" or int(c["max_tier"]) > 1) and (op != "tier_up" or int(c["max_tier"]) < 3)]
                c = rng.choice(pool)
                if op == "drop": new.remove(c)
                elif op == "basis": c["basis"] = rng.choice([b for b in bases if b != c["basis"]])
                else: c["max_tier"] = str(int(c["max_tier"]) + (1 if op == "tier_up" else -1))
            ops.append(op)
        note = dict(ops=ops)
    elif kind == "linear":
        order = roles[:]; rng.shuffle(order); level = {r: 1 + i * 4 // len(order) for i, r in enumerate(order)}
        new = [dict(role=r, attr=a, basis=linear_basis, max_tier=str(level[r] - 1), exception_kind="", clause=f"LINEAR-L{level[r]}")
               for r in roles for a in A if level[r] >= 2]
        note = dict(level=level, basis=linear_basis)
    else:
        raise ValueError(kind)
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    with open(out / "policy_cell.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HDR, lineterminator="\n"); w.writeheader(); w.writerows(sorted(new, key=lambda c: (c["role"], c["attr"])))
    for fn in ("policy_attr.csv", "policy_clearance.csv"):
        shutil.copyfile(BASE / fn, out / fn)
    (out / "policy_rules.json").write_text(json.dumps(rules, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return dict(kind=kind, seed=seed, density=density, m=m, rules_random=rules_random, cells=len(new), **note)


def plan(seed0=20261115):
    """D12의 표 39개: 저자 표 1 + 무작위 21 + 섭동 15 + 선형 2. 시드 = seed0 + 표 번호."""
    P = [("T00_author", dict(kind="author"))]
    i = 1
    for d in (0.25, 0.5, 0.75):
        for j in range(7):
            P.append((f"T{i:02d}_random_d{int(d*100)}" + ("_rules" if j >= 5 else ""), dict(kind="random", density=d, rules_random=j >= 5))); i += 1
    for m in (1, 5, 20):
        for j in range(5):
            P.append((f"T{i:02d}_perturb_m{m}", dict(kind="perturb", m=m))); i += 1
    for b in ("functional", "hierarchy"):
        P.append((f"T{i:02d}_linear_{b}", dict(kind="linear", linear_basis=b))); i += 1
    return [(name, dict(seed=seed0 + n, **kw)) for n, (name, kw) in enumerate(P)]
