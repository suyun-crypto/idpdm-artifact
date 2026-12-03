import csv, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
rows = list(csv.DictReader(open(sys.argv[1]))); nok = int(sys.argv[2])
k = [int(r["k"]) for r in rows]; g = lambda c: [int(r[c]) for r in rows]
B, O, A = "#2a78d6", "#eb6834", "#1baf7a"; ink, mute = "#0b0b0b", "#52514e"
plt.rcParams.update({"font.size": 7.5, "font.family": "serif", "axes.edgecolor": mute, "axes.linewidth": 0.6, "xtick.color": mute, "ytick.color": mute, "pdf.fonttype": 42})
fig, ax = plt.subplots(1, 2, figsize=(7.0, 2.25))
xs = list(range(len(k)))
a = ax[0]
a.axhline(nok, color=mute, lw=1.0, ls=(0, (1, 2))); a.text(len(k) - 1, nok + 7, "no small-group rule (%d)" % nok, ha="right", va="bottom", color=ink, fontsize=7)
a.plot(xs, g("e10_exceed_B_S2"), color=O, lw=1.6, ls="--", marker="s", ms=3.5, label="standalone rule only")
a.plot(xs, g("e10_exceed_A_S2"), color=B, lw=1.6, marker="o", ms=3.5, label="full engine")
a.set_ylabel("sessions exposing an\nindividual salary (of 1,630)"); a.set_ylim(-12, 350)
a.set_title("(a) Exposure: unit total, then subset total", fontsize=8, loc="left", color=ink)
a.legend(frameon=False, loc="center right", fontsize=7, handlelength=2.6)
b = ax[1]
pa = [100 * v / int(r["e14_sessions"]) for v, r in zip(g("e14_subset_answered_A_S1"), rows)]
pb = [100 * v / int(r["e10_sessions"]) for v, r in zip(g("e10_subset_answered_A_S1"), rows)]
b.plot(xs, pa, color=A, lw=1.6, marker="^", ms=3.8, label="units of 10 or more members")
b.plot(xs, pb, color=B, lw=1.6, ls="--", marker="o", ms=3.5, label="units of 6 to 7 members")
b.set_ylabel("subset queries answered (%)"); b.set_ylim(-4, 108)
b.set_title("(b) Availability: subset queries answered", fontsize=8, loc="left", color=ink)
b.legend(frameon=False, loc="center right", fontsize=7, handlelength=2.6)
for x in ax:
    x.set_xticks(xs); x.set_xticklabels(k); x.set_xlabel("threshold $k$"); x.grid(axis="y", color="#e4e3df", lw=0.5); x.set_axisbelow(True)
    for s in ("top", "right"): x.spines[s].set_visible(False)
    i5 = k.index(5); x.axvline(i5, color=mute, lw=0.5, ls=":"); 
ax[0].text(k.index(5) + 0.12, 232, "$k{=}5$", color=mute, fontsize=7); ax[1].text(k.index(5) - 0.12, 22, "$k{=}5$", color=mute, fontsize=7, ha="right")
fig.tight_layout(w_pad=2.0); fig.savefig(sys.argv[3]); fig.savefig(sys.argv[3].replace(".pdf", ".png"), dpi=170)
