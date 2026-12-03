#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C0 이관: 05.diagnosis → 새 루트. 복사 후 원본·사본 sha256을 대조하고 MIGRATION_MANIFEST.csv에 기록한다.
   python tools/c0_migrate.py --diag <05.diagnosis> --legacy-zip <idpdm-artifact.zip> --legacy-head <git sha>
   기존 파일은 덮어쓰지 않는다(해시가 다르면 중단)."""
import argparse, csv, hashlib, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
ITEMS = [  # (src in 05.diagnosis, dst in new root, note)
 ("spec/findw/policy_cell.csv", "spec/findw/policy_cell.csv", "FinDW 권한표 85칸 (정본). 엔진·오라클·Cedar 변환이 모두 이 파일에서 읽는다"),
 ("spec/findw/grant_authoritative.csv", "spec/findw/grant_authoritative.csv", "role×attr×tier 전개 grant 표"),
 ("spec/findw/policy_spec_v1.0_RECONSTRUCTED.md", "spec/findw/policy_spec_v1.0_RECONSTRUCTED.md", "권한 명세 산문판"),
 ("agent/grid/findw_grid.csv", "oracle/grid/findw_grid.csv", "FinDW 좌표 격자 4,536 (독립 정답 경로 입력)"),
 ("agent/grid/findw_vocab.json", "oracle/grid/findw_vocab.json", "FinDW 좌표 어휘"),
 ("agent/grid/edudw_grid.csv", "oracle/grid/edudw_grid.csv", "EduDW 좌표 격자 3,888"),
 ("agent/grid/edudw_vocab.json", "oracle/grid/edudw_vocab.json", "EduDW 좌표 어휘"),
 ("agent/build_grid.py", "oracle/provenance/build_grid.py", "격자 생성기 (출처 보관, 실행하지 않음)"),
 ("harness/e4_core.py", "oracle/provenance/e4_core.py", "FinDW 격자의 판정 코드 (출처 보관, 실행하지 않음)"),
 ("experiments/eb_translation/inputs/findw__G_R_q9/schema.cedarschema", "baselines/cedar/findw.cedarschema", "FinDW Cedar 스키마"),
 ("experiments/eb_translation/inputs/edudw__G_R/schema.cedarschema", "baselines/cedar/edudw.cedarschema", "EduDW Cedar 스키마"),
 ("experiments/eb_translation/eb_compile.py", "baselines/cedar/eb_compile.py", "Cedar 정책을 좌표 전체에 판정하는 하네스 (경로 수정 전 원본)"),
 ("experiments/eb_translation/eb_compile_q9.py", "baselines/cedar/eb_compile_q9.py", "같은 하네스의 q9 스키마판"),
]
ap = argparse.ArgumentParser(); ap.add_argument("--diag", required=True); ap.add_argument("--legacy-zip"); ap.add_argument("--legacy-head", default="")
a = ap.parse_args(); D = Path(a.diag)
rows = []
for src, dst, note in ITEMS:
    s, d = D / src, ROOT / dst
    if not s.exists(): sys.exit(f"원본 없음: {s}")
    hs = sha(s)
    if d.exists():
        if sha(d) != hs: sys.exit(f"대상이 이미 있고 해시가 다름: {d}")
    else:
        d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(s, d)
    assert sha(d) == hs
    rows.append(["diagnosis", f"05.diagnosis/{src}", dst, hs, d.stat().st_size, note])
# legacy 고정본: 파일별 해시 + 트리 해시
leg = ROOT / "legacy"; files = sorted(p for p in leg.rglob("*") if p.is_file())
tree = hashlib.sha256()
with open(ROOT / "legacy.sha256", "w", encoding="utf-8", newline="\n") as f:
    for p in files:
        h = sha(p); rel = p.relative_to(leg).as_posix(); f.write(f"{h}  {rel}\n"); tree.update(f"{h}  {rel}\n".encode())
zs = sha(a.legacy_zip) if a.legacy_zip else ""
rows.append(["idpdm-artifact", "04.idpdm-artifact/idpdm-artifact.zip (.git 제외 전 파일)", "legacy/", tree.hexdigest(), len(files),
             f"legacy 아티팩트 고정본. 파일 {len(files)}개, 트리 해시는 legacy.sha256의 sha256. zip sha256={zs}. git HEAD={a.legacy_head}. 수정 금지"])
with open(ROOT / "MIGRATION_MANIFEST.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["branch", "src", "dst", "sha256", "bytes_or_files", "note"]); w.writerows(rows)
print(f"이관 {len(rows)-1}건 + legacy {len(files)}개 파일. 트리 해시 {tree.hexdigest()[:16]}")
