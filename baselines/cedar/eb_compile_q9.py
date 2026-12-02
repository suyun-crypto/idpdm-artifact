#!/usr/bin/env python3
r"""
Q9 — 스키마 밖 속성 3개를 스키마에 추가한 뒤 11/1 AutoCedar 정책(P)을 1회 재컴파일.  Cedar CLI 필요(로컬). eb_compile.py 무수정.
    python experiments\eb_translation\eb_compile_q9.py --value false     (루트에서)
    python experiments\eb_translation\eb_compile_q9.py --value true
무엇: validate.txt(11/1)의 세 속성 context.accessProhibitedByStatute / accessMayHarmThirdParty / publicInstitutionGraveDifficulty 는
      AutoCedar가 PIPA·World Bank 조항(법정 금지·제3자 피해·공공기관 중대 지장)을 forbid로 옮기며 만든 Bool이고, grid에는 그 사실이 없다.
      스키마 inputs/findw__G_R_q9/schema.cedarschema 에 세 속성을 추가하고, 모든 셀 요청에 같은 값을 넣어 컴파일한다.
      --value false = "store가 그 사실을 모른다"(배포 현실) → forbid 미발화 기대; --value true = 조건 성립 가정 → 전 셀 forbid 기대.
      둘의 차이가 Q9의 답: 번역기는 예외를 '썼지만' store가 평가할 수 없는 속성 위에 썼다.
구현: eb_compile.request_json 을 세 속성이 든 버전으로 바꾼 뒤 eb_compile.main() 을 같은 인자로 호출(generator 태그 autocedar_sonnet_q9_<value>,
      출력 results/eb/findw__G_R__autocedar_sonnet_q9_<value>/). 입력 P = results/eb/autocedar_findw_G_R/findw_GR_sonnet_9r5/harness_runs/scenario/candidate.cedar.
"""
from __future__ import annotations
import argparse, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import eb_compile as EB

P = ROOT / "results" / "eb" / "autocedar_findw_G_R" / "findw_GR_sonnet_9r5" / "harness_runs" / "scenario" / "candidate.cedar"
SCHEMA = HERE / "inputs" / "findw__G_R_q9" / "schema.cedarschema"
EXTRA = ("accessProhibitedByStatute", "accessMayHarmThirdParty", "publicInstitutionGraveDifficulty")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--value", choices=["true", "false"], required=True); ap.add_argument("--workers", type=int, default=8); a = ap.parse_args()
    for p in (P, SCHEMA):
        if not p.exists(): sys.exit(f"[stop] {p.relative_to(ROOT)} 없음")
    val = a.value == "true"
    orig = EB.request_json
    def request_json(r):
        q = orig(r); q["context"].update({k: val for k in EXTRA}); return q
    EB.request_json = request_json
    sys.argv = ["eb_compile.py", "--domain", "findw", "--variant", "G+R", "--generator", f"autocedar_sonnet_q9_{a.value}",
                "--policies", str(P), "--schema", str(SCHEMA), "--workers", str(a.workers)]
    print(f"[Q9] value={a.value} · schema {SCHEMA.relative_to(ROOT)} · P {P.relative_to(ROOT)}")
    EB.main()

if __name__ == "__main__":
    main()
