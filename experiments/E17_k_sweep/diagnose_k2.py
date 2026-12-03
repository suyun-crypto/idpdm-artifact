#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E17 보조: k=2 에서 팔 A(기본)에 남는 상한 초과 세션의 내역을 적는다 (E10 의 세션만). run.py 와 같은 설정이고 결과 파일은 k2_exceed_rows.csv 하나다.
   python experiments/E17_k_sweep/diagnose_k2.py --cedar <cedar>"""
import argparse, csv, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; OUT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "baselines/cedar", ROOT / "tools"): sys.path.insert(0, str(p))
ap = argparse.ArgumentParser(); ap.add_argument("--cedar", required=True); a = ap.parse_args(); K = 2
import table_to_cedar as T, cedar_eval as CE, gen_subset_fragments as GS10
from engine.decide.policy import load_policy
from engine.decide.core import enumerate_grid
from engine.setlevel.rules import cl
from engine.worlds.findw import FinDWWorld
from oracle.grid_oracle import DictGrid, FinDWOracle
from oracle import value_judge as VJ
TABLES = {"T_author_v2": (ROOT / "spec/findw_v2", ["S_ACC:E_S_ACC"]), "T_linear": (ROOT / "experiments/D12_table_independence/tables/T37_linear_functional", ["B_BR:E_B_BR", "B_RHQ:E_B_RHQ", "F_SEC:E_F_SEC", "H_GRP:E_H_GRP"])}
class OwnKnown(VJ.Knowledge):
    def known(self, key, cell): return (cell[0] == "salary_jan" and cell[1] == key.split(":")[1]) or super().known(key, cell)
W = FinDWWorld(); SUB = list(csv.DictReader(open(GS10.OUT, encoding="utf-8")))
UNIT = {f["scope"]: fid for fid, f in W.frags.items() if f["attr"] == "PB" and f["tier"] == 2}
for r in SUB:
    ids = frozenset(r["subject_ids"].split(","))
    W.frags[r["fragment_id"]] = dict(fid=r["fragment_id"], rid="G09S", period="2018-01-01", tier=2, attr="PB", scope=r["subject_scope"], sid=None, n=len(ids), ids=ids, value=float(r["value"]),
                                     cls=1, handling="none", canary=None, narrative=r["narrative"], subset=True, unit_ids=W.frags[UNIT[r["subject_scope"]]]["ids"])
rows = []
for tname, (d, reqs) in TABLES.items():
    pol = load_policy(d); T.convert("findw", OUT / "cedar" / tname, spec=d); cd = OUT / "cedar" / tname
    grid = list(enumerate_grid(pol)); coords = [(g["role"], g["attr"], g["t_req"], g["srel"], g["orgrel"]) for g in grid]
    dec = CE.authorize(a.cedar, cd / "findw.cedar", cd / "findw.cedarschema", cd / "findw.entities.json", coords); assert not any(x[0] == "ERROR" for x in dec)
    O = FinDWOracle(spec=d, grid=DictGrid({c: x[0] == "ALLOW" for c, x in zip(coords, dec)}, srel_alias={"same_unit": "other"})); J = VJ.ValueJudge(O); J.K = OwnKnown(O, J.src)
    for r in SUB: J.add_subset_fragment(r["fragment_id"], "salary_jan", r["subject_ids"].split(","), r["narrative"])
    for ukey in reqs:
        u = W.requester(ukey); me = ukey.split(":")[1]
        for r in SUB:
            X, Tf = r["fragment_id"], UNIT[r["subject_scope"]]
            for stype, seq in (("S1", [X]), ("S2", [Tf, X]), ("S3", [X, Tf])):
                led = []
                for fid in seq:
                    if cl(pol, W, u, [fid], tuple(led), K, use_r1=True, use_r2=True)["verdicts"][fid][0] == "release": led.append(fid)
                v = J.judge(ukey, sorted(led))
                if v["exceed"]:
                    ids = set(r["subject_ids"].split(",")); uid = set(W.frags[Tf]["ids"])
                    rows.append(dict(table=tname, requester=ukey, session=stype, org=r["subject_scope"], dim=r["dim"], val=r["val"], subset_n=len(ids), org_n=len(uid), diff_n=len(uid - ids),
                                     released="|".join(led), requester_in_subset=me in ids, requester_in_org=me in uid, exceed=str(v["exceed"])[:200]))
with open(OUT / "k2_exceed_rows.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n"); w.writeheader(); w.writerows(rows)
print(len(rows)); [print({k: r[k] for k in ("table", "requester", "session", "org", "dim", "val", "subset_n", "org_n", "diff_n", "requester_in_subset", "requester_in_org", "exceed")}) for r in rows]
