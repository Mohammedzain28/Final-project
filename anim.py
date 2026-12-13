"""Generate a GIF visualizing the chair-line flow (requires matplotlib and Pillow)."""

from __future__ import annotations

import random

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import Circle, FancyBboxPatch

PARTS = ("seat", "backrest", "legs", "fasteners")
COLORS = {
    "seat": "#60a5fa",
    "backrest": "#c084fc",
    "legs": "#34d399",
    "fasteners": "#fb923c",
    "chair": "#fbbf24",
}
LANE_Y = {"seat": 7.5, "backrest": 6.0, "legs": 4.5, "fasteners": 3.0}
X_MAKER, X_QC, X_BIN = 1.5, 3.8, 6.0
X_ASSEMBLY, X_FINAL, X_PACK, X_SHIPPED = 8.5, 10.5, 12.5, 14.5
CHAIR_Y = 5.25
SPEED = 0.18
FRAMES = 300


fig, ax = plt.subplots(figsize=(12, 6), dpi=85)
fig.patch.set_facecolor("#f8fafc")
ax.set_facecolor("#f8fafc")
ax.set_xlim(0, 16)
ax.set_ylim(1.7, 9.2)
ax.axis("off")
ax.set_title("Chair Production Line", fontsize=18, weight="bold", color="#172033")


def station(x: float, y: float, label: str, color: str = "#e2e8f0") -> None:
    box = FancyBboxPatch(
        (x - 0.65, y - 0.36),
        1.3,
        0.72,
        boxstyle="round,pad=0.05",
        facecolor=color,
        edgecolor="#475569",
        linewidth=1,
        zorder=2,
    )
    ax.add_patch(box)
    ax.text(x, y, label, ha="center", va="center", fontsize=8, weight="bold", zorder=3)


for part, y in LANE_Y.items():
    station(X_MAKER, y, f"Make\n{part}", "#dbeafe")
    station(X_QC, y, "Quality\ncheck", "#e0f2fe")
    station(X_BIN, y, "Parts\nbin", "#fef3c7")
    ax.plot([X_MAKER + 0.65, X_BIN - 0.65], [y, y], color="#94a3b8", zorder=1)
    ax.plot([X_BIN + 0.65, X_ASSEMBLY - 0.65], [y, CHAIR_Y], color="#94a3b8", zorder=1)
station(X_ASSEMBLY, CHAIR_Y, "Assemble", "#ffedd5")
station(X_FINAL, CHAIR_Y, "Final QC", "#e0f2fe")
station(X_PACK, CHAIR_Y, "Package", "#dcfce7")
station(X_SHIPPED, CHAIR_Y, "Shipped", "#d1fae5")
for left, right in ((X_ASSEMBLY, X_FINAL), (X_FINAL, X_PACK), (X_PACK, X_SHIPPED)):
    ax.annotate("", (right - 0.68, CHAIR_Y), (left + 0.68, CHAIR_Y),
                arrowprops={"arrowstyle": "->", "color": "#64748b"})

status_text = ax.text(
    8, 2.1, "", ha="center", fontsize=10, weight="bold", color="#334155"
)
items: list[dict] = []
bins = {part: 0 for part in PARTS}
made = {part: 0 for part in PARTS}
rejected = 0
shipped = 0
spawn = {part: random.randint(0, 14) for part in PARTS}
artists = []
shipped_marks = []
rng = random.Random(42)
arrivals = 0


def update(_frame: int):
    global arrivals, rejected, shipped
    for artist in artists:
        artist.remove()
    artists.clear()

    for part in PARTS:
        spawn[part] -= 1
        if spawn[part] <= 0:
            made[part] += 1
            items.append(
                {
                    "part": part,
                    "x": X_MAKER,
                    "y": LANE_Y[part],
                    "stage": "qc",
                    "defective": rng.random() < 0.06,
                }
            )
            spawn[part] = rng.randint(24, 40)

    remove = []
    for item in items:
        if item["stage"] == "qc":
            item["x"] += SPEED
            if item["x"] >= X_QC:
                item["stage"] = "reject" if item["defective"] else "bin"
        elif item["stage"] == "bin":
            item["x"] += SPEED
            if item["x"] >= X_BIN:
                bins[item["part"]] += 1
                remove.append(item)
        elif item["stage"] == "reject":
            item["y"] -= SPEED
            if item["y"] < 2:
                rejected += 1
                remove.append(item)
        elif item["stage"] == "assembly":
            dx, dy = X_ASSEMBLY - item["x"], CHAIR_Y - item["y"]
            distance = (dx * dx + dy * dy) ** 0.5
            if distance <= SPEED:
                arrivals += 1
                remove.append(item)
            elif distance:
                item["x"] += SPEED * dx / distance
                item["y"] += SPEED * dy / distance
        elif item["stage"] in ("to_final", "to_pack", "to_shipped"):
            item["x"] += SPEED
            if item["stage"] == "to_final" and item["x"] >= X_FINAL:
                if item["defective"]:
                    rejected += 1
                    remove.append(item)
                else:
                    item["stage"] = "to_pack"
            elif item["stage"] == "to_pack" and item["x"] >= X_PACK:
                item["stage"] = "to_shipped"
            elif item["stage"] == "to_shipped" and item["x"] >= X_SHIPPED:
                shipped += 1
                dot = Circle(
                    (X_SHIPPED - 0.45 + ((shipped - 1) % 4) * 0.22,
                     8.2 - ((shipped - 1) // 4) % 4 * 0.22),
                    0.08,
                    color=COLORS["chair"],
                    zorder=4,
                )
                ax.add_patch(dot)
                shipped_marks.append(dot)
                remove.append(item)

    for item in remove:
        if item in items:
            items.remove(item)

    in_flight = any(item["stage"] == "assembly" for item in items)
    if not in_flight and all(bins[part] > 0 for part in PARTS):
        for part in PARTS:
            bins[part] -= 1
            items.append(
                {
                    "part": part,
                    "x": X_BIN,
                    "y": LANE_Y[part],
                    "stage": "assembly",
                    "defective": False,
                }
            )

    if arrivals >= len(PARTS):
        arrivals -= len(PARTS)
        items.append(
            {
                "part": "chair",
                "x": X_ASSEMBLY + 0.65,
                "y": CHAIR_Y,
                "stage": "to_final",
                "defective": rng.random() < 0.03,
            }
        )

    for item in items:
        circle = Circle(
            (item["x"], item["y"]),
            0.13 if item["part"] != "chair" else 0.17,
            facecolor=COLORS[item["part"]],
            edgecolor="#334155",
            linewidth=0.7,
            zorder=5,
        )
        ax.add_patch(circle)
        artists.append(circle)

    made_text = "   ".join(f"{part}: {made[part]}" for part in PARTS)
    status_text.set_text(
        f"Components made  {made_text}      Rejected: {rejected}      Chairs shipped: {shipped}"
    )
    return [status_text, *artists, *shipped_marks]


def main() -> None:
    animation = FuncAnimation(fig, update, frames=FRAMES, interval=50, blit=False)
    output = "chair_production_line.gif"
    animation.save(output, writer=PillowWriter(fps=20))
    print(f"Saved animation to {output}")


if __name__ == "__main__":
    main()
