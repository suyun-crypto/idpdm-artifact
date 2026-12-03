#!/usr/bin/env python3
"""
link_layout.py — one-time layout shim (run once from the artifact root).

The evaluation runners in src/ were written against the development tree
and resolve their inputs relative to their own location:

    src/../findw.duckdb        the FinDW database
    src/../parser_out.jsonl    the frozen parser output (E1)
    src/out06, src/out07, src/out10   result directories

The released artifact keeps data under data/ and outputs under results/.
This script creates the expected names as links (or copies, when the
platform refuses to create links) so that every runner works unchanged:

    findw.duckdb      -> data/findw_artifact.duckdb
    parser_out.jsonl  -> results/parser_out.jsonl
    src/out06         -> results/out06
    src/out07         -> results/out07
    src/out10         -> results/out10

Usage:
    python tools/link_layout.py            # create links (idempotent)
    python tools/link_layout.py --copy     # force copies instead of links
    python tools/link_layout.py --clean    # remove what this script created

On Windows, symbolic links require Developer Mode or elevation; the script
falls back to directory junctions / file copies automatically. The created
names are listed in .gitignore and must not be committed.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINKS = [  # (link name, target) — both relative to ROOT
    ("findw.duckdb", "data/findw_artifact.duckdb"),
    ("parser_out.jsonl", "results/parser_out.jsonl"),
    ("src/out06", "results/out06"),
    ("src/out07", "results/out07"),
    ("src/out10", "results/out10"),
]


def _remove(p: Path):
    if p.is_symlink() or p.is_file():
        p.unlink()
    elif p.is_dir():
        # junctions are reported as dirs on Windows; rmdir removes the link only
        try:
            os.rmdir(p)
        except OSError:
            shutil.rmtree(p)


def _junction(link: Path, target: Path) -> bool:
    if os.name != "nt":
        return False
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       capture_output=True)
    return r.returncode == 0


def make(force_copy: bool):
    for name, tgt in LINKS:
        link, target = ROOT / name, ROOT / tgt
        if not target.exists():
            print(f"  [SKIP] target missing: {tgt}")
            continue
        if link.exists() or link.is_symlink():
            print(f"  [OK]   already present: {name}")
            continue
        link.parent.mkdir(parents=True, exist_ok=True)
        made = None
        if not force_copy:
            try:
                os.symlink(os.path.relpath(target, link.parent), link,
                           target_is_directory=target.is_dir())
                made = "symlink"
            except (OSError, NotImplementedError):
                if target.is_dir() and _junction(link, target):
                    made = "junction"
        if made is None:
            if target.is_dir():
                shutil.copytree(target, link)
            else:
                shutil.copy2(target, link)
            made = "copy (results written here must be copied back to results/)"
        print(f"  [OK]   {name} -> {tgt}  ({made})")


def clean():
    for name, _ in LINKS:
        p = ROOT / name
        if p.exists() or p.is_symlink():
            _remove(p)
            print(f"  [RM]   {name}")


if __name__ == "__main__":
    os.chdir(ROOT)
    if "--clean" in sys.argv:
        clean()
    else:
        make("--copy" in sys.argv)
    print("layout ready — run the steps in README.md from the artifact root")
