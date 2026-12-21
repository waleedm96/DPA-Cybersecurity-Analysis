"""Charts for the Part 3 notebook. They take small pandas tables made in the notebook and save PNG files."""

from pathlib import Path

import matplotlib.pyplot as plt

# Colours: grey for the other hosts, one colour per kind of host we point at.
OTHER = "#b8b8b8"
NORMAL = "#8c8c8c"
VICTIM = "#257de0"
ATTACK = "#f47230"
SERVICE = "#00b894"
TEXT = "#191919"
MUTED = "#666666"

plt.rcParams.update({
    "font.size": 13, "axes.edgecolor": "#cccccc", "axes.labelcolor": TEXT, "axes.titlesize": 14,
    "axes.titleweight": "bold", "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": "#eeeeee", "grid.linewidth": 0.8,
    "axes.axisbelow": True, "legend.frameon": False,
})


def _save(fig, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def _label(ax, x, y, text, dx=8, dy=0):
    ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", fontsize=12, color=TEXT,
                va="center")


def important_hosts(hosts, victim, attackers, services, path):
    """Links against flows for every host: (a) received, (b) sent. Both axes use a log scale."""
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4.2))
    for ax, links, flows, title in [(left, "inDegree", "flows_in", "(a) Received"),
                                    (right, "outDegree", "flows_out", "(b) Sent")]:
        data = hosts[(hosts[links] > 0) & (hosts[flows] > 0)]
        ax.scatter(data[links], data[flows], s=6, color=OTHER, alpha=0.45, linewidths=0, label="other hosts")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlabel("links (hosts it talks to)")
        ax.set_ylabel(f"flows {'received' if flows == 'flows_in' else 'sent'}")
        ax.set_title(title, loc="left")

    rows = hosts.set_index("id")
    for host in services:
        if host in rows.index:
            r = rows.loc[host]
            left.scatter(r["inDegree"], r["flows_in"], s=60, color=SERVICE, edgecolors="white", linewidths=1.5,
                         zorder=3, label="network services" if host == services[0] else None)
            _label(left, r["inDegree"], r["flows_in"], host)
    r = rows.loc[victim]
    left.scatter(r["inDegree"], r["flows_in"], s=70, color=VICTIM, edgecolors="white", linewidths=1.5,
                 zorder=4, label="victim")
    _label(left, r["inDegree"], r["flows_in"], f"victim {victim}", dy=-12)

    sent = rows.loc[[a for a in attackers if a in rows.index]]
    right.scatter(sent["outDegree"], sent["flows_out"], s=60, color=ATTACK, edgecolors="white", linewidths=1.5,
                  zorder=3, label="attackers")
    _label(right, sent["outDegree"].max(), sent["flows_out"].median(), f"{len(sent)} attackers (1 link each)")

    left.legend(loc="lower right", fontsize=11, markerscale=1)
    right.legend(loc="lower right", fontsize=11, markerscale=1)
    fig.tight_layout()
    return _save(fig, path)


def periods_change(summary, heavy_senders, victim_flows, path):
    """Normal against attack period: (a) shape of the graph, (b) fan-in, (c) flows received by the victim."""
    names = list(summary.columns)
    short = [n.split(" (")[0] + "\n" + n.split("(")[1].split("-")[0] for n in names]   # e.g. "attack\n10:12"
    colours = [ATTACK if "attack" in n else NORMAL for n in names]
    fig, axes = plt.subplots(1, 3, figsize=(12.5, 4.2), gridspec_kw={"width_ratios": [1.45, 1, 1]})

    # (a) each measure divided by its value in the first normal period
    ax = axes[0]
    measures = [("hosts", "hosts"), ("edges", "edges"), ("reciprocal_edges_%", "reciprocal\nedges"),
                ("flows", "flows")]
    base = summary[names[0]]
    top = 1.0
    for offset, name in [(-0.12, names[1]), (0.12, names[2])]:
        values = [summary.loc[m, name] / base[m] for m, _ in measures]
        colour = ATTACK if "attack" in name else NORMAL
        top = max(top, *values)
        ax.scatter([i + offset for i in range(len(measures))], values, s=60, color=colour, zorder=3,
                   edgecolors="white", linewidths=1.5, label=name)
        if "attack" in name:
            ax.annotate(f"x{values[-1]:.2f}", (len(measures) - 1 + offset, values[-1]), xytext=(-42, 0),
                        textcoords="offset points", fontsize=12, color=TEXT, va="center")
    ax.axhline(1, color=MUTED, linewidth=1, linestyle="--", zorder=1)
    ax.set_xticks(range(len(measures)), [label for _, label in measures])
    ax.set_ylim(0.5, top * 1.2)
    ax.set_ylabel("compared with 09:00-10:05")
    ax.set_title("(a) Shape of the graph", loc="left")
    ax.legend(loc="upper left", fontsize=11)

    # (b) the most outside hosts that send heavy edges to one host
    ax = axes[1]
    values = [heavy_senders[n] for n in names]
    bars = ax.bar(range(len(names)), values, color=colours, width=0.6)
    ax.bar_label(bars, padding=2, fontsize=12, color=TEXT)
    ax.set_xticks(range(len(names)), short, fontsize=11)
    ax.set_ylabel("outside hosts")
    ax.set_ylim(0, max(values) * 1.25)
    ax.set_title("(b) Fan-in to one host", loc="left")

    # (c) flows received by the victim (log scale)
    ax = axes[2]
    values = [victim_flows.get(n) for n in names]
    values = [0 if v is None or v != v else v for v in values]   # no edge in a period gives NaN
    bars = ax.bar(range(len(names)), [v if v > 0 else 0 for v in values], color=colours, width=0.6)
    ax.set_yscale("log")
    ax.set_ylim(1, max(values) * 8)
    for i, v in enumerate(values):
        ax.text(i, v * 1.3 if v > 0 else 1.5, f"{v:,.0f}" if v > 0 else "no flows", ha="center", va="bottom",
                fontsize=12, color=TEXT)
    ax.set_xticks(range(len(names)), short, fontsize=11)
    ax.set_ylabel("flows received")
    ax.set_title("(c) Victim", loc="left")

    fig.tight_layout()
    return _save(fig, path)
