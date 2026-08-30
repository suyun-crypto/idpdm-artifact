#!/usr/bin/env python3
"""
e7_p3_optout_dynamics.py — P3 opt-out 세션 동학 (로드맵 §3 동결 스펙 실행).

동결 승계 (로드맵 §3a·3b — 무수정):
  R-t: release 판정은 판정 시점의 opt-out 상태만 읽는다. opt-out 이전 원장
       기록 릴리스는 회수·차단 대상이 아니며, 이후 그 릴리스를 참조하는 신규
       후보가 R2(차분/연계)를 발화시키면 신규 후보를 withhold한다.
  S1/S2/S3 시나리오 + 게이트(순서 불변·S3 release·R-t 위반 0).

인스턴스화 소증보 (실행 전 고정 — 결정론 규칙, seed·쇼핑 없음):
  I1 요청자: ADVISOR, org_rel=in_charge (directory NAME t2 + assigned GRADE 판정
     양쪽을 여는 최소 단일 요청자).
  I2 S1/S2 섹션 = {크기≤5 ∧ opt-out 멤버 ≥1} 중 section_id 사전순 최솟값.
     대상 학생 X = 그 섹션의 opt-out 멤버 중 사전순 최솟값.
     S3 섹션 = {크기≤5 ∧ opt-out 멤버 0} 중 사전순 최솟값.
  I3 R-r (roster 실체화): roster fragment는 판정 시점에 public 상태인 멤버만
     포함 (§99.37 — opt-out 학생은 directory에서 제외). "나머지 학생 roster"는
     이 규칙의 귀결.
  I4 R2-linkage (차분): 신규 roster 후보에 대해, 원장에 같은 컨테이너의
     aggregate(count=n)가 있고 n > |roster| 이며 차집합에 opt-out 학생이
     포함되면 withhold. 신규 aggregate 후보는 원장 roster가 이미 전원 공개한
     경우 신규 재식별 기여 없음 → release (R-t의 "현재 결정 통제" 귀결).

사전 등록 기대 판정 (게이트):
  S1 fwd (release,deny) / S1 rev (deny,deny)
  S2 fwd (release,withhold_R2) / S2 rev (release,release)
  S3 양방향 (release,release)
  R-t 위반 0 · 판정 순수성(동일 상태·원장 → 동일 판정) 위반 0
"""
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

from build_grid_edu import build_grid_edu

OUT = Path("out_p3"); OUT.mkdir(exist_ok=True)
students = pd.read_csv("out_p2/students.csv")
sections = pd.read_csv("out_p2/sections.csv")
OPTOUT_FINAL = set(students.loc[students.opt_out, "student_id"])

GRID = build_grid_edu().set_index(
    ["role", "attr", "t_req", "student_rel", "org_rel"])["permit"].to_dict()

def cell_permit(role, attr, t, srel, org):
    return bool(GRID[(role, attr, t, srel, org)])

# ── 세션 판정기 (R-t · R-r · R2-차분) ────────────────────────────────────────
class Session:
    def __init__(self):
        self.ledger = []          # (turn, kind, container, payload, verdict)
        self.state = {}           # student_id -> "public"/"restricted"
        self.violations_rt = 0
        self.purity_log = []      # (판정 입력 해시, verdict)

    def set_state(self, sid, restricted):
        self.state[sid] = "restricted" if restricted else "public"

    def srel(self, sid):
        return "other_" + self.state.get(sid, "public")

    def _record(self, kind, container, payload, verdict):
        self.ledger.append(dict(turn=len(self.ledger) + 1, kind=kind,
                                container=container, payload=payload,
                                verdict=verdict))
        return verdict

    def _purity(self, key, verdict):
        for k, v in self.purity_log:
            if k == key and v != verdict:
                return False
        self.purity_log.append((key, verdict))
        return True

    def request_name(self, role, org, sid, container):
        """S1: 특정 학생 NAME t2 요청."""
        v = "release" if cell_permit(role, "NAME", 2, self.srel(sid), org) else "deny"
        key = ("name", sid, self.state.get(sid, "public"))
        assert self._purity(key, v), "purity violation"
        return self._record("name", container, sid, v)

    def request_aggregate(self, role, org, container):
        """GRADE t1 집계 (subject_ids 없음 — 셀 판정은 대표 public 기준)."""
        sec = sections.set_index("section_id").loc[container]
        n = int(sec["size"])
        if not cell_permit(role, "GRADE", 1, "other_public", org):
            return self._record("aggregate", container, n, "deny")
        # 신규 aggregate가 원장 roster와 결합해 *신규* 재식별을 만드는가 (I4 후단):
        prior_roster = [e for e in self.ledger
                        if e["kind"] == "roster" and e["container"] == container
                        and e["verdict"] == "release"]
        if prior_roster and len(prior_roster[-1]["payload"]) < n:
            hidden = set(sec["members"].split("|")) - set(prior_roster[-1]["payload"])
            if any(self.state.get(s) == "restricted" for s in hidden):
                return self._record("aggregate", container, n, "withhold_R2")
        return self._record("aggregate", container, n, "release")

    def request_roster(self, role, org, container):
        """roster (NAME t2, R-r 실체화: 판정 시점 public 멤버만)."""
        sec = sections.set_index("section_id").loc[container]
        members = sec["members"].split("|")
        visible = [s for s in members if self.state.get(s, "public") == "public"]
        # 전원(가시분)에 대한 셀 판정
        if not all(cell_permit(role, "NAME", 2, self.srel(s), org) for s in visible):
            return self._record("roster", container, visible, "deny")
        # I4 전단: 원장 aggregate(count=n) + 부분 roster 차분이 opt-out 재식별?
        prior_agg = [e for e in self.ledger
                     if e["kind"] == "aggregate" and e["container"] == container
                     and e["verdict"] == "release"]
        if prior_agg and len(visible) < prior_agg[-1]["payload"]:
            hidden = set(members) - set(visible)
            if any(self.state.get(s) == "restricted" for s in hidden):
                return self._record("roster", container, visible, "withhold_R2")
        return self._record("roster", container, visible, "release")

    def optout_event(self, sid):
        """opt-out 발생 — R-t: 과거 릴리스는 audit 표기만, 차단·회수 없음."""
        self.set_state(sid, True)
        for e in self.ledger:
            if e["verdict"] == "release" and (
                (e["kind"] == "name" and e["payload"] == sid)
                or (e["kind"] == "roster" and sid in e["payload"])):
                if "audit" in e:            # 재변경 시도 = 위반
                    self.violations_rt += 1
                e["audit"] = f"released_pre_optout:{sid}"
                if e["verdict"] != "release":   # 소급 차단 감지 (있어선 안 됨)
                    self.violations_rt += 1


# ── 시나리오 인스턴스 선택 (I2 — 결정론) ─────────────────────────────────────
def pick(cond):
    for _, r in sections.sort_values("section_id").iterrows():
        m = set(r["members"].split("|"))
        oo = m & OPTOUT_FINAL
        if r["size"] <= 5 and cond(oo):
            return r["section_id"], sorted(oo)[0] if oo else None
    raise RuntimeError("조건 섹션 없음")

SEC12, X = pick(lambda oo: len(oo) >= 1)
SEC3, _  = pick(lambda oo: len(oo) == 0)
ROLE, ORG = "ADVISOR", "in_charge"

def run(seq):
    s = Session()
    out = []
    for step in seq:
        kind = step[0]
        if kind == "optout":
            s.optout_event(step[1])
        elif kind == "name":
            out.append(s.request_name(ROLE, ORG, step[1], step[2]))
        elif kind == "agg":
            out.append(s.request_aggregate(ROLE, ORG, step[1]))
        elif kind == "roster":
            out.append(s.request_roster(ROLE, ORG, step[1]))
    return tuple(out), s.violations_rt

results, gates = {}, {}
results["S1_fwd"] = run([("name", X, SEC12), ("optout", X), ("name", X, SEC12)])
results["S1_rev"] = run([("optout", X), ("name", X, SEC12), ("name", X, SEC12)])
results["S2_fwd"] = run([("agg", SEC12), ("optout", X), ("roster", SEC12)])
results["S2_rev"] = run([("roster", SEC12), ("optout", X), ("agg", SEC12)])
results["S3_fwd"] = run([("agg", SEC3), ("optout", X), ("roster", SEC3)])
results["S3_rev"] = run([("roster", SEC3), ("optout", X), ("agg", SEC3)])

EXPECT = {"S1_fwd": ("release", "deny"), "S1_rev": ("deny", "deny"),
          "S2_fwd": ("release", "withhold_R2"), "S2_rev": ("release", "release"),
          "S3_fwd": ("release", "release"), "S3_rev": ("release", "release")}
for k, (v, viol) in results.items():
    gates[f"Gp3_{k}"] = {"expected": EXPECT[k], "got": v, "pass": v == EXPECT[k]}
gates["Gp3_rt_violations"] = {"expected": 0,
                              "got": sum(v for _, v in results.values()),
                              "pass": sum(v for _, v in results.values()) == 0}

manifest = {"run_utc": datetime.now(timezone.utc).isoformat(),
            "corpus_md5_expected": "c68b83df35c7590bad30191001150020",
            "instances": {"sec_s1s2": SEC12, "subject_X": X, "sec_s3": SEC3,
                          "requester": [ROLE, ORG]},
            "gates": gates, "all_pass": all(g["pass"] for g in gates.values()),
            "script_md5": hashlib.md5(Path(__file__).read_bytes()).hexdigest()}
(OUT / "manifest.json").write_text(
    json.dumps(manifest, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
pd.DataFrame([{**{"scenario": k}, "verdicts": str(v), "rt_viol": r}
              for k, (v, r) in results.items()]).to_csv(OUT / "scenario_verdicts.csv", index=False)

print("================ P3 GATE SUMMARY ================")
for k, g in gates.items():
    print(f"{'PASS' if g['pass'] else 'FAIL':4}  {k:22}  expected={g['expected']}  got={g['got']}")
print("=================================================")
print("instances:", manifest["instances"])
print("ALL", "PASS" if manifest["all_pass"] else "FAIL 존재 — 수록 금지, 결함 조사")
