# -*- coding: utf-8 -*-
"""대상 지정: 문장의 지점·부서·사람 이름을 조직 노드나 주체 ID에 연결한다. 사전 대조만 쓴다 (LLM 없음, 결정론).

1) 파서의 subject_hint 를 조직 이름·직원 이름·ID 패턴과 정확 일치로 대조한다.
2) 문장에서 가장 긴 이름부터 찾는다 (이름이 다른 이름에 포함되는 경우가 있어 최장 일치).
3) 힌트가 잡히고 문장 대조와 어긋나지 않으면 힌트를 쓴다. 힌트가 안 잡히면 문장에서 하나만 잡힐 때 그것을 쓴다.
4) 힌트도 없고 문장에도 이름이 없으면 전행(root).
5) 힌트와 문장이 서로 다른 대상을 가리키거나, 힌트가 있는데 아무것도 못 잡거나, 문장에서 둘 이상 잡히면 unresolved → 하네스가 되묻기(거부)로 처리.

대상 지정은 후보를 고를 뿐 권한을 주지 않는다. 본인 여부·조직 관계는 엔진이 조각의 주체와 요청자 ID로 계산한다.
"""
import re
from dataclasses import dataclass

ID_PAT = re.compile(r"(client#\d+|loan#\d+|E\d{4}|E_[A-Z_]+)")


@dataclass(frozen=True)
class Target:
    kind: str            # org | subject | root | unresolved
    value: str | None    # org_path 또는 주체 토큰
    source: str          # hint | scan | none
    detail: str = ""


class Grounder:
    def __init__(self, orgs, employees, root_path, subject_tokens=()):
        """orgs: [(name, path)], employees: [(emp_id, name)], subject_tokens: 조각에 나타나는 주체 토큰 집합"""
        self.org = dict(orgs); self.emp_by_name = {n: i for i, n in employees}; self.emp_ids = {i for i, _ in employees}
        self.tokens = set(subject_tokens) | self.emp_ids
        self.root = root_path
        self.names = sorted(list(self.org) + list(self.emp_by_name), key=len, reverse=True)

    def _entity(self, s):
        if s in self.org:
            return ("org", self.org[s])
        if s in self.emp_by_name:
            return ("subject", self.emp_by_name[s])
        if s in self.tokens:
            return ("subject", s)
        return None

    def scan(self, text):
        found, t = [], text
        for n in self.names:
            if n in t:
                found.append(self._entity(n)); t = t.replace(n, " ")
        for m in ID_PAT.findall(t):
            if m in self.tokens:
                found.append(("subject", m))
        return list(dict.fromkeys(found))

    def ground(self, hint, text):
        h = self._entity(hint.strip()) if isinstance(hint, str) and hint.strip() else None
        s = self.scan(text)
        if h is not None:
            if s and h not in s:
                return Target("unresolved", None, "hint", f"conflict: hint={h} scan={s}")
            return Target(h[0], h[1], "hint", "" if len(s) <= 1 else f"extra mentions: {s}")
        if len(s) == 1:
            return Target(s[0][0], s[0][1], "scan", "hint unresolved" if hint else "no hint")
        if len(s) > 1:
            return Target("unresolved", None, "scan", f"multiple: {s}")
        if hint:
            return Target("unresolved", None, "none", f"hint not found: {hint!r}")
        return Target("root", self.root, "none", "no named target")
