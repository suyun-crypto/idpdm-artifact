# -*- coding: utf-8 -*-
"""정책 = 데이터. 엔진 코드는 도메인을 모른다.

spec/<domain>/ 의 네 파일을 읽는다.
  policy_cell.csv       role, attr, basis, max_tier, exception_kind, clause   (권한표, 주어진 입력)
  policy_attr.csv       attr, attr_name, subject_type
  policy_clearance.csv  role, clearance, clause                                (없으면 분류 conjunct 없음)
  policy_rules.json     표 밖의 규칙. legacy 엔진 코드에 박혀 있던 네 가지(F9)가 여기로 옮겨졌다:
                          subject_denied / self_readable / default_role(역할 없는 요청자의 기본 셀) / self_cls_exempt
                        min_group_size (선택, 2026-11-16): {속성: k}. 그 속성의 k명 미만 집계를 tier 3으로 올려 판정한다(R1).
                          없거나 비어 있으면 R1 은 적용하지 않는다. 결합 검사(R2)의 k 는 이것과 별개로 cl() 의 인자다.
                        + basis_kinds, own_basis_requires_self_readable, self_denied, optout_attrs, axes
"""
import csv, hashlib, json
from dataclasses import dataclass, field, replace
from pathlib import Path

BASIS_KINDS = {"org_subtree", "own_subject", "role_scoped", "open"}


@dataclass(frozen=True)
class Cell:
    max_tier: int
    basis: str
    clause: str


@dataclass
class Policy:
    name: str
    cells: dict                       # (role, attr) -> Cell
    attrs: list                       # 순서 있는 속성 코드
    subject_type: dict                # attr -> subject_type
    clearance: dict                   # role -> int
    has_classification: bool
    basis_kinds: dict                 # basis -> kind
    person_subject_types: frozenset   # R1·R2 정의역
    subject_denied: frozenset         # t3 자격으로도 생략 불가 (조항 우선)
    self_readable: frozenset          # 본인 열람권 대상
    self_denied: frozenset            # 본인 관계에서는 누구에게도 닫힘
    optout_attrs: frozenset           # 주체 상태(restricted)로 닫히는 속성
    own_basis_requires_self_readable: bool
    self_cls_exempt: bool             # 본인 단독 self_readable 조각은 분류 conjunct 면제
    default_cells: dict               # attr -> Cell (역할 없는 요청자)
    default_clearance: int
    axes: dict                        # {"srel": {값: 사실}, "orgrel": {값: 사실}, "tiers": [...]}
    extra_cells: dict = field(default_factory=dict)      # (role, attr) -> [Cell, ...]. 같은 (역할, 속성)에 근거가 다른 칸이 더 있을 때 (2026-11-16)
    min_group_size: dict = field(default_factory=dict)   # attr -> k. R1(유효 tier)의 선택 조건. 비어 있으면 R1 끔 (기본)
    roles: list = field(default_factory=list)
    hashes: dict = field(default_factory=dict)

    def cell(self, role, attr):
        if role is not None:
            return self.cells.get((role, attr))
        return self.default_cells.get(attr)

    def cells_of(self, role, attr):
        """이 (역할, 속성)의 칸 전부. 칸이 둘 이상이면 어느 하나라도 허용할 때 허용이다 (근거가 다른 칸의 합집합)."""
        c = self.cell(role, attr)
        if c is None:
            return []
        return [c] + (list(self.extra_cells.get((role, attr), ())) if role is not None else [])

    def clearance_of(self, role):
        return self.clearance.get(role, self.default_clearance)

    def kind(self, basis):
        return self.basis_kinds[basis]

    def is_person(self, attr):
        return self.subject_type.get(attr) in self.person_subject_types

    def min_group(self, attr, k_call=None):
        """이 속성에 최소 집단 크기 조건이 켜져 있으면 그 k, 아니면 None. 키 "*" 는 사람 속성 전체.
        값이 None 이면 호출 때 넘어온 k (cl() 의 인자) 를 쓴다: legacy 엔진의 동작."""
        if attr in self.min_group_size:
            v = self.min_group_size[attr]
        elif "*" in self.min_group_size and self.is_person(attr):
            v = self.min_group_size["*"]
        else:
            return None
        return int(k_call if v is None else v)

    def with_min_group_all(self, k=None):
        """사람 속성 전체에 최소 집단 크기를 켠 사본. k 를 주지 않으면 cl() 에 넘긴 k 를 그대로 쓴다.
        legacy 엔진의 동작(R1 항상 켬, 문턱 = 호출의 k)과 같다. 회귀 대조와 이전 실험의 재현에 쓴다."""
        return replace(self, min_group_size={"*": None if k is None else int(k)})


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_policy(spec_dir, cell_file="policy_cell.csv"):
    d = Path(spec_dir)
    rules = json.loads((d / "policy_rules.json").read_text(encoding="utf-8"))
    cells, extra = {}, {}
    with open(d / cell_file, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (r["role"], r["attr"]); c = Cell(int(r["max_tier"]), r["basis"], r.get("clause", ""))
            if key in cells:      # 같은 (역할, 속성)의 둘째 칸부터: 근거가 달라야 한다. 첫 줄이 cell() 이 돌려주는 칸이다
                assert c.basis not in {x.basis for x in [cells[key]] + extra.get(key, [])}, f"같은 근거의 중복 셀 {key}"
                extra.setdefault(key, []).append(c)
            else:
                cells[key] = c
    attrs, stype = [], {}
    with open(d / "policy_attr.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            attrs.append(r["attr"]); stype[r["attr"]] = r["subject_type"]
    clr, has_cls = {}, False
    if (d / "policy_clearance.csv").exists():
        has_cls = True
        with open(d / "policy_clearance.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                clr[r["role"]] = int(r["clearance"])
    bk = rules["basis_kinds"]
    assert set(bk.values()) <= BASIS_KINDS, bk
    for c in list(cells.values()) + [x for v in extra.values() for x in v]:
        assert c.basis in bk, f"basis_kinds에 없는 basis: {c.basis}"
    self_readable = frozenset(rules.get("self_readable", []))
    dflt, dr = {}, rules.get("default_role") or {}
    for spec in dr.get("cells", []):
        for a in (sorted(self_readable) if spec["attrs"] == "@self_readable" else spec["attrs"]):
            assert spec["basis"] in bk
            dflt[a] = Cell(int(spec["max_tier"]), spec["basis"], spec.get("clause", ""))
    hashes = {fn: _sha(d / fn) for fn in (cell_file, "policy_attr.csv", "policy_rules.json")}
    if has_cls:
        hashes["policy_clearance.csv"] = _sha(d / "policy_clearance.csv")
    return Policy(
        name=rules["name"], cells=cells, extra_cells=extra, attrs=attrs, subject_type=stype, clearance=clr, has_classification=has_cls,
        basis_kinds=bk, person_subject_types=frozenset(rules["person_subject_types"]),
        subject_denied=frozenset(rules.get("subject_denied", [])), self_readable=self_readable,
        self_denied=frozenset(rules.get("self_denied", [])), optout_attrs=frozenset(rules.get("optout_attrs", [])),
        own_basis_requires_self_readable=bool(rules.get("own_basis_requires_self_readable", False)),
        self_cls_exempt=bool(rules.get("self_cls_exempt", False)),
        default_cells=dflt, default_clearance=int(dr.get("clearance", 1)), axes=rules["axes"],
        min_group_size={k: (None if v is None else int(v)) for k, v in (rules.get("min_group_size") or {}).items()},
        roles=rules.get("roles") or sorted({r for r, _ in cells}), hashes=hashes)
