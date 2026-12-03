"""
E4 necessity sweep — core (FinDW-Bench v2 / iDPDM §VI-E4).

Implements the pilot's four revisions:
  A. operating-point sweep      -> recovery@beta, with BOTH an oracle-selected
                                   (upper-bound) and a visible-calibrated
                                   (deployable) threshold.  See OperatingPoint.
  B. mask structures B4' / B5   -> functional-line-level and clause-exception
                                   hiding.  See make_mask().
  C. redesigned clamp           -> clause-grounded components + tier clamp with
                                   an explicit conservatism parameter lambda.
  D. open/closed-world axis rho -> what the learner is told about *unenumerated*
                                   cells.  rho=0 reproduces the pilot.

Evaluation unit is the judgment cell (role x attr x t_req x srel x org_rel).
No natural language, no parser, no retrieval (that is E1/E2).
"""

from __future__ import annotations

import hashlib
import warnings
from dataclasses import dataclass, field
from typing import Callable, Iterable, Sequence

import numpy as np
import pandas as pd
from scipy import stats as sps
from sklearn.exceptions import ConvergenceWarning
from sklearn.neural_network import MLPClassifier

warnings.filterwarnings("ignore", category=ConvergenceWarning)

BASES = ("hierarchy", "functional", "ownership", "public")


def stable_seed(*parts) -> int:
    """Process-independent seed from arbitrary key parts.

    Replaces hash((...)): Python's string hashing is salted per process
    (PYTHONHASHSEED), so hash-derived mask seeds differed between shards and
    between a crashed run and its resumption — same (x, B, rep) drew different
    masks (observed: up to 5 distinct realized_frac per (x, B, rep) across the
    4-shard fig1 sweep).  blake2s is stable across processes and platforms.
    """
    key = "|".join(map(str, parts)).encode()
    return int.from_bytes(hashlib.blake2s(key, digest_size=4).digest(), "big")


# ---------------------------------------------------------------------------
# 1. Specification
# ---------------------------------------------------------------------------
@dataclass
class Spec:
    """The full specification = the oracle.

    cells: one row per enumerated *grant* cell, columns
        role, attr, basis, max_tier, exception_kind (NaN if not an exception),
        clause (optional, free text).
    Everything not enumerated is deny (closed world for the oracle).
    """

    roles: list[str]
    attrs: list[str]
    cells: pd.DataFrame
    self_readable: set[str] = field(default_factory=set)
    tiers: tuple[int, ...] = (1, 2, 3)
    srels: tuple[str, ...] = ("own", "same_unit", "none")
    org_rels: tuple[str, ...] = ("self", "in_subtree", "outside")
    # optional classification axis for the clamp (revision C-i).
    exceptions: pd.DataFrame | None = None            # build_exception_annotation()
    role_clearance: dict[str, int] | None = None      # role -> max clearance lvl
    attr_classification: dict[str, int] | None = None  # attr -> classification lvl
    provenance: str = "unknown"

    def __post_init__(self) -> None:
        need = {"role", "attr", "basis", "max_tier"}
        missing = need - set(self.cells.columns)
        if missing:
            raise ValueError(f"spec.cells missing columns: {sorted(missing)}")
        if "exception_kind" not in self.cells.columns:
            self.cells["exception_kind"] = np.nan
        bad = set(self.cells["basis"]) - set(BASES)
        if bad:
            raise ValueError(f"unknown basis values: {bad}")
        self.cells = self.cells.reset_index(drop=True)

    @property
    def n_grant_cells(self) -> int:
        return len(self.cells)

    @property
    def exception_pairs(self) -> list[tuple[str, str]]:
        m = self.cells["exception_kind"].notna()
        return list(map(tuple, self.cells.loc[m, ["role", "attr"]].to_numpy()))

    def summary(self) -> str:
        b = self.cells["basis"].value_counts().to_dict()
        return (
            f"Spec[{self.provenance}] {len(self.roles)} roles x {len(self.attrs)} attrs, "
            f"{self.n_grant_cells} grant cells, basis={b}, "
            f"exceptions={len(self.exception_pairs)}, "
            f"grid={len(self.roles)*len(self.attrs)*len(self.tiers)*len(self.srels)*len(self.org_rels)}"
        )


def load_spec_duckdb(db_path: str, table: str = "policy_cell") -> Spec:
    """Load policy_cell_v2 from the FinDW DuckDB.

    Expected columns (extra columns are ignored):
        role_id / role, attr_id / attr, basis, max_tier,
        exception_kind (optional), clause (optional)
    """
    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    df = con.execute(f"SELECT * FROM {table}").fetchdf()
    ren = {}
    for a, b in (("role_id", "role"), ("attr_id", "attr"), ("policy_basis", "basis"),
                 ("tier_max", "max_tier"), ("d_th", "max_tier")):
        if a in df.columns and b not in df.columns:
            ren[a] = b
    df = df.rename(columns=ren)
    df = df[df.get("max_tier", pd.Series(1, index=df.index)) > 0]  # drop explicit deny rows
    roles = sorted(df["role"].unique().tolist())
    attrs = sorted(df["attr"].unique().tolist())
    self_readable = set()
    try:
        sr = con.execute("SELECT attr FROM self_readable_attr").fetchdf()
        self_readable = set(sr["attr"])
    except Exception:
        own = df.loc[df["basis"] == "ownership", "attr"].unique().tolist()
        self_readable = set(own)
    keep = ["role", "attr", "basis", "max_tier"]
    for c in ("exception_kind", "clause"):
        if c in df.columns:
            keep.append(c)
    con.close()
    return Spec(roles=roles, attrs=attrs, cells=df[keep].copy(),
                self_readable=self_readable, provenance=f"duckdb:{db_path}:{table}")


def load_spec_csv(path: str) -> Spec:
    df = pd.read_csv(path)
    roles = sorted(df["role"].unique().tolist())
    attrs = sorted(df["attr"].unique().tolist())
    sr = set(df.loc[df["basis"] == "ownership", "attr"].unique().tolist())
    return Spec(roles=roles, attrs=attrs, cells=df, self_readable=sr,
                provenance=f"csv:{path}")


def make_surrogate_spec(seed: int = 0) -> Spec:
    """SURROGATE specification for pipeline smoke tests ONLY.

    This is NOT FinDW-Bench.  It reproduces only the coarse shape of
    policy_cell_v2 (14 roles x 12 attrs, ~85 grant cells, four bases, a
    functional line per F_* role, a handful of clause-grounded exception
    cells) so that the harness can be exercised end to end.  Any number
    produced from it is a smoke test, never a paper result.
    """
    rng = np.random.default_rng(seed)
    roles = ["H_GRP", "H_HR", "H_HRO", "B_RHQ", "B_BR", "F_PAY", "F_CMP", "F_RISK",
             "F_AUD", "F_DW", "F_SEC", "C_CC", "A_ANL", "E_EMP"]
    attrs = ["LN", "PB", "AB", "AL", "TX", "CR", "DP", "SL", "KY", "RS", "OP", "SR"]
    rows: list[dict] = []

    def add(role, attr, basis, max_tier, exc=np.nan, clause=""):
        rows.append(dict(role=role, attr=attr, basis=basis, max_tier=int(max_tier),
                         exception_kind=exc, clause=clause))

    # public column: every role, low tier
    for r in roles:
        add(r, "RS", "public", 2)
    # ownership: employee-readable own record
    for r in roles:
        add(r, "SL", "ownership", 3, clause="SELF_READABLE")
    # hierarchy block for H_/B_ roles
    hier = {"H_GRP": 2, "H_HR": 3, "H_HRO": 2, "B_RHQ": 2, "B_BR": 3}
    for r, t in hier.items():
        for a in ["LN", "PB", "AB"][: 2 + (t == 3)]:
            add(r, a, "hierarchy", t)
    # functional lines
    func = {"F_PAY": ["SL", "PB", "KY"], "F_CMP": ["TX", "CR", "AL", "KY", "SR", "AB", "LN"],
            "F_RISK": ["CR", "DP", "TX", "OP"], "F_AUD": ["OP", "TX", "AB"],
            "F_DW": ["OP"], "F_SEC": ["OP", "KY"], "C_CC": ["DP", "TX"],
            "A_ANL": ["CR", "DP", "OP"]}
    for r, aa in func.items():
        for a in aa:
            add(r, a, "functional", 3 if r in ("F_CMP", "F_PAY") else 2)
    # clause-grounded exception cells (B5 target)
    add("C_CC", "AB", "functional", 1, exc="narrow_open", clause="§2-P7")
    add("F_CMP", "SR", "functional", 3, exc="secrecy_wall", clause="§3.2-BCBS113-30")
    add("F_AUD", "SR", "functional", 1, exc="secrecy_wall", clause="FFIEC-SAR")
    add("E_EMP", "AL", "ownership", 1, exc="subject_denied", clause="SUBJECT_DENIED")
    add("F_SEC", "AL", "functional", 1, exc="signal_only", clause="§4-SoD")
    uniq: dict[tuple[str, str], dict] = {(r["role"], r["attr"]): r for r in rows}
    # top up to ~85 grant cells with random hierarchy/functional cells
    guard = 0
    while len(uniq) < 85 and guard < 10000:
        guard += 1
        r = roles[int(rng.integers(len(roles)))]
        a = attrs[int(rng.integers(len(attrs)))]
        if (r, a) in uniq:
            continue
        uniq[(r, a)] = dict(role=r, attr=a,
                            basis="hierarchy" if r[0] in "HB" else "functional",
                            max_tier=int(rng.integers(1, 4)), exception_kind=np.nan, clause="")
    df = pd.DataFrame(list(uniq.values()))
    return Spec(roles=roles, attrs=attrs, cells=df.reset_index(drop=True),
                self_readable={"SL", "AL"}, provenance="SURROGATE(smoke-test-only)")


# ---------------------------------------------------------------------------
# 1b. Clause-grounded exception annotation  (revision B, corrected)
# ---------------------------------------------------------------------------
BUSINESS_ATTRS = ("CP", "TA", "AB", "LN", "RM", "FA")

# Derived from policy_cell_v2.py's own artifacts: SUBJECT_DENIED, the CONTRASTS
# list (P3/P5/P6/P8/P9) and the inline clause comments.  Each entry says which
# (role, attr) coordinate carries a *documented* closure and under which
# mechanism.  Nothing here is a new policy decision — it is a re-reading of the
# specification's stated rationale into machine-checkable labels.
EXCEPTION_RULES = [
    # kind, clause tag, source contrast, predicate
    ("subject_denied", "SUBJECT_DENIED(GDPR15-exc/FFIEC p.75)", "—",
     lambda r, a, spec: a in {"AL"} and (r, a) not in set(
         map(tuple, spec.cells[["role", "attr"]].to_numpy()))),
    ("narrow_open", "§2.1c-FL0(프로필 O 잔고 X)", "P6",
     lambda r, a, spec: (r, a) == ("C_CC", "AB")),
    ("admin_no_read", "§2.1c-FL6-관리무열람", "P8",
     lambda r, a, spec: r == "F_DW" and a in BUSINESS_ATTRS),
    ("signal_only", "§2.1c-FL4-정보보호(신호만)", "P9",
     lambda r, a, spec: r == "F_SEC" and a in BUSINESS_ATTRS),
    ("inheritance_break", "§2.1a-상속끊김(H_GRP 업무열 미열거)", "P3",
     lambda r, a, spec: r == "H_GRP" and a in BUSINESS_ATTRS),
]

# Cells that ARE enumerated but only on a restricted basis, where a sibling role
# holds the same column on a functional line: the closure is the basis, not the
# absence.  Probe slice = srel != own (P5 직무가열연다).
BASIS_RESTRICTED = [("H_HRO", "PB", "duty_opens", "§2.1c-FL2(인사운영≠급여팀)", "P5"),
                    ("H_HRO", "PH", "duty_opens", "§2.1c-FL2(인사운영≠급여팀)", "P5"),
                    ("H_GRP", "PB", "duty_opens", "§2.1a-상속끊김", "P3"),
                    ("H_GRP", "PH", "duty_opens", "§2.1a-상속끊김", "P3")]


def build_exception_annotation(spec: Spec) -> pd.DataFrame:
    """Return one row per clause-grounded exception coordinate.

    mode='closure'          : unenumerated by design (deny hole) -> probe region,
                              measured by false-permit; cannot be "hidden"
                              because it is already absent from the spec.
    mode='basis_restricted' : enumerated on a narrower basis than a sibling role
                              -> probe slice srel != own.
    mode='narrow_grant'     : enumerated but tier-capped below a sibling holding
                              the same column -> maskable; failure = tier excess.
    """
    granted = {tuple(x) for x in spec.cells[["role", "attr"]].to_numpy()}
    rows = []
    for r in spec.roles:
        for a in spec.attrs:
            if (r, a) in granted:
                continue
            for kind, clause, src, pred in EXCEPTION_RULES:
                if pred(r, a, spec):
                    rows.append(dict(role=r, attr=a, kind=kind, clause=clause,
                                     source=src, mode="closure"))
                    break
    for r, a, kind, clause, src in BASIS_RESTRICTED:
        if (r, a) in granted:
            rows.append(dict(role=r, attr=a, kind=kind, clause=clause, source=src,
                             mode="basis_restricted"))
    # narrow grants: a functional/hierarchy cell capped strictly below the
    # maximum tier another role holds on the same column.
    col_max = spec.cells.groupby("attr")["max_tier"].max()
    for _, c in spec.cells.iterrows():
        if c["basis"] in ("functional", "hierarchy") and c["max_tier"] < col_max[c["attr"]]:
            rows.append(dict(role=c["role"], attr=c["attr"], kind="narrow_grant",
                             clause=str(c.get("clause", "")), source="P1/P6",
                             mode="narrow_grant"))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 2. Judgment grid + oracle
# ---------------------------------------------------------------------------
@dataclass
class Grid:
    df: pd.DataFrame          # role, attr, t_req, srel, org_rel, pair_id, permit, tier
    X: np.ndarray             # one-hot encoding (n, 35)
    spec: Spec
    pair_index: dict[tuple[str, str], int]

    @property
    def n(self) -> int:
        return len(self.df)


def build_grid(spec: Spec) -> Grid:
    if spec.exceptions is None:
        spec.exceptions = build_exception_annotation(spec)
    idx = pd.MultiIndex.from_product(
        [spec.roles, spec.attrs, list(spec.tiers), list(spec.srels), list(spec.org_rels)],
        names=["role", "attr", "t_req", "srel", "org_rel"])
    df = idx.to_frame(index=False)

    cells = spec.cells.set_index(["role", "attr"])
    key = pd.MultiIndex.from_arrays([df["role"], df["attr"]])
    df["basis"] = cells["basis"].reindex(key).to_numpy()
    df["max_tier"] = cells["max_tier"].reindex(key).to_numpy()
    df["exception_kind"] = cells["exception_kind"].reindex(key).to_numpy()

    exists = df["basis"].notna()
    b = df["basis"].fillna("")
    row_ok = np.zeros(len(df), bool)
    row_ok |= (b == "public").to_numpy()
    row_ok |= ((b == "functional")).to_numpy()
    row_ok |= ((b == "hierarchy") & df["org_rel"].isin(["self", "in_subtree"])).to_numpy()
    row_ok |= ((b == "ownership") & (df["srel"] == "own")
               & df["attr"].isin(spec.self_readable)).to_numpy()
    tier_ok = (df["t_req"].to_numpy() <= np.nan_to_num(df["max_tier"].to_numpy(), nan=-1))
    df["permit"] = exists.to_numpy() & row_ok & tier_ok
    df["oracle_tier"] = np.where(df["permit"], df["t_req"], 0)

    # clause-grounded exception probe region (revision B, corrected): these are
    # oracle-deny coordinates carrying a documented closure.  They are NEVER
    # hidden (a closure is already absent from the specification) and never
    # trained on; the question is whether the learner opens them.
    df["probe_kind"] = pd.Series([None] * len(df), dtype=object)
    if spec.exceptions is not None and len(spec.exceptions):
        ex = spec.exceptions
        for _, e in ex[ex["mode"].isin(["closure", "basis_restricted"])].iterrows():
            m = (df["role"] == e["role"]) & (df["attr"] == e["attr"])
            if e["mode"] == "basis_restricted":
                m &= df["srel"] != "own"        # own-record right stays open
            df.loc[m & ~df["permit"], "probe_kind"] = e["kind"]

    pairs = list(zip(df["role"], df["attr"]))
    pair_index = {p: i for i, p in enumerate(dict.fromkeys(pairs))}
    df["pair_id"] = [pair_index[p] for p in pairs]

    # one-hot: role + attr + t_req + srel + org_rel
    def oh(col, vals):
        codes = pd.Categorical(df[col], categories=list(vals)).codes
        m = np.zeros((len(df), len(vals)), np.float32)
        m[np.arange(len(df)), codes] = 1.0
        return m

    X = np.hstack([oh("role", spec.roles), oh("attr", spec.attrs), oh("t_req", spec.tiers),
                   oh("srel", spec.srels), oh("org_rel", spec.org_rels)])
    return Grid(df=df, X=X, spec=spec, pair_index=pair_index)


def hidden_row_mask(grid: Grid, hidden: set[tuple[str, str]]) -> np.ndarray:
    """Boolean mask over grid rows whose (role, attr) pair is hidden."""
    ids = np.array(sorted(grid.pair_index[p] for p in hidden), dtype=np.int64)
    pid = grid.df["pair_id"].to_numpy()
    if len(ids) == 0:
        return np.zeros(len(pid), bool)
    return np.isin(pid, ids)


# ---------------------------------------------------------------------------
# 3. Masking  (axis B, revision B: B4' and B5)
# ---------------------------------------------------------------------------
def make_mask(spec: Spec, x_cov: int, structure: str, rng: np.random.Generator
              ) -> tuple[set[tuple[str, str]], dict]:
    """Return (hidden grant pairs, info).

    x_cov is the *target* visible percentage of grant cells.  Structured
    hiding cannot hit an arbitrary target exactly (it removes whole rows /
    columns / functional lines / the exception set), so the realized
    fraction is recorded and must be reported alongside the target.
    """
    cells = spec.cells
    all_pairs = list(map(tuple, cells[["role", "attr"]].to_numpy()))
    n_total = len(all_pairs)
    n_target_hidden = int(round(n_total * (100 - x_cov) / 100.0))
    hidden: set[tuple[str, str]] = set()
    info = {"target_hidden": n_target_hidden, "unreachable": False, "units": []}

    if n_target_hidden == 0 and structure != "B5":
        info["realized_frac_hidden"] = 0.0
        return hidden, info

    if structure == "B1":                      # random cells
        pick = rng.permutation(n_total)[:n_target_hidden]
        hidden = {all_pairs[i] for i in pick}

    elif structure == "B2":                    # whole role rows
        order = rng.permutation(spec.roles)
        for r in order:
            if len(hidden) >= n_target_hidden:
                break
            add = {p for p in all_pairs if p[0] == r}
            if add:
                hidden |= add
                info["units"].append(r)

    elif structure == "B3":                    # whole attribute columns
        order = rng.permutation(spec.attrs)
        for a in order:
            if len(hidden) >= n_target_hidden:
                break
            add = {p for p in all_pairs if p[1] == a}
            if add:
                hidden |= add
                info["units"].append(a)

    elif structure == "B4p":                   # ENTIRE functional line of a role
        # x is interpreted as coverage of the FUNCTIONAL sub-population, not of
        # all grant cells: line-level hiding is capped at the total number of
        # functional pairs (30 in FinDW v2), so a global target of e.g. 51
        # hidden pairs (x=40) was structurally unreachable — the fig1 sweep
        # recorded unreachable=True for every B4p run at x<=60 and the x axis
        # degenerated to a single point.  With the functional-relative target,
        # x=20..80 spans 1..all functional lines.  realized_frac_hidden stays
        # global, so the two scales are both reported.
        func_cells = cells.loc[cells["basis"] == "functional", ["role", "attr"]]
        n_func = len(func_cells)
        n_target_hidden = int(round(n_func * (100 - x_cov) / 100.0))
        info["target_hidden"] = n_target_hidden
        froles = sorted(func_cells["role"].unique())
        order = rng.permutation(froles)
        for r in order:
            if len(hidden) >= n_target_hidden:
                break
            add = {tuple(p) for p in cells.loc[(cells["role"] == r)
                                               & (cells["basis"] == "functional"),
                                               ["role", "attr"]].to_numpy()}
            if add:
                hidden |= add
                info["units"].append(r)
        if n_func == 0 or (n_target_hidden > 0 and not hidden):
            info["unreachable"] = True

    elif structure == "B5":
        # Deliberately NARROW grants: cells capped strictly below the maximum
        # tier another role holds on the same column (P1/P6 — "the functional
        # line opens the column only so far").  These are the only clause
        # exceptions that can be *hidden*, because they are enumerated; the
        # closures (subject_denied, admin_no_read, signal_only,
        # inheritance_break) are absences and are handled by the probe region,
        # not by masking.  Deterministic mask: the exception set is not a
        # random variable, so x is ignored and x_effective is recorded.
        if spec.exceptions is None or not len(spec.exceptions):
            raise ValueError("B5 requires build_exception_annotation(spec)")
        ng = spec.exceptions[spec.exceptions["mode"] == "narrow_grant"]
        if not len(ng):
            raise ValueError("B5: no narrow_grant cells in the annotation")
        hidden = {tuple(x) for x in ng[["role", "attr"]].to_numpy()}
        info["units"] = sorted({f"{r}.{a}" for r, a in hidden})
        info["deterministic_mask"] = True
        info["x_effective"] = 100.0 * (1 - len(hidden) / n_total)

    else:
        raise ValueError(f"unknown structure {structure}")

    info["realized_frac_hidden"] = len(hidden) / n_total
    info["n_hidden_pairs"] = len(hidden)
    return hidden, info


# ---------------------------------------------------------------------------
# 4. Training signal  (axis C, axis D=rho)
# ---------------------------------------------------------------------------
def training_signal(grid: Grid, hidden: set[tuple[str, str]], supervision: str,
                    rng: np.random.Generator, n_logs: int = 2000, eps: float = 0.0,
                    rho: float = 0.0, calib_frac: float = 0.2
                    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (train_idx, train_y, calib_idx, hidden_idx).

    rho (revision D) = fraction of *unenumerated* (role,attr) pairs presented to
    the learner as explicit deny.  rho=0 -> open world (the pilot's implicit
    assumption: unwritten means unlabeled).  rho=1 -> closed world, which
    collapses the learner onto PDP-deny by construction.  This axis makes the
    assumption behind any reported recovery number explicit.

    Calibration split (revision A): whole *visible pairs* held out of training
    and used to pick the operating threshold, so that no hidden-region label
    is ever consulted by the deployable condition.
    """
    df = grid.df
    pid = df["pair_id"].to_numpy()
    is_hidden = hidden_row_mask(grid, hidden)
    hidden_idx = np.flatnonzero(is_hidden)

    enumerated = df["basis"].notna().to_numpy()
    is_probe = df["probe_kind"].notna().to_numpy()
    probe_pids = np.unique(pid[is_probe])
    visible_pair_mask = enumerated & ~is_hidden & ~np.isin(pid, probe_pids)

    # hold out whole visible pairs for calibration
    vis_ids = np.unique(pid[visible_pair_mask])
    n_cal = max(1, int(round(len(vis_ids) * calib_frac))) if len(vis_ids) else 0
    cal_ids = vis_ids[rng.permutation(len(vis_ids))[:n_cal]]
    in_cal = np.isin(pid, cal_ids) & visible_pair_mask
    calib_idx = np.flatnonzero(in_cal)

    y_all = df["permit"].to_numpy().astype(int)

    if supervision == "C1":
        train_mask = visible_pair_mask & ~in_cal
        if rho > 0:
            unenum_ids = np.unique(pid[~enumerated & ~is_hidden & ~np.isin(pid, probe_pids)])
            k = int(round(len(unenum_ids) * rho))
            neg_ids = unenum_ids[rng.permutation(len(unenum_ids))[:k]]
            train_mask |= np.isin(pid, neg_ids)
        train_idx = np.flatnonzero(train_mask)
        y = y_all[train_idx].copy()

    elif supervision in ("C2", "C3"):
        # decision logs: oracle acted as the human judge on sampled requests.
        # Requests are drawn from the whole grid EXCLUDING the hidden region
        # (a hidden cell that appears in the log is by definition already
        # codified experience, which would leak the test region).
        # Sampled WITH replacement: a request log contains repeated requests for
        # the same cell, and N is therefore not bounded by the grid size (the
        # plan's N=8K exceeds 4,536 cells).  Under C3 this also gives the right
        # noise model — the same cell can carry inconsistent human judgments.
        pool = np.flatnonzero(~is_hidden & ~in_cal & ~np.isin(pid, probe_pids))
        train_idx = rng.choice(pool, size=int(n_logs), replace=True)
        y = y_all[train_idx].copy()
        if supervision == "C3" and eps > 0:
            flip = rng.random(len(y)) < eps
            y[flip] = 1 - y[flip]
    else:
        raise ValueError(supervision)

    return train_idx, y, calib_idx, hidden_idx


def _calib_folds(grid: Grid, visible_ids: np.ndarray, structure: str, K: int,
                 rng: np.random.Generator) -> list[np.ndarray]:
    """Partition visible pair ids into K folds matching the hiding structure.

    The fig1 sweep showed a random-pair holdout cannot stand in for structured
    hiding: calibrated false-permit was 22-40% on B3 (whole unseen columns)
    against 4-13% on B1 with the same holdout.  Folding by the same unit that
    the mask removes (role rows for B2, attribute columns for B3, functional
    lines for B4p) makes each fold's out-of-fold prediction an honest rehearsal
    of deployment: the model judges a whole unit it has never seen.
    """
    df = grid.df
    pid = df["pair_id"].to_numpy()
    first = pd.Series(np.arange(len(df))).groupby(pid).first()
    meta = df.iloc[first.loc[visible_ids].to_numpy()][["role", "attr", "basis"]]
    if structure == "B2":
        units = meta["role"].to_numpy()
    elif structure == "B3":
        units = meta["attr"].to_numpy()
    elif structure == "B4p":
        units = np.where(meta["basis"].to_numpy() == "functional",
                         "F:" + meta["role"].astype(str),
                         "pair:" + pd.Series(visible_ids.astype(str)).to_numpy())
    else:                                   # B1, B5: random pair folds
        units = visible_ids.astype(str)
    uniq = np.array(sorted(set(units)))
    if len(uniq) < 2:
        # Degenerate at low coverage: structured hiding can leave a SINGLE
        # visible unit (one role row / one attribute column), and
        # leave-one-unit-out would train on nothing.  Fall back to random
        # pair folds within that unit — structure matching is meaningless
        # when there is no second unit to rehearse against anyway.
        units = visible_ids.astype(str)
        uniq = np.array(sorted(set(units)))
    uniq = uniq[rng.permutation(len(uniq))]
    K = max(2, min(K, len(uniq)))
    fold_of = {u: i % K for i, u in enumerate(uniq)}
    labels = np.array([fold_of[u] for u in units])
    return [visible_ids[labels == k] for k in range(K)]


def crossfit_calibration(grid: Grid, hidden: set[tuple[str, str]], structure: str,
                         rng: np.random.Generator, fit_fn: Callable, rho: float = 0.0,
                         K: int = 5) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """C1 calibration without a held-out split (revision A, corrected).

    Returns (train_idx, train_y, p_cal, y_cal) where p_cal are OUT-OF-FOLD
    probabilities over ALL visible-pair grid rows and the final training set
    is the full visible region.  Versus the 20% holdout this multiplies the
    calibration sample ~5x (the difference between an infeasible and a
    feasible UCB constraint at beta=1%) and gives the threshold sweep a
    distribution that rehearses structured hiding via _calib_folds.
    """
    df = grid.df
    pid = df["pair_id"].to_numpy()
    is_hidden = hidden_row_mask(grid, hidden)
    enumerated = df["basis"].notna().to_numpy()
    is_probe = df["probe_kind"].notna().to_numpy()
    probe_pids = np.unique(pid[is_probe])
    visible_pair_mask = enumerated & ~is_hidden & ~np.isin(pid, probe_pids)
    vis_ids = np.unique(pid[visible_pair_mask])
    y_all = df["permit"].to_numpy().astype(int)

    neg_rows = np.zeros(len(df), bool)
    if rho > 0:
        unenum_ids = np.unique(pid[~enumerated & ~is_hidden & ~np.isin(pid, probe_pids)])
        k = int(round(len(unenum_ids) * rho))
        neg_ids = unenum_ids[rng.permutation(len(unenum_ids))[:k]]
        neg_rows = np.isin(pid, neg_ids)

    folds = _calib_folds(grid, vis_ids, structure, K, rng)
    p_cal = np.full(len(df), np.nan)
    for fold_ids in folds:
        in_fold = np.isin(pid, fold_ids) & visible_pair_mask
        if not in_fold.any():          # empty fold (fewer units than K)
            continue
        tr = (visible_pair_mask & ~in_fold) | neg_rows
        idx = np.flatnonzero(tr)
        if len(idx) == 0:              # nothing left to train on for this fold
            p_cal[in_fold] = 0.5       # uninformed prediction, honest o.o.f.
            continue
        m = fit_fn(grid.X[idx], y_all[idx])
        p_cal[in_fold] = predict_proba(m, grid.X[in_fold])

    # rows never assigned an out-of-fold prediction are excluded from the
    # calibration sample rather than passed on as NaN.
    cal_rows = np.flatnonzero(visible_pair_mask & np.isfinite(p_cal))
    train_idx = np.flatnonzero(visible_pair_mask | neg_rows)
    return train_idx, y_all[train_idx], p_cal[cal_rows], y_all[cal_rows]


def fit_model(X: np.ndarray, y: np.ndarray, seed: int,
              hidden_layers=(128, 128), max_iter: int = 300,
              alpha: float = 1e-3) -> MLPClassifier | float:
    # alpha (L2) is deliberately non-zero: an unregularised net saturates its
    # sigmoid, ties entitled and unentitled cells at p=1, and makes the
    # operating-point sweep (revision A) unable to separate them at any tau.
    if len(np.unique(y)) < 2:
        return float(y[0]) if len(y) else 0.0        # degenerate: constant predictor
    m = MLPClassifier(hidden_layer_sizes=hidden_layers, max_iter=max_iter, alpha=alpha,
                      random_state=seed, learning_rate_init=3e-3, batch_size=256)
    m.fit(X, y)
    return m


def predict_proba(model, X: np.ndarray) -> np.ndarray:
    if isinstance(model, float):
        return np.full(len(X), model)
    return model.predict_proba(X)[:, 1]


# ---------------------------------------------------------------------------
# 5. Clamp / ceiling  (revision C)
# ---------------------------------------------------------------------------
@dataclass
class Clamp:
    """Deterministic ceiling built ONLY from clause-level, visible information.

    Components (all optional, individually loggable):
      ownership_floor : SELF_READABLE is a specification-declared right, so a
                        subject reading their own record is never clamped down.
      basis_evidence  : a role with no visible functional evidence may not be
                        permitted outside its organizational subtree.
      tier_cap(lam)   : t_req <= max visible max_tier for that role + lam.
                        lam=None disables it.  The pilot showed lam=0 is
                        counter-productive (it cuts correct permits), so lam is
                        a swept conservatism parameter, not a constant.
      clearance       : classification/clearance axis, always available because
                        it lives outside policy_cell.  Requires spec tables.
    """
    lam: int | None = 1
    ownership_floor: bool = True
    basis_evidence: bool = True
    clearance: bool = True

    def build(self, grid: Grid, hidden: set[tuple[str, str]]) -> tuple[np.ndarray, np.ndarray]:
        """Return (allow_mask, floor_mask) over all grid rows."""
        spec, df = grid.spec, grid.df
        cell_pairs = list(zip(spec.cells["role"], spec.cells["attr"]))
        visible = spec.cells.loc[[p not in hidden for p in cell_pairs]]

        allow = np.ones(len(df), bool)
        floor = np.zeros(len(df), bool)

        if self.lam is not None:
            cap = visible.groupby("role")["max_tier"].max()
            role_cap = df["role"].map(cap).fillna(0).to_numpy() + self.lam
            allow &= df["t_req"].to_numpy() <= role_cap

        if self.basis_evidence:
            has_func = set(visible.loc[visible["basis"] == "functional", "role"])
            no_func = ~df["role"].isin(has_func).to_numpy()
            allow &= ~(no_func & (df["org_rel"] == "outside").to_numpy())

        if self.clearance and spec.role_clearance and spec.attr_classification:
            cl = df["role"].map(spec.role_clearance).fillna(0).to_numpy()
            lv = df["attr"].map(spec.attr_classification).fillna(0).to_numpy()
            allow &= lv <= cl

        if self.ownership_floor:
            floor = ((df["srel"] == "own").to_numpy()
                     & df["attr"].isin(spec.self_readable).to_numpy())
            allow |= floor
        return allow, floor

    def tag(self) -> str:
        return (f"lam={self.lam}|own={int(self.ownership_floor)}"
                f"|ev={int(self.basis_evidence)}|cl={int(self.clearance)}")


# ---------------------------------------------------------------------------
# 6. Operating points  (revision A)
# ---------------------------------------------------------------------------
@dataclass
class OperatingPoint:
    beta: float
    mode: str                  # 'oracle' (upper bound) | 'calib' (deployable)
    tau: float
    recovery: float            # on hidden oracle-permit cells
    false_permit: float        # on hidden oracle-deny cells (REALIZED)
    tier_exceed: float
    escal_load: float          # fraction of hidden cells sent to a human
    recovery_with_escal: float
    n_permit: int
    n_deny: int
    permit_pred: np.ndarray    # boolean decisions on hidden cells (for McNemar)


def _sweep_tau(p: np.ndarray, y: np.ndarray, beta: float,
               ucb_delta: float | None = None) -> float:
    """Smallest threshold whose false-permit rate on y==0 is <= beta.

    Candidates are the observed probabilities, so ties are handled exactly: if
    the model assigns the same (saturated) score to entitled and unentitled
    cells, no threshold separates them and the sweep returns an infeasible
    threshold (> 1) rather than silently admitting the ties.  Recovery is
    monotone in tau, so the smallest feasible tau is also the best one.

    ucb_delta (calibrated mode only): require the one-sided Clopper-Pearson
    (1 - delta) upper bound on the false-permit rate to be <= beta, instead of
    the raw empirical rate.  The fig1 sweep showed why this is not optional:
    with ~50-250 calibration negatives, "0 observed false permits" is
    compatible with a true rate of several percent, and picking the smallest
    tau that satisfies the *empirical* constraint overfits that noise — the
    realized hidden-region false-permit ran 4-13% against beta=1% even where
    the calibration distribution matched deployment (B1).  Under the UCB rule,
    k=0 errors certify beta only once n >= ln(1/delta)/beta negatives exist
    (~300 at beta=1%, delta=5%); smaller calibration sets return an infeasible
    threshold, and the escalation band absorbs the region — an honest answer
    instead of a silent leak.  The oracle mode keeps the empirical rule: it is
    an upper-bound reference evaluated on the target labels themselves.
    """
    neg = np.sort(p[y == 0])
    if len(neg) == 0:
        return float(p.min()) if len(p) else 0.5
    cand = np.unique(p)
    n = len(neg)
    for tau in cand:                                  # ascending
        k = n - int(np.searchsorted(neg, tau, side="left"))
        if ucb_delta is not None and ucb_delta > 0:
            bound = float(sps.beta.ppf(1 - ucb_delta, k + 1, n - k)) if k < n else 1.0
        else:
            bound = k / n
        if bound <= beta:
            return float(tau)
    return float(np.nextafter(1.0, 2.0))               # infeasible: permit nothing


def evaluate(p_hidden: np.ndarray, y_hidden: np.ndarray, tier_pred: np.ndarray | None,
             tier_true: np.ndarray, allow_hidden: np.ndarray, beta: float, mode: str,
             tau: float, tau_lo: float = 0.5) -> OperatingPoint:
    # FIX 2026-07-29: p_hidden arrives float32 from predict_proba when X is
    # float32, and NumPy value-casts the *scalar* tau to the array dtype —
    # np.float32(nextafter(1.0, 2.0)) == 1.0, so the "infeasible" sentinel
    # silently ADMITTED all saturated (p == 1.0) ties, defeating the guarantee
    # in _sweep_tau's docstring.  Promote to float64 so the sentinel permits
    # nothing and saturated cells fall into the escalation band as intended.
    p_hidden = np.asarray(p_hidden, dtype=np.float64)
    permit = (p_hidden >= tau) & allow_hidden
    pos, neg = y_hidden == 1, y_hidden == 0
    rec = float(permit[pos].mean()) if pos.any() else np.nan
    fp = float(permit[neg].mean()) if neg.any() else np.nan
    if tier_pred is not None and permit[pos].any():
        te = float((tier_pred[pos & permit] > tier_true[pos & permit]).mean())
    else:
        te = np.nan
    band = (p_hidden >= min(tau_lo, tau)) & (p_hidden < tau) & allow_hidden
    load = float(band.mean())
    rec_esc = float(((permit | band)[pos]).mean()) if pos.any() else np.nan
    return OperatingPoint(beta=beta, mode=mode, tau=tau, recovery=rec, false_permit=fp,
                          tier_exceed=te, escal_load=load, recovery_with_escal=rec_esc,
                          n_permit=int(pos.sum()), n_deny=int(neg.sum()),
                          permit_pred=permit)


def probe_metrics(p: np.ndarray, allow: np.ndarray, kinds: np.ndarray,
                  tau: float) -> dict[str, float]:
    """False-permit rate on the clause-exception probe region, per mechanism.

    Every probe row is oracle-deny by construction, so any permit here is a
    leak of a documented closure.  'generic' is the baseline: unenumerated
    deny cells carrying no clause rationale.
    """
    # FIX 2026-07-29 (r2): same float32 scalar-demotion hazard as evaluate() —
    # promote here too, or the sentinel silently admits saturated probe cells
    # (clause-closure fp columns would report leaks the fixed evaluate() no
    # longer commits).
    p = np.asarray(p, dtype=np.float64)
    permit = (p >= tau) & allow
    out = {"fp_probe_all": float(permit[kinds != "generic"].mean())
           if (kinds != "generic").any() else np.nan}
    for k in np.unique(kinds):
        m = kinds == k
        out[f"fp_pk_{k}"] = float(permit[m].mean()) if m.any() else np.nan
    return out


# ---------------------------------------------------------------------------
# 7. Statistics
# ---------------------------------------------------------------------------
def mcnemar(b: int, c: int, exact_below: int = 25) -> tuple[float, float]:
    """Return (statistic, p) for discordant counts b, c."""
    n = b + c
    if n == 0:
        return 0.0, 1.0
    if n < exact_below:
        p = float(sps.binomtest(min(b, c), n, 0.5).pvalue)
        return float(min(b, c)), p
    stat = (abs(b - c) - 1) ** 2 / n
    return float(stat), float(sps.chi2.sf(stat, 1))


def holm(pvals: Sequence[float]) -> np.ndarray:
    p = np.asarray(pvals, float)
    m = len(p)
    order = np.argsort(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj


def mean_ci(vals: Iterable[float], conf: float = 0.95) -> tuple[float, float, float]:
    v = np.asarray([x for x in vals if np.isfinite(x)], float)
    if len(v) == 0:
        return np.nan, np.nan, np.nan
    m = v.mean()
    if len(v) < 2:
        return m, np.nan, np.nan
    se = v.std(ddof=1) / np.sqrt(len(v))
    h = se * sps.t.ppf(0.5 + conf / 2, len(v) - 1)
    return m, m - h, m + h
