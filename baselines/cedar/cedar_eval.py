# -*- coding: utf-8 -*-
"""Cedar CLI 호출 도우미: 좌표 목록을 Cedar 판정기에 넣어 ALLOW/DENY 를 받는다. 판정 로직 없음."""
import json, re, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def authorize(cedar, policies, schema, entities, coords, workers=4):
    """coords: [(role, attr, t_req, srel, orgrel)] -> [(decision, policy ids)] (같은 순서)"""
    tmp = Path(tempfile.mkdtemp(prefix="cedar_rq_"))
    def one(ic):
        i, (role, attr, t, srel, orgrel) = ic
        rq = tmp / f"{i}.json"
        rq.write_text(json.dumps({"principal": f'User::"{role}"', "action": 'Action::"Read"', "resource": f'Record::"{attr}"',
                                  "context": {"tier": int(t), "subjectRelation": srel, "orgRelation": orgrel}}), encoding="utf-8")
        p = subprocess.run([str(cedar), "authorize", "--policies", str(policies), "--schema", str(schema), "--entities", str(entities),
                            "--request-json", str(rq), "--verbose"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        txt = p.stdout + "\n" + p.stderr
        dec = "ALLOW" if re.search(r"\bALLOW\b", txt) else "DENY" if re.search(r"\bDENY\b", txt) else "ERROR"
        ids, grab = [], False
        for line in txt.splitlines():
            s = line.strip()
            if "following policies" in s: grab = True; continue
            if grab:
                if not s or s.startswith(("note", "warning", "error")): break
                ids.append(s)
        rq.unlink()
        return dec, ";".join(ids)
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, enumerate(coords)))


def validate(cedar, policies, schema):
    v = subprocess.run([str(cedar), "validate", "--schema", str(schema), "--policies", str(policies)], capture_output=True, text=True)
    return v.returncode == 0, (v.stdout + v.stderr).strip()
