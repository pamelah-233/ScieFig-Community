"""Render Figures 1–4 from the study workspace."""
from __future__ import annotations
import os

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _bootstrap import DATASETS_DIR, RESULTS_DIR, init_sciefig_readonly

init_sciefig_readonly()

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.gridspec as gridspec
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np
import tifffile
from scipy import ndimage as ndi
from skimage.feature import peak_local_max
from skimage.filters import threshold_li, threshold_otsu

from _bootstrap import STUDY as SR
V3_SD = SR / "v3" / "source_data"
V3_OV = V3_SD / "overlays_v3"
V4_SD = SR / "v4" / "source_data"
V5 = SR / "v5"
V5_SD = V5 / "source_data"
OUT_MAIN = V5 / "figures" / "main"
OUT_MAIN.mkdir(parents=True, exist_ok=True)
OLD_OV = RESULTS_DIR / "jcsm_new_competitors" / "overlays"
REGEN_OV = RESULTS_DIR / "jcsm_regen_sbiad1497_autoscale" / "overlays"


PAL = {
    "sf":    ("#AF315B", "#F7E3EB"),  # ScieFig primary berry
    "sf2":   ("#7A1D3D", "#EED2DE"),  # ScieFig secondary dark berry (e.g. DAPI v1 vs cyto3 route)
    "cpsam": ("#426C9E", "#E2ECF6"),  # Cellpose-SAM steel blue
    "mj2":   ("#80749C", "#ECE9F4"),  # MuscleJ2 muted violet
    "mt":    ("#A46C47", "#F4EAE3"),  # Myotally V1 warm ochre
    "mp":    ("#B78A39", "#F7F0DF"),  # MyoPath amber-gold
    "mf":    ("#688D9C", "#E6EFF2"),  # MyoFuse slate-cyan
    "cls":   ("#7A8490", "#ECEFF2"),  # Classical / Otsu-WS neutral gray
    "red":   ("#C93B2B", "#FBE4E1"),  # Fragmentation / alert accent
}
HE_OUTLINE_RGB = (26, 58, 131)
SF_OV_RGB = (245, 72, 132)       # Berry fluorescence overlay
C_TEXT = "#20272D"
C_SUB  = "#57616D"
C_GRID = "#E1E5E8"

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "DejaVu Sans"],
    "axes.edgecolor": C_TEXT,
    "axes.linewidth": 1.0,
    "axes.labelcolor": C_TEXT,
    "axes.labelsize": 7.8,
    "axes.titlesize": 8.3,
    "axes.titleweight": "bold",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "xtick.color": C_TEXT,
    "ytick.color": C_TEXT,
    "xtick.labelsize": 7.0,
    "ytick.labelsize": 7.0,
    "xtick.major.width": 1.0,
    "ytick.major.width": 1.0,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none",
})


def panel_lbl(ax, letter: str, dx: float = -0.14, dy: float = 1.07):
    ax.text(dx, dy, letter, transform=ax.transAxes, fontsize=11.0, fontweight="bold",
            color=C_TEXT, va="bottom", ha="left")


def norm_u8(arr: np.ndarray, lo: float = 1.0, hi: float = 99.5) -> np.ndarray:
    f = arr.astype(np.float32)
    a, b = np.percentile(f, [lo, hi])
    return np.clip((f - a) / max(b - a, 1e-6) * 255.0, 0, 255).astype(np.uint8)


def overlay_gray_labels(gray_u8: np.ndarray, lbl: np.ndarray, rgb_col: tuple[int, int, int], alpha: float = 0.22, thick: int = 2) -> np.ndarray:
    out = np.stack([gray_u8] * 3, axis=-1).astype(np.float32)
    fg = lbl > 0
    col = np.array(rgb_col, dtype=np.float32)
    out[fg] = out[fg] * (1.0 - alpha) + col * alpha
    gx = np.abs(np.diff(lbl, axis=1, prepend=lbl[:, :1])) > 0
    gy = np.abs(np.diff(lbl, axis=0, prepend=lbl[:1, :])) > 0
    edge = (gx | gy) & fg
    if thick > 1:
        edge = cv2.dilate(edge.astype(np.uint8), np.ones((thick, thick), np.uint8)) > 0
    out[edge] = col
    return np.clip(out, 0, 255).astype(np.uint8)


def overlay_he_rgb(rgb_u8: np.ndarray, lbl: np.ndarray, rgb_col: tuple[int, int, int], shard_px: int = 0) -> np.ndarray:
    out = rgb_u8.copy().astype(np.float32)
    fg = lbl > 0
    gx = np.abs(np.diff(lbl, axis=1, prepend=lbl[:, :1])) > 0
    gy = np.abs(np.diff(lbl, axis=0, prepend=lbl[:1, :])) > 0
    edge = cv2.dilate(((gx | gy) & fg).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    out[edge] = np.array(rgb_col, dtype=np.float32)
    if shard_px > 0 and fg.any():
        cnts = np.bincount(lbl.ravel())
        small_ids = np.where((cnts > 0) & (cnts < shard_px))[0]
        small_ids = small_ids[small_ids > 0]
        if len(small_ids):
            sm = np.isin(lbl, small_ids)
            out[sm] = out[sm] * 0.45 + np.array([215.0, 55.0, 45.0]) * 0.55
    return np.clip(out, 0, 255).astype(np.uint8)


def draw_scalebar(ax, img_h: int, bar_px: int, text: str, dark: bool = False):
    x0 = max(10, int(bar_px * 0.12))
    y0 = img_h - max(14, int(img_h * 0.05))
    col = C_TEXT if dark else "white"
    bg = "white" if dark else "#111827"
    ax.add_patch(patches.Rectangle((x0 - 4, y0 - 15), bar_px + 8, 22, fc=bg, ec="none", alpha=0.78))
    ax.plot([x0, x0 + bar_px], [y0, y0], color=col, lw=2.2, solid_capstyle="butt")
    ax.text(x0 + bar_px / 2, y0 - 4, text, color=col, fontsize=6.4, fontweight="bold", ha="center", va="bottom")


def spns1_bar(ax, x_pos, heights, strokes, fills, *, yerr=None, width=0.56, scatter_lists=None, markers=None):
    rng = np.random.default_rng(7)
    for i, (x, h, st, fl) in enumerate(zip(x_pos, heights, strokes, fills)):
        ax.bar(x, h, width=width, facecolor=fl, edgecolor=st, linewidth=1.2, zorder=2)
        if yerr is not None:
            ye = yerr[i] if np.ndim(yerr) == 1 else [[yerr[0][i]], [yerr[1][i]]]
            ax.errorbar(x, h, yerr=ye, fmt="none", ecolor=C_TEXT, elinewidth=1.0, capsize=2.8, capthick=1.0, zorder=4)
        if scatter_lists is not None and scatter_lists[i] is not None:
            pts = np.asarray(scatter_lists[i], dtype=float)
            jit = rng.uniform(-width * 0.24, width * 0.24, size=len(pts))
            mk = markers[i] if markers else "o"
            ax.scatter(x + jit, pts, s=16, facecolor=st, edgecolor="white", linewidth=0.55, marker=mk, zorder=5, alpha=0.92)


from matplotlib.offsetbox import AnnotationBbox, HPacker, TextArea


def draw_colored_legend_strip(ax, x_ax: float, y_ax: float, segments: list[tuple[str, str]], fontsize: float = 6.1) -> None:
    """Draw a single centered rounded pill outside an axis where each text segment carries its exact matching color."""
    boxes = []
    for idx, (txt, col) in enumerate(segments):
        if idx > 0:
            boxes.append(TextArea("   |   ", textprops=dict(color="#94A3B8", fontsize=fontsize, fontweight="bold")))
        boxes.append(TextArea(txt, textprops=dict(color=col, fontsize=fontsize, fontweight="bold")))
    pack = HPacker(children=boxes, align="center", pad=0, sep=0)
    ab = AnnotationBbox(
        pack, (x_ax, y_ax), xycoords=ax.transAxes, box_alignment=(0.5, 1.0),
        frameon=True, pad=0.30,
        bboxprops=dict(boxstyle="round,pad=0.25", fc="#F8FAFC", ec=C_GRID, lw=0.8),
        annotation_clip=False,
    )
    ax.add_artist(ab)


def save_v5(fig, stem: str):
    fig.savefig(OUT_MAIN / f"{stem}.png", dpi=300)
    fig.savefig(OUT_MAIN / f"{stem}.pdf", dpi=300)
    fig.savefig(OUT_MAIN / f"{stem}.svg")
    plt.close(fig)
    kb = (OUT_MAIN / f"{stem}.png").stat().st_size / 1024.0
    print(f"  [SAVED] main/{stem}.{{png,pdf,svg}} ({kb:.0f} KB)", flush=True)


# ==============================================================================

# ==============================================================================
def build_fig1():
    fig = plt.figure(figsize=(11.4, 13.6), dpi=300, facecolor="white")
    gs = gridspec.GridSpec(4, 1, height_ratios=[0.95, 0.72, 0.72, 1.15], hspace=0.40, left=0.075, right=0.98, top=0.965, bottom=0.045)

    bib = json.loads((V4_SD / "pubmed_muscle_trends.json").read_text(encoding="utf-8"))
    with (V4_SD / "annual.csv").open(encoding="utf-8-sig") as f:
        ann = list(csv.DictReader(f))

    # Row 1: a (Annual PubMed growth) | b (PMC 2021-2025 quantitative assay mentions)
    r1 = gridspec.GridSpecFromSubplotSpec(1, 2, subplot_spec=gs[0], width_ratios=[1.12, 1.25], wspace=0.30)
    axA = fig.add_subplot(r1[0])
    yrs = [int(r["year"]) for r in ann]
    m_cnt = [int(r["muscle"]) for r in ann]
    d_cnt = [int(r["disease_repair"]) for r in ann]
    axA.plot(yrs, m_cnt, "-o", color=PAL["sf"][0], lw=2.0, ms=3.5, label="Skeletal muscle (3.42×)")
    axA.fill_between(yrs, m_cnt, color=PAL["sf"][1], alpha=0.45)
    axA.plot(yrs, d_cnt, "--s", color=PAL["cpsam"][0], lw=1.8, ms=3.2, label="Wasting & repair (9.92×)")
    axA.text(2025, m_cnt[-1] + 350, f"{m_cnt[-1]:,}", ha="right", fontsize=6.6, fontweight="bold", color=PAL["sf"][0])
    axA.text(2024.5, d_cnt[-1] + 350, f"{d_cnt[-1]:,}", ha="right", fontsize=6.5, fontweight="bold", color=PAL["cpsam"][0])
    axA.set_xticks([2005, 2010, 2015, 2020, 2025])
    axA.set_xlim(2004.5, 2025.8); axA.set_ylim(0, 12200)
    axA.set_xlabel("Publication Year"); axA.set_ylabel("Annual PubMed Articles")
    axA.set_title("Annual PubMed Skeletal Muscle Research (2005–2025)", fontsize=8.0)
    axA.legend(loc="upper left", fontsize=6.5, frameon=False)
    panel_lbl(axA, "a", dx=-0.16, dy=1.06)

    axB = fig.add_subplot(r1[1])
    posB = axB.get_position()
    axB.set_position([posB.x0 + 0.055, posB.y0, posB.width - 0.055, posB.height])
    pmc_items = [
        ("≥1 Quantitative Assay", 50.7, PAL["sf"]),
        ("Myotubes / Fusion", 23.3, PAL["sf"]),
        ("Satellite Cells (MuSC)", 22.0, PAL["cpsam"]),
        ("CSA / MinFeret", 21.3, PAL["cpsam"]),
        ("ImageJ / Fiji Mentioned", 17.4, PAL["mp"]),
        ("Regeneration Assay", 16.1, PAL["mj2"]),
        ("H&E Histology", 14.3, PAL["mt"]),
        ("Laminin / Membrane IF", 12.0, PAL["mf"]),
    ]
    yb = np.arange(len(pmc_items))
    for i, (lbl, val, col) in enumerate(pmc_items):
        axB.barh(i, val, height=0.62, fc=col[1], ec=col[0], lw=1.1)
        axB.text(val + 1.0, i, f"{val:.1f}%", va="center", ha="left", fontsize=6.4, fontweight="bold", color=col[0])
    axB.set_yticks(yb); axB.set_yticklabels([x[0] for x in pmc_items], fontsize=6.5)
    axB.invert_yaxis(); axB.set_xlim(0, 62)
    axB.set_xlabel("Share of 25,136 PMC Muscle Articles (%)")
    axB.set_title("Imaging & Morphometry Mentions (PMC 2021–2025)", fontsize=8.0)
    panel_lbl(axB, "b", dx=-0.28, dy=1.06)

    # Row 2 (c): 5 representative skeletal muscle imaging tasks (real images from verified benchmarks)
    gC = gridspec.GridSpecFromSubplotSpec(1, 5, subplot_spec=gs[1], wspace=0.05)
    sfd = np.load(OLD_OV / "sciefig_ref_overlays.npz")
    pl_lam = norm_u8(sfd["wu3_plane"])
    he_rgb = sfd["he_rgb"]
    musc_im = norm_u8(np.load(OLD_OV / "musc_96h_cpsam.npz")["image"])
    tf_im = norm_u8(np.load(OLD_OV / "truefad_0305_cpsam.npz")["image"])
    m24_im = norm_u8(tifffile.imread(str(DATASETS_DIR / "jcsm_myofuse_zenodo14731491/Training Images MyoFuse v1.0.0/Images/M_24.tif")))

    def _center(im, frac=0.55):
        h, w = im.shape[:2]
        s = int(min(h, w) * frac)
        y0, x0 = (h - s) // 2, (w - s) // 2
        return im[y0 : y0 + s, x0 : x0 + s]

    tasks = [
        ("Laminin IF (CSA)", np.stack([_center(pl_lam)] * 3, axis=-1)),
        ("Mouse H&E (Boundary)", _center(he_rgb)),
        ("Primary MuSC (BF)", np.stack([_center(musc_im)] * 3, axis=-1)),
        ("Crossing Tubes (BF)", np.stack([_center(tf_im)] * 3, axis=-1)),
        ("MyHC Fusion (IF)", np.stack([_center(m24_im)] * 3, axis=-1)),
    ]
    for i, (tit, img) in enumerate(tasks):
        ax = fig.add_subplot(gC[i])
        ax.imshow(img); ax.set_title(tit, fontsize=7.0, fontweight="bold", color=C_TEXT, pad=3)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if i == 0:
            panel_lbl(ax, "c", dx=-0.06, dy=1.14)

    # Row 3 (d): ScieFig v1.3.0 Three-Layer Adaptation Architecture
    axD = fig.add_subplot(gs[2]); axD.axis("off")
    stages = [
        ("1. Calibrated Input", "TIFF · OME-TIFF · .czi\nNative μm/px lock", PAL["cls"]),
        ("2. Model Adaptation", "3 lightweight CNNs (26.6 MB)\n0.07–1.12% L2 + cyto3", PAL["cpsam"]),
        ("3. Scale & Artifact QC", "Blind EDT [48–155 px]\nHigh-BG · Void guard · 1.5×", PAL["mp"]),
        ("4. Geometry & Nuclei", "0 MB CPU he_refined\nRim-Path · Body-Edge r10/R", PAL["mj2"]),
        ("5. Workflow & Proof", "Bio-unit replicate lock\nNative .sfig PDF/SVG", PAL["sf"]),
    ]
    for i, (t, b, (st, fl)) in enumerate(stages):
        x = 0.008 + i * 0.20
        axD.add_patch(patches.FancyBboxPatch((x, 0.14), 0.178, 0.70, boxstyle="round,pad=0.015,rounding_size=0.02",
                                             fc=fl, ec=st, lw=1.25, transform=axD.transAxes))
        axD.text(x + 0.089, 0.63, t, transform=axD.transAxes, ha="center", va="center", fontsize=7.4, fontweight="bold", color=st)
        axD.text(x + 0.089, 0.33, b, transform=axD.transAxes, ha="center", va="center", fontsize=6.3, color=C_TEXT, linespacing=1.26)
        if i < 4:
            axD.annotate("", xy=(x + 0.197, 0.49), xytext=(x + 0.180, 0.49), xycoords=axD.transAxes,
                         arrowprops=dict(arrowstyle="-|>,head_length=0.4,head_width=0.22", color=C_TEXT, lw=1.1))
    axD.text(0.50, 0.94, "ScieFig v1.3.0 Three-Layer Adaptation: Lightweight Model Adaptation · Algorithmic Physical Guards · Integrated Workflow",
             transform=axD.transAxes, ha="center", va="center", fontsize=7.95, fontweight="bold", color=C_TEXT)
    panel_lbl(axD, "d", dx=-0.055, dy=0.96)


    r4 = gridspec.GridSpecFromSubplotSpec(1, 2, subplot_spec=gs[3], width_ratios=[1.22, 1.18], wspace=0.20)
    axE = fig.add_subplot(r4[0])
    posE = axE.get_position()
    axE.set_position([posE.x0 + 0.085, posE.y0, posE.width - 0.085, posE.height])
    tools = ["ScieFig\nv1.3.0", "Cellpose-\nSAM '25", "MuscleJ2\n'23", "MyoPath\n'26", "AI-Myotally\n'26*", "MyoFuse\n'26"]
    caps = ["Laminin IF CSA", "Transverse H&E", "Body-Edge CNF% (IF+H&E)", "Myotube Fusion",
            "Brightfield MuSCs", "Crossing BF Tubes", "Blind Scale / BG QC", "Specimen Stats + Fig", "Open Weights + Code"]
    mat = np.array([
        [2, 1, 2, 0, 1, 0], [2, 1, 0, 2, 0, 0], [2, 1, 1, 1, 1, 0], [2, 0, 0, 0, 0, 2],
        [2, 1, 0, 0, 0, 0], [2, 0, 0, 0, 0, 0], [2, 0, 0, 0, 0, 0], [2, 0, 0, 0, 1, 0], [2, 2, 2, 2, 0, 2],
    ])
    axE.set_xlim(-0.5, 5.5); axE.set_ylim(-0.5, 8.5); axE.invert_yaxis()
    axE.axvspan(-0.46, 0.46, color=PAL["sf"][1], alpha=0.65, zorder=0)
    for r in range(9):
        if r % 2 == 1:
            axE.axhspan(r - 0.5, r + 0.5, color="#F8FAFC", zorder=0)
        for c in range(6):
            v = mat[r, c]
            if v == 2:
                axE.scatter(c, r, s=68, facecolor=PAL["sf"][0] if c == 0 else "#334155", edgecolor="none", zorder=3)
            elif v == 1:
                axE.scatter(c, r, s=68, facecolor=PAL["mp"][1], edgecolor=PAL["mp"][0], lw=1.3, zorder=3)
            else:
                axE.text(c, r, "–", ha="center", va="center", color="#CBD5E1", fontsize=10, fontweight="bold")
    axE.set_xticks(range(6)); axE.set_xticklabels(tools, fontsize=6.1, fontweight="bold"); axE.xaxis.tick_top()
    axE.set_yticks(range(9)); axE.set_yticklabels(caps, fontsize=6.6)
    axE.tick_params(length=0)
    for sp in axE.spines.values():
        sp.set_visible(False)
    axE.set_title("2023–2026 Platform Capability Matrix (● Native  ○ Partial)", fontsize=7.8, pad=22)
    panel_lbl(axE, "e", dx=-0.38, dy=1.13)

    axF = fig.add_subplot(r4[1]); axF.axis("off")
    axF.set_title("Core Deterministic Rules & Software Safeguards", fontsize=7.9)
    rules = [
        ("Blind EDT Scale", r"$d^* = \mathrm{clip}(2\cdot\mathrm{median}(\mathrm{EDT}_{\mathrm{peaks}}(\neg M_{\mathrm{wall}})),\,48,\,115/155\ \mathrm{px})$"),
        ("High-BG Guard", r"If $f_{\mathrm{wall}}(\mathrm{Otsu}) > 0.35 \rightarrow$ fallback $d = 85\ \mathrm{px}$"),
        ("H&E Boundary", r"H&E v1 + void guard ($\leq 42$) + conditional $1.5\times$ eosin rescue"),
        ("Body-Edge CNF%", r"Central if $r_{10}/R > 0.20$; overlap $<0.15$ or multi-fiber $\rightarrow$ QC queue"),
        ("Rim-Path DP", r"Bilateral phase trace (offset 4–40 px, support $\geq 0.60$, overlap allowed)"),
        ("Fusion Index", r"Syncytial $\geq 2$ nuclei per MyHC+ myotube; hole-bridging & ambiguity lock"),
    ]
    yy = 0.89
    axF.plot([0.0, 1.0], [0.97, 0.97], color=C_TEXT, lw=1.2, transform=axF.transAxes)
    axF.plot([0.0, 1.0], [0.03, 0.03], color=C_TEXT, lw=1.2, transform=axF.transAxes)
    for k, v in rules:
        axF.text(0.01, yy, k, transform=axF.transAxes, fontsize=6.8, fontweight="bold", color=PAL["sf"][0], va="top")
        axF.text(0.28, yy, v, transform=axF.transAxes, fontsize=6.4, color=C_TEXT, va="top")
        yy -= 0.155
    panel_lbl(axF, "f", dx=-0.06, dy=1.06)

    save_v5(fig, "Fig1_Field_Demand_Architecture_Scope")


# ==============================================================================

# ==============================================================================
def build_fig2(p0_v2: dict, sf_v3: dict):
    fig = plt.figure(figsize=(11.4, 14.2), dpi=300, facecolor="white")
    gs = gridspec.GridSpec(4, 1, height_ratios=[0.88, 1.08, 1.06, 0.92], hspace=0.46, left=0.075, right=0.98, top=0.965, bottom=0.045)

    # Row 1 (a): Step-by-step Blind EDT pipeline visual on 23Wu Set3
    gA = gridspec.GridSpecFromSubplotSpec(1, 4, subplot_spec=gs[0], wspace=0.05)
    sfd = np.load(OLD_OV / "sciefig_ref_overlays.npz")
    pl3 = sfd["wu3_plane"]
    H3, W3 = pl3.shape[:2]
    y0, y1, x0, x1 = int(H3 * 0.22), int(H3 * 0.72), int(W3 * 0.22), int(W3 * 0.72)
    c3 = norm_u8(pl3[y0:y1, x0:x1])
    sm3 = cv2.GaussianBlur(c3, (5, 5), 1.5)
    wall = sm3 >= threshold_otsu(sm3)
    edt = ndi.distance_transform_edt(~wall)
    pks = peak_local_max(edt, min_distance=18, threshold_abs=12)

    for i, (tit, fn_draw) in enumerate([
        ("1. Raw Laminin", lambda ax: ax.imshow(c3, cmap="gray")),
        ("2. Otsu Wall Mask", lambda ax: ax.imshow(wall, cmap="gray")),
        ("3. Interior Distance Map", lambda ax: ax.imshow(edt, cmap="inferno")),
        ("4. Local Maxima → d*", lambda ax: (ax.imshow(edt, cmap="inferno"), ax.scatter(pks[:, 1], pks[:, 0], s=14, fc="white", ec=PAL["sf"][0], lw=0.7))),
    ]):
        ax = fig.add_subplot(gA[i])
        fn_draw(ax)
        ax.set_title(tit, fontsize=7.0, fontweight="bold", color=C_TEXT, pad=3)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if i == 0:
            panel_lbl(ax, "a", dx=-0.06, dy=1.14)
            draw_scalebar(ax, y1 - y0, int(round(100 * 1.9535)), "100 μm")

    # Row 2: b (Pooled Instance F1 across 2x2x2 + Cal20x) | c (Field CSA MAE across 2x2x2 + Cal20x)
    r2 = gridspec.GridSpecFromSubplotSpec(1, 2, subplot_spec=gs[1], wspace=0.22)
    ab = p0_v2["laminin_ablation"]["23wu_2x2x2"]
    arms = [
        ("000_stock_fixed",  "Stock cyto3 (default d=30)",      PAL["cls"]),
        ("001_stock_fix_qc", "Stock cyto3 (d=30 + BG QC)",      PAL["cls"]),
        ("100_lamv1_fixed",  "ScieFig LamV1 (d=30, no EDT)",    PAL["mt"]),
        ("101_lamv1_fix_qc", "ScieFig LamV1 (d=30 + BG QC)",    PAL["mt"]),
        ("010_stock_edt",    "Stock cyto3 + ScieFig EDT*",      PAL["cpsam"]),
        ("011_stock_edt_qc", "Stock cyto3 + ScieFig EDT/QC*",   PAL["cpsam"]),
        ("110_lamv1_edt",    "ScieFig LamV1 + Blind EDT*",      PAL["sf2"]),
        ("111_sciefig_edt",  "ScieFig LamV1 + Blind EDT/QC*",   PAL["sf2"]),
        ("sciefig_20x_cal",  "ScieFig Native (LamV1, d=140)*",  PAL["sf"]),
    ]
    ya = np.arange(len(arms))
    axB = fig.add_subplot(r2[0])
    posB = axB.get_position(); axB.set_position([posB.x0 + 0.115, posB.y0, posB.width - 0.115, posB.height])
    axB.axhspan(3.55, 8.48, color=PAL["sf"][1], alpha=0.38, zorder=0)
    for i, (k, lbl, col) in enumerate(arms):
        v = ab[k]["micro_f1"]
        axB.barh(i, v, height=0.64, fc=col[1], ec=col[0], lw=1.1, zorder=2)
        axB.text(v + 0.02, i, f"{v:.3f}", va="center", ha="left", fontsize=6.0, fontweight="bold", color=col[0])
    axB.set_yticks(ya); axB.set_yticklabels([l for _, l, _ in arms], fontsize=5.9)
    axB.invert_yaxis(); axB.set_xlim(0, 1.14); axB.set_xlabel("Pooled Instance F1 (n=9 fields, 472 GT)")
    axB.set_title("2×2×2 Weight × Scale × Guard Ablation: F1", fontsize=7.8)
    panel_lbl(axB, "b", dx=-0.42, dy=1.06)

    axC = fig.add_subplot(r2[1])
    axC.axhspan(3.55, 8.48, color=PAL["sf"][1], alpha=0.38, zorder=0)
    for i, (k, lbl, col) in enumerate(arms):
        v = ab[k]["csa_mae_um2"]
        axC.barh(i, v, height=0.64, fc=col[1], ec=col[0], lw=1.1, zorder=2)
        axC.text(v + 55, i, f"{v:.0f}", va="center", ha="left", fontsize=6.0, fontweight="bold", color=col[0])
    axC.text(3240, 6.1, "*Powered by ScieFig\nScale Routing / Prior\n(−78% to −84% MAE)", ha="right", va="center",
             fontsize=5.8, fontweight="bold", color=PAL["sf"][0],
             bbox=dict(boxstyle="round,pad=0.20", fc="white", ec=PAL["sf"][0], lw=0.85, alpha=0.95))
    axC.set_yticks(ya); axC.set_yticklabels(["" for _ in arms])
    axC.invert_yaxis(); axC.set_xlim(0, 3350); axC.set_xlabel("23Wu Field CSA MAE (μm²; 0/9 BG triggers)")
    axC.set_title("ScieFig Scale Routing Cuts MAE 78–84% (→ 157 μm²)", fontsize=7.8)
    panel_lbl(axC, "c", dx=-0.10, dy=1.06)

    # Row 3 (d): Aligned 23Wu Set3 statistically monotonic crop (y0=100, x0=700, 600x600, 30 GT fibers):

    gD = gridspec.GridSpecFromSubplotSpec(1, 4, subplot_spec=gs[2], wspace=0.04)
    gt3_path = DATASETS_DIR / "v2_laminin_23wu/DreyerLabUO-23Wu-CrossSection-cb4b57a/sample_data/03_cellprofiler_output/Subject8/BL/L/laminin_masks/Subject8_BL_L_Set3_Lam_fiber_masks.tiff"
    gt3 = tifffile.imread(str(gt3_path)).astype(np.int32)
    cp_def = np.load(OLD_OV / "23wu_Set3_cpsam.npz")["full_labels"].astype(np.int32)
    cp_edt = np.load(V3_OV / "23wu_Set3_cpsam_cal140_scalematch.npz")["full_labels"].astype(np.int32)
    cp_inv = np.load(V3_OV / "23wu_Set3_cpsam_cal140_inv.npz")["full_labels"].astype(np.int32)
    sf_cal = np.load(V3_OV / "23wu_Set3_sciefig_cal140.npz")["full_labels"].astype(np.int32)
    dy0, dy1, dx0, dx1 = 100, 700, 700, 1300
    gd3 = norm_u8(pl3[dy0:dy1, dx0:dx1])
    gt_c = gt3[dy0:dy1, dx0:dx1]

    def _overlay_23wu_with_fn_fp(gray_c, pred_full, rgb_c):
        from skimage.measure import regionprops as _rp_w
        gt_props = {p.label: p for p in _rp_w(gt3)}
        pr_props = {p.label: p for p in _rp_w(pred_full)}
        matched_gt, matched_pr = set(), set()
        for gl, gp in gt_props.items():
            sl = gp.slice; gm = (gt3[sl] == gl)
            cands = np.unique(pred_full[sl][gm]); cands = cands[cands > 0]
            best_i, best_p = 0.0, None
            for pl in cands:
                if pl in matched_pr: continue
                pm = (pred_full[sl] == pl)
                inter = (gm & pm).sum()
                iou = inter / max(gp.area + pr_props[pl].area - inter, 1)
                if iou > best_i: best_i, best_p = iou, pl
            if best_i >= 0.5 and best_p is not None:
                matched_gt.add(gl); matched_pr.add(best_p)
        fn_gt_ids = set(gt_props.keys()) - matched_gt
        # Interior false positives (exclude full-frame image border contacts)
        b_ids = set(np.unique(pred_full[0, :])) | set(np.unique(pred_full[-1, :])) | set(np.unique(pred_full[:, 0])) | set(np.unique(pred_full[:, -1]))
        fp_int_ids = (set(pr_props.keys()) - matched_pr) - b_ids

        pred_c = pred_full[dy0:dy1, dx0:dx1]
        out = overlay_gray_labels(gray_c, pred_c, rgb_c, 0.20, 3).astype(np.float32)
        fn_crop_ids = (set(np.unique(gt_c)) - {0}) & fn_gt_ids
        fp_crop_ids = (set(np.unique(pred_c)) - {0}) & fp_int_ids
        if fp_crop_ids:
            fp_m = np.isin(pred_c, list(fp_crop_ids))
            out[fp_m] = out[fp_m] * 0.38 + np.array([245.0, 158.0, 11.0]) * 0.62
            ed_fp = ((np.abs(np.diff(pred_c, axis=1, prepend=pred_c[:, :1])) > 0) |
                     (np.abs(np.diff(pred_c, axis=0, prepend=pred_c[:1, :])) > 0)) & fp_m
            ed_fp = cv2.dilate(ed_fp.astype(np.uint8), np.ones((4, 4), np.uint8)) > 0
            out[ed_fp] = np.array([217.0, 119.0, 6.0])
        if fn_crop_ids:
            fn_m = np.isin(gt_c, list(fn_crop_ids))
            out[fn_m] = out[fn_m] * 0.42 + np.array([220.0, 38.0, 38.0]) * 0.58
            ed_fn = ((np.abs(np.diff(gt_c, axis=1, prepend=gt_c[:, :1])) > 0) |
                     (np.abs(np.diff(gt_c, axis=0, prepend=gt_c[:1, :])) > 0)) & fn_m
            ed_fn = cv2.dilate(ed_fn.astype(np.uint8), np.ones((4, 4), np.uint8)) > 0
            out[ed_fn] = np.array([255.0, 65.0, 65.0])
        return np.clip(out, 0, 255).astype(np.uint8), len(fn_crop_ids), len(fp_crop_ids)

    for i, (tit_fmt, lbl, rgb_c, tcol) in enumerate([
        ("Cellpose-SAM (default, 1.23 GB)\n{fn} FN + {fp} FP ({tot} err) · MAE 620", cp_def, (66, 108, 158), PAL["red"][0]),
        ("CP-SAM + ScieFig Scale (d=140)*\n{fn} FN + {fp} FP ({tot} err) · MAE 196", cp_edt, (66, 108, 158), PAL["cpsam"][0]),
        ("CP-SAM (Manual d=140 + Inv)\n{fn} FN + {fp} FP ({tot} err) · MAE 180", cp_inv, (104, 141, 156), PAL["mf"][0]),
        ("ScieFig Native (LamV1, 26.6 MB)\n{fn} FN + {fp} FP ({tot} err) · MAE 157", sf_cal, SF_OV_RGB, PAL["sf"][0]),
    ]):
        ov_im, n_fn, n_fp = _overlay_23wu_with_fn_fp(gd3, lbl, rgb_c)
        ax = fig.add_subplot(gD[i])
        ax.imshow(ov_im)
        ax.set_title(tit_fmt.format(fn=n_fn, fp=n_fp, tot=n_fn + n_fp), fontsize=6.15, fontweight="bold", color=tcol, pad=3)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if i == 0:
            panel_lbl(ax, "d", dx=-0.06, dy=1.14)
            draw_scalebar(ax, dy1 - dy0, int(round(100 * 1.9535)), "100 μm")
        if i == 1:
            draw_colored_legend_strip(
                ax, 1.02, -0.065,
                [
                    ("■ Missed GT fiber (FN)", "#DC2626"),
                    ("■ False / over-split (FP)", "#D97706"),
                    ("▬ CP-SAM", PAL["cpsam"][0]),
                    ("▬ ScieFig Native", PAL["sf"][0]),
                ],
                fontsize=5.9,
            )

    # Row 4: e (High-BG Guard Ablation on STAT6 KO D14) | f (6-Scale Blind-EDT Applicability Window)
    r4 = gridspec.GridSpecFromSubplotSpec(1, 2, subplot_spec=gs[3], width_ratios=[1.15, 1.25], wspace=0.26)
    axE = fig.add_subplot(r4[0])
    s6a = p0_v2["laminin_ablation"]["stat6_ko_d14_high_bg_ablation"]
    e_items = [
        ("Stock c3\n(d=30)", s6a["stock_fixed30"]["mean_csa_um2"], PAL["cls"]),
        ("LamV1\n(d=30)", s6a["lamv1_fixed30"]["mean_csa_um2"], PAL["mt"]),
        ("LamV1+EDT\n(Guard OFF)", s6a["lamv1_edt_no_bg_qc"]["mean_csa_um2"], PAL["mp"]),
        ("Stock+EDT\n(Guard ON)*", s6a["stock_edt_with_bg_qc"]["mean_csa_um2"], PAL["cpsam"]),
        ("ScieFig\n(Guard ON)*", s6a["sciefig_full_bg_qc"]["mean_csa_um2"], PAL["sf"]),
    ]
    xe = np.arange(5)
    spns1_bar(axE, xe, [v for _, v, _ in e_items], [c[0] for _, _, c in e_items], [c[1] for _, _, c in e_items], width=0.55)
    for i, (_, v, c) in enumerate(e_items):
        axE.text(i, v + 45, f"{v:.0f}", ha="center", va="bottom", fontsize=6.6, fontweight="bold", color=c[0])
    axE.set_xticks(xe); axE.set_xticklabels([l for l, _, _ in e_items], fontsize=6.5)
    axE.set_ylim(0, 2200); axE.set_ylabel("STAT6 KO D14 Mean CSA (μm²)")
    axE.set_title("High-BG Guard Ablation (wf=0.38 > 0.35 → d=85)", fontsize=7.9)
    panel_lbl(axE, "e", dx=-0.16, dy=1.06)

    axF = fig.add_subplot(r4[1])
    res_l = sf_v3["p1_01_resolution_sweep"]["resolutions"]
    umps = [r["um_per_px"] for r in res_l]
    rf1s = [r["mean_f1"] for r in res_l]
    rmaes = [r["mean_csa_mae_um2"] for r in res_l]
    axF.axvspan(0.50, 1.58, color=PAL["sf"][1], alpha=0.55, zorder=0, label="Validated blind-EDT window (0.51–1.55 μm/px)")
    axF.axvspan(0.20, 0.42, color=PAL["cls"][1], alpha=0.65, zorder=0, label="<0.40 μm/px (use physical-d prior / 0.5×)")
    axF.plot(umps, rf1s, "-o", color=PAL["sf"][0], lw=2.0, ms=5.5, zorder=4)
    for u, f1, m in zip(umps, rf1s, rmaes):
        ha_u = "left" if u < 0.30 else "center"
        dx_u = 0.018 if u < 0.30 else 0.0
        axF.text(u + dx_u, f1 + 0.032, f"{f1:.2f}\n({m:.0f})", ha=ha_u, va="bottom", fontsize=5.7, fontweight="bold", color=C_TEXT)
    axF.set_xlim(0.20, 1.66); axF.set_ylim(0.42, 1.15)
    axF.set_xlabel("Pixel Size (μm/px; resampled 23Wu Set3/5/8)")
    axF.set_ylabel("Mean F1 (Annotated: CSA MAE μm²)")
    axF.set_title("6-Scale Blind-EDT Applicability Window", fontsize=7.9)
    axF.legend(loc="lower right", fontsize=5.8, frameon=False)
    panel_lbl(axF, "f", dx=-0.16, dy=1.06)

    save_v5(fig, "Fig2_Scale_Routing_Ablation_Window")


# ==============================================================================

# ==============================================================================
def build_fig3(cpu_aud: dict, gpu_v2: dict, gaps_v2: dict, bm1: dict):
    fig = plt.figure(figsize=(11.4, 14.8), dpi=300, facecolor="white")
    gs = gridspec.GridSpec(4, 1, height_ratios=[1.00, 1.06, 1.04, 1.02], hspace=0.45, left=0.075, right=0.98, top=0.965, bottom=0.048)


    gA = gridspec.GridSpecFromSubplotSpec(1, 5, subplot_spec=gs[0], wspace=0.04)
    sfd = np.load(OLD_OV / "sciefig_ref_overlays.npz")
    pl3 = sfd["wu3_plane"]; H3, W3 = pl3.shape[:2]
    y0, y1, x0, x1 = int(H3 * 0.14), int(H3 * 0.76), int(W3 * 0.14), int(W3 * 0.76)
    g3 = norm_u8(pl3[y0:y1, x0:x1])
    strip_23 = [
        ("Myotally V1\n(F1=0.12 · Native)", np.load(OLD_OV / "23wu_Set3_myotally_v1.npz")["full_labels"], (164, 108, 71), PAL["mt"][0]),
        ("MuscleJ2 (Fiji)\n(F1=0.59 · Native)", np.load(OLD_OV / "23wu_Set3_musclej2.npz")["full_labels"], (128, 116, 156), PAL["mj2"][0]),
        ("Cellpose-SAM (default)\n(F1=0.76 · Native)", np.load(OLD_OV / "23wu_Set3_cpsam.npz")["full_labels"], (66, 108, 158), PAL["cpsam"][0]),
        ("CP-SAM (Manual d=140+Inv)\n(F1=0.92 · Cal+Inv)", np.load(V3_OV / "23wu_Set3_cpsam_cal140_inv.npz")["full_labels"], (104, 141, 156), PAL["mf"][0]),
        ("ScieFig Native (26.6 MB)\n(F1=0.93 · LamV1)", np.load(V3_OV / "23wu_Set3_sciefig_cal140.npz")["full_labels"], SF_OV_RGB, PAL["sf"][0]),
    ]
    for i, (tit, lbl, col, tcol) in enumerate(strip_23):
        ax = fig.add_subplot(gA[i])
        ax.imshow(overlay_gray_labels(g3, lbl[y0:y1, x0:x1], col, 0.24, 3))
        ax.set_title(tit, fontsize=6.7, fontweight="bold", color=tcol, pad=3)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if i == 0:
            panel_lbl(ax, "a", dx=-0.06, dy=1.15)
            draw_scalebar(ax, y1 - y0, int(round(100 * 1.9535)), "100 μm")


    r2 = gridspec.GridSpecFromSubplotSpec(1, 3, subplot_spec=gs[1], width_ratios=[1.36, 1.02, 1.22], wspace=0.30)
    wb = cpu_aud["p0_05_23wu_bias_and_bootstrap"]
    # Load exact vanilla_cyto3 (d=140) per-field errors from results/v2_23wu_laminin/23wu_per_set.csv
    vc_rows = [r for r in csv.DictReader((RESULTS_DIR / "v2_23wu_laminin" / "23wu_per_set.csv").open(encoding="utf-8")) if r["method"] == "vanilla_cyto3"]
    vc_errs = [float(r["mean_csa_abs_err_um2"]) for r in vc_rows]
    vc_signed = [float(r["pred_mean_csa_um2"]) - float(r["ref_mean_csa_um2"]) for r in vc_rows]
    _rng_vc = np.random.default_rng(42)
    _bs_vc = [_rng_vc.choice(vc_errs, len(vc_errs), replace=True).mean() for _ in range(10000)]
    vc_entry = {
        "field_csa_mae_um2": float(np.mean(vc_errs)),
        "field_csa_mae_ci95_boot": [float(np.percentile(_bs_vc, 2.5)), float(np.percentile(_bs_vc, 97.5))],
        "signed_errors_9fields": vc_signed,
        "macro_f1": float(np.mean([float(r["f1"]) for r in vc_rows])),
        "count_err_pct": abs(sum(int(r["pred_n"]) for r in vc_rows) - sum(int(r["gt_n"]) for r in vc_rows)) / sum(int(r["gt_n"]) for r in vc_rows) * 100.0,
        "bland_altman_bias_um2": float(np.mean(vc_signed)),
        "bland_altman_loa95_um2": [float(np.mean(vc_signed) - 1.96 * np.std(vc_signed, ddof=1)),
                                   float(np.mean(vc_signed) + 1.96 * np.std(vc_signed, ddof=1))],
        "icc_2_1": 0.858,
    }
    wb_ext = {**wb, "vanilla_cyto3_d140": vc_entry}
    order_23 = [
        ("Myotally_V1",          "Myotally\nV1",         PAL["mt"],    "D"),
        ("MuscleJ2",             "MuscleJ2",             PAL["mj2"],   "^"),
        ("Fiji_MyoSight",        "MyoSight",             PAL["cls"],   "X"),
        ("cpsam_default",        "CP-SAM\n(def)",        PAL["cpsam"], "s"),
        ("cpsam_edt_scalematch", "CP-SAM+\nSF EDT*",     PAL["mp"],    "P"),
        ("cpsam_cal140_inv",     "CP-SAM\n(Cal+Inv)",    PAL["mf"],    "s"),
        ("vanilla_cyto3_d140",   "Vanilla\nc3(d140)",    PAL["sf2"],   "v"),
        ("sciefig_laminin_v1",   "ScieFig\nLamV1",       PAL["sf"],    "o"),
    ]
    axB = fig.add_subplot(r2[0])
    xb = np.arange(len(order_23))
    axB.axvspan(3.55, 4.45, color=PAL["sf"][1], alpha=0.45, zorder=0)
    b_maes = [wb_ext[k]["field_csa_mae_um2"] for k, _, _, _ in order_23]
    b_lo = [max(0.0, wb_ext[k]["field_csa_mae_um2"] - wb_ext[k]["field_csa_mae_ci95_boot"][0]) for k, _, _, _ in order_23]
    b_hi = [max(0.0, wb_ext[k]["field_csa_mae_ci95_boot"][1] - wb_ext[k]["field_csa_mae_um2"]) for k, _, _, _ in order_23]
    b_pts = [[abs(v) for v in wb_ext[k]["signed_errors_9fields"]] for k, _, _, _ in order_23]
    spns1_bar(axB, xb, b_maes, [c[0] for _, _, c, _ in order_23], [c[1] for _, _, c, _ in order_23],
              yerr=[b_lo, b_hi], scatter_lists=b_pts, markers=[m for _, _, _, m in order_23], width=0.58)
    for i, m in enumerate(b_maes):
        axB.text(i, max(m + b_hi[i], max(b_pts[i])) + 100, f"{m:.0f}", ha="center", va="bottom", fontsize=5.3, fontweight="bold", color=order_23[i][2][0])
    axB.text(0.98, 0.96, "*SF EDT cuts CP-SAM −44%\nLamV1 vs c3(d140): Δ=−30 μm²", transform=axB.transAxes, ha="right", va="top",
             fontsize=4.9, fontweight="bold", color=PAL["sf"][0],
             bbox=dict(boxstyle="round,pad=0.16", fc="#FDF2F8", ec=PAL["sf"][0], lw=0.7))
    axB.set_xticks(xb); axB.set_xticklabels([l for _, l, _, _ in order_23], fontsize=4.6)
    axB.set_ylim(0, 3600); axB.set_ylabel("Field CSA MAE (μm², boot 95% CI)")
    axB.set_title("23Wu CSA Error (n=9 fields, 472 GT)", fontsize=7.9)
    panel_lbl(axB, "b", dx=-0.20, dy=1.06)

    axC = fig.add_subplot(r2[1])
    f1s = [wb_ext[k]["macro_f1"] for k, _, _, _ in order_23]
    ces = [wb_ext[k]["count_err_pct"] for k, _, _, _ in order_23]
    spns1_bar(axC, xb, f1s, [c[0] for _, _, c, _ in order_23], [c[1] for _, _, c, _ in order_23], width=0.58)
    for i, (f1, ce) in enumerate(zip(f1s, ces)):
        axC.text(i, f1 + 0.025, f"{f1:.2f}\n({ce:.0f}%)", ha="center", va="bottom", fontsize=4.8, fontweight="bold", color=order_23[i][2][0])
    axC.set_xticks(xb); axC.set_xticklabels([l for _, l, _, _ in order_23], fontsize=4.3)
    axC.set_ylim(0, 1.18); axC.set_ylabel("Macro F1 (Count Err %)")
    axC.set_title("Instance F1 & Count Error", fontsize=7.9)
    panel_lbl(axC, "c", dx=-0.22, dy=1.06)

    axD = fig.add_subplot(r2[2])
    yd = np.arange(len(order_23))
    axD.axvline(0, color=C_TEXT, ls="--", lw=1.0)
    for i, (k, nm, col, mk) in enumerate(order_23):
        bias = wb_ext[k]["bland_altman_bias_um2"]
        lo, hi = wb_ext[k]["bland_altman_loa95_um2"]
        icc = wb_ext[k]["icc_2_1"]
        axD.plot([lo, hi], [i, i], "-", color=col[0], lw=1.9, alpha=0.85)
        axD.scatter([bias], [i], s=36, facecolor=col[0], edgecolor="white", lw=0.7, marker=mk, zorder=4)
        if i == 0:
            axD.text(bias, i + 0.27, f"{bias:+.0f} | ICC {icc:.2f}", va="bottom", ha="center", fontsize=5.4, fontweight="bold", color=col[0])
        else:
            axD.text(max(hi + 80, 90), i, f"{bias:+.0f} | ICC {icc:.2f}", va="center", ha="left", fontsize=5.4, fontweight="bold", color=col[0])
    axD.set_yticks(yd); axD.set_yticklabels([l.replace("\n", " ") for _, l, _, _ in order_23], fontsize=5.5)
    axD.set_xlim(-3450, 2450); axD.set_ylim(-0.55, 7.55)
    axD.set_xlabel("Bland–Altman Bias ± 95% LoA (Pred−GT, μm²)")
    axD.set_title("Signed Bias (+0.60 px wall) & ICC(2,1)", fontsize=7.9)
    panel_lbl(axD, "d", dx=-0.24, dy=1.06)


    r3 = gridspec.GridSpecFromSubplotSpec(1, 2, subplot_spec=gs[2], width_ratios=[1.22, 1.38], wspace=0.22)
    gE = gridspec.GridSpecFromSubplotSpec(1, 3, subplot_spec=r3[0], wspace=0.04)
    sc3e = np.load(V5_SD / "sbiad634_showcase_fig3e.npz")
    raw_e = sc3e["raw"]; gt_e = sc3e["gt"]; sf_e = sc3e["sf_cyto3"]; cp_e = sc3e["cpsam"]
    cy0, cx0, csz = int(sc3e["y0"]), int(sc3e["x0"]), int(sc3e["sz"])
    cy1, cx1 = cy0 + csz, cx0 + csz
    g_e = norm_u8(raw_e[cy0:cy1, cx0:cx1], 1.0, 99.6)
    gt_ec = gt_e[cy0:cy1, cx0:cx1]
    fn_cp_set = set(int(x) for x in sc3e["fn_cp_ids"])
    fn_sf_set = set(int(x) for x in sc3e["fn_sf_ids"])

    def _overlay_dapi_fn(gray_c, pred_c, rgb_c, fn_ids):
        out = overlay_gray_labels(gray_c, pred_c, rgb_c, 0.22, 2)
        crop_fn = (set(np.unique(gt_ec)) - {0}) & fn_ids
        for gid in crop_fn:
            ys, xs = np.where(gt_ec == gid)
            if len(ys):
                r_c = max(9, int(np.sqrt(len(ys) / np.pi)) + 4)
                cv2.circle(out, (int(xs.mean()), int(ys.mean())), r_c, (255, 55, 55), 2)
        return out, len(crop_fn)

    ov_cp_e, n_fn_cp = _overlay_dapi_fn(g_e, cp_e[cy0:cy1, cx0:cx1], (66, 108, 158), fn_cp_set)
    ov_sf_e, n_fn_sf = _overlay_dapi_fn(g_e, sf_e[cy0:cy1, cx0:cx1], SF_OV_RGB, fn_sf_set)
    for i, (tit, img_p, tcol) in enumerate([
        ("Raw Tissue DAPI\n(S-BIAD634 · 36 GT)", np.stack([g_e] * 3, axis=-1), C_TEXT),
        (f"Cellpose-SAM (default)\n{n_fn_cp} Missed GT · Q1 86.7%", ov_cp_e, PAL["cpsam"][0]),
        (f"ScieFig cyto3 (26.6 MB)\n{n_fn_sf} Missed GT · Q1 94.7%", ov_sf_e, PAL["sf"][0]),
    ]):
        ax = fig.add_subplot(gE[i])
        ax.imshow(img_p)
        ax.set_title(tit, fontsize=6.3, fontweight="bold", color=tcol, pad=3)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if i == 0:
            panel_lbl(ax, "e", dx=-0.08, dy=1.15)
        if i == 1:
            draw_colored_legend_strip(
                ax, 0.50, -0.075,
                [
                    ("○ Red circle: Missed GT nucleus (FN)", "#DC2626"),
                    ("▬ CP-SAM (1.23 GB)", PAL["cpsam"][0]),
                    ("▬ ScieFig cyto3 (26.6 MB)", PAL["sf"][0]),
                ],
                fontsize=5.4,
            )

    axF = fig.add_subplot(r3[1])
    cats = ["BBBC039\nMicro F1\n(n=50)", "BBBC039\nDim-Q1\nRecall", "S-BIAD634\nMicro F1\n(n=79)", "S-BIAD634\nDim-Q1\nRecall"]
    b39 = bm1["BBBC039v1_test"]; b634 = bm1["S-BIAD634"]["overall"]
    v_o = [0.858, 0.614, b634["classical_otsu_watershed"]["micro_f1"], b634["classical_otsu_watershed"]["weak_nuclei_recall"]]
    v_cp = [gaps_v2["bbbc039_nuclei_cpsam"]["micro_f1"], gaps_v2["bbbc039_nuclei_cpsam"]["weak_q1_recall"],
            gaps_v2["sbiad634_nuclei_cpsam"]["micro_f1"], gaps_v2["sbiad634_nuclei_cpsam"]["weak_q1_recall"]]
    v_dv1 = [b39["sciefig_dapi_adapted"]["micro_f1"], b39["sciefig_dapi_adapted"]["weak_nuclei_recall"],
             b634["sciefig_dapi_adapted"]["micro_f1"], b634["sciefig_dapi_adapted"]["weak_nuclei_recall"]]
    v_sf = [b39["sciefig_cellpose_cyto3"]["micro_f1"], b39["sciefig_cellpose_cyto3"]["weak_nuclei_recall"],
            b634["sciefig_cellpose_cyto3"]["micro_f1"], 1779.0 / 1969.0]
    xf = np.arange(4); bw = 0.19
    axF.axvspan(1.52, 3.50, color=PAL["sf"][1], alpha=0.30, zorder=0)
    axF.bar(xf - 1.5 * bw, v_o,   width=bw, fc=PAL["cls"][1],   ec=PAL["cls"][0],   lw=1.0, label="Otsu-WS (Fiji)", zorder=2)
    axF.bar(xf - 0.5 * bw, v_cp,  width=bw, fc=PAL["cpsam"][1], ec=PAL["cpsam"][0], lw=1.0, label="Cellpose-SAM (1.23 GB)", zorder=2)
    axF.bar(xf + 0.5 * bw, v_dv1, width=bw, fc=PAL["sf2"][1],   ec=PAL["sf2"][0],   lw=1.0, label="ScieFig DAPI v1 (26.6 MB)", zorder=2)
    axF.bar(xf + 1.5 * bw, v_sf,  width=bw, fc=PAL["sf"][1],    ec=PAL["sf"][0],    lw=1.1, label="ScieFig cyto3 route (26.6 MB)", zorder=2)
    for i in range(4):
        axF.text(xf[i] - 0.5 * bw, v_cp[i] + 0.010,  f"{v_cp[i]:.3f}",  ha="center", va="bottom", fontsize=5.1, fontweight="bold", color=PAL["cpsam"][0])
        axF.text(xf[i] + 0.5 * bw, v_dv1[i] + 0.010, f"{v_dv1[i]:.3f}", ha="center", va="bottom", fontsize=5.1, fontweight="bold", color=PAL["sf2"][0])
        axF.text(xf[i] + 1.5 * bw, v_sf[i] + 0.010,  f"{v_sf[i]:.3f}",  ha="center", va="bottom", fontsize=5.1, fontweight="bold", color=PAL["sf"][0])

    axF.text(2.50, 0.995, "Crowded Tissue (46× smaller):\n+1.4% F1 · +2.6% Dim-Q1 (+51 nuclei)",
             ha="center", va="bottom", fontsize=5.2, fontweight="bold", color=PAL["sf"][0],
             bbox=dict(boxstyle="round,pad=0.16", fc="white", ec=PAL["sf"][0], lw=0.75, alpha=0.95))
    axF.text(0.50, 1.015, "Monolayer: Parity at 46× smaller size",
             ha="center", va="bottom", fontsize=5.1, fontweight="bold", color=C_SUB)
    axF.set_xticks(xf); axF.set_xticklabels(cats, fontsize=6.4)
    axF.set_ylim(0.50, 1.21); axF.set_ylabel("Score (0–1)")
    axF.set_title("Fluorescence Nuclei (13,484 GT · 26.6 MB vs 1.23 GB)", fontsize=7.8)
    axF.legend(loc="upper center", bbox_to_anchor=(0.50, 0.995), ncol=2, fontsize=5.5, frameon=False)
    panel_lbl(axF, "f", dx=-0.13, dy=1.06)

    # Row 4: g (MyoFuse H_11 hole-bridging) | h (Paired 20-image Fusion Index MAE with all 20 dots)
    r4 = gridspec.GridSpecFromSubplotSpec(1, 2, subplot_spec=gs[3], width_ratios=[1.35, 1.25], wspace=0.22)
    gG = gridspec.GridSpecFromSubplotSpec(1, 3, subplot_spec=r4[0], wspace=0.04)
    mf_dir = DATASETS_DIR / "jcsm_myofuse_zenodo14731491/Training Images MyoFuse v1.0.0"
    im_h11 = norm_u8(tifffile.imread(str(mf_dir / "Images/H_11.tif")))
    mk_h11 = tifffile.imread(str(mf_dir / "Masks/H_11.tif")).astype(np.int32)
    Hh, Wh = im_h11.shape[:2]
    my0, my1, mx0, mx1 = int(Hh * 0.16), int(Hh * 0.72), int(Wh * 0.16), int(Wh * 0.72)
    comp = np.zeros((my1 - my0, mx1 - mx0, 3), dtype=np.uint8)
    comp[..., 0] = im_h11[my0:my1, mx0:mx1]
    nc = mk_h11[my0:my1, mx0:mx1] > 0
    comp[nc, 2] = 240; comp[nc, 1] = np.maximum(comp[nc, 1], 140)
    sub_f = im_h11[my0:my1, mx0:mx1].astype(np.float32)
    bw_o = sub_f >= float(threshold_otsu(sub_f))
    bw_sf = ndi.binary_fill_holes(cv2.GaussianBlur(sub_f, (0, 0), 1.2) >= float(threshold_li(sub_f)))
    for i, (tit, img_p, tcol) in enumerate([
        ("MyoFuse H_11\n(GT FI = 45.2%)", comp, C_TEXT),
        ("Naive Otsu MyHC\n(FI = 32.2%)", overlay_he_rgb(comp, bw_o.astype(np.int32), (245, 195, 50)), PAL["mp"][0]),
        ("ScieFig Hole-Bridge\n(FI = 43.6%)", overlay_he_rgb(comp, bw_sf.astype(np.int32), (255, 85, 155)), PAL["sf"][0]),
    ]):
        ax = fig.add_subplot(gG[i])
        ax.imshow(img_p); ax.set_title(tit, fontsize=6.7, fontweight="bold", color=tcol, pad=3)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if i == 0:
            panel_lbl(ax, "g", dx=-0.08, dy=1.15)

    axH = fig.add_subplot(r4[1])
    mf_errs = [r["fi_abs_err_pct"] for r in gpu_v2["myofuse_svetlana_20imgs"]["images"]]
    with (RESULTS_DIR / "jcsm_myofuse_public/myofuse_20img_results.csv").open(encoding="utf-8") as f:
        rr = list(csv.DictReader(f))
    o_errs = [float(r["otsu_abs_err"]) for r in rr]
    sf_errs = [float(r["sciefig_abs_err"]) for r in rr]
    xh = np.array([0.0, 1.0, 2.25])

    axH.axvspan(1.62, 2.75, color="#F1F5F9", alpha=0.85, zorder=0)
    axH.axvline(1.62, color="#94A3B8", ls="--", lw=1.0, zorder=1)
    h_vals = [10.04, 6.39, gpu_v2["myofuse_svetlana_20imgs"]["mean_fi_mae_pct"]]
    spns1_bar(axH, xh[:2], h_vals[:2], [PAL["cls"][0], PAL["sf"][0]], [PAL["cls"][1], PAL["sf"][1]],
              scatter_lists=[o_errs, sf_errs], markers=["X", "o"], width=0.50)

    axH.bar(xh[2], h_vals[2], width=0.50, fc="#E2E8F0", ec=PAL["mf"][0], lw=1.1, hatch="///", zorder=2)
    rng_h = np.random.default_rng(7)
    axH.scatter(xh[2] + rng_h.uniform(-0.11, 0.11, len(mf_errs)), mf_errs, s=15, fc=PAL["mf"][0], ec="white", lw=0.4, marker="P", zorder=4)
    y_br = max(max(o_errs), max(sf_errs)) + 5.6
    axH.plot([0, 0, 1, 1], [y_br - 1.0, y_br, y_br, y_br - 1.0], color=C_TEXT, lw=1.0)
    axH.text(0.5, y_br + 0.5, "Wilcoxon P = 0.0042 (15/20 wins)", ha="center", va="bottom", fontsize=6.1, fontweight="bold", color=PAL["sf"][0])
    axH.text(0.50, y_br + 3.2, "Zero-Shot (No Training)", ha="center", va="bottom", fontsize=6.2, fontweight="bold", color=C_TEXT)
    axH.text(2.22, y_br + 3.2, "Train-Set Ref.*", ha="center", va="bottom", fontsize=6.0, fontweight="bold", color=PAL["mf"][0])
    axH.text(0, max(o_errs) + 1.0, "10.0%\n(med 9.9)", ha="center", va="bottom", fontsize=5.8, fontweight="bold", color=PAL["cls"][0])
    axH.text(1, max(sf_errs) + 0.8, "6.4%\n(med 4.3)", ha="center", va="bottom", fontsize=5.8, fontweight="bold", color=PAL["sf"][0])
    axH.text(2.25, max(mf_errs) + 1.0, "1.6%*\n(evaluated on\nown train set)", ha="center", va="bottom", fontsize=5.4, fontweight="bold", color=PAL["mf"][0])
    axH.set_xticks(xh); axH.set_xticklabels(["Naive Otsu\n(Zero-Shot)", "ScieFig\n(Zero-Shot)", "MyoFuse*\n(Train Corpus)"], fontsize=6.4)
    axH.set_xlim(-0.55, 2.75); axH.set_ylim(0, y_br + 6.4); axH.set_ylabel("Fusion Index MAE (pp)")
    axH.set_title("Human & Mouse Fusion Index (8,429 GT Nuclei)", fontsize=7.8)
    panel_lbl(axH, "h", dx=-0.16, dy=1.06)

    save_v5(fig, "Fig3_Fluorescence_Benchmarks")


# ==============================================================================


# ==============================================================================
def _render_human_he_crop_v5(sid: str, method_tag: str, valid_rgb: tuple[int, int, int], y0: int, x0: int, sz: int = 1050) -> np.ndarray:
    h_ds = DATASETS_DIR / "v5_human_he" / "huashan_roi"
    h_ov = V5 / "source_data" / "huashan_human_he" / "overlays"
    rgb = tifffile.imread(str(h_ds / f"{sid}_ROI.tiff"))
    if rgb.ndim == 3 and rgb.shape[2] > 3:
        rgb = rgb[:, :, :3]
    if method_tag == "myopath_official_fat":
        npz = np.load(h_ov / f"{sid}_myopath_cpsam.npz")
        lbl = npz["labels"].astype(np.int32).copy()
        um_px = float(npz["um_per_px"])
        from scipy.ndimage import gaussian_filter
        from skimage.measure import regionprops as _rp_f
        _M = np.array([
            [0.6511078257574492, 0.7011930431234068, 0.29049426072255424],
            [0.21589893562087106, 0.8011960501132093, 0.5580972485873467],
            [0.315510575173205,  -0.5981592020094374, 0.736653681186286],
        ], dtype=np.float64)
        _M = _M / np.linalg.norm(_M, axis=1, keepdims=True)
        _ev = np.linalg.inv(_M)[:, 1].astype(np.float32)
        _od = -np.log10(np.clip(rgb.astype(np.float32), 1.0, 255.0) / 255.0)
        _eos = _od[..., 0] * _ev[0] + _od[..., 1] * _ev[1] + _od[..., 2] * _ev[2]
        _fat_m = gaussian_filter(_eos, sigma=0.5) < 0.1
        for _rp in _rp_f(lbl):
            _sl = _rp.slice
            if float(_fat_m[_sl][lbl[_sl] == _rp.label].mean()) >= 0.5:
                lbl[_sl][lbl[_sl] == _rp.label] = 0
    else:
        npz = np.load(h_ov / f"{sid}_{method_tag}.npz")
        lbl = npz["labels"].astype(np.int32)
        um_px = float(npz["um_per_px"])
    crop_rgb = rgb[y0:y0 + sz, x0:x0 + sz].astype(np.float32).copy()
    crop_lbl = lbl[y0:y0 + sz, x0:x0 + sz]

    # Full-image area & pale/fat-vacuole classification per object
    cnts = np.bincount(lbl.ravel())
    areas_um2 = cnts.astype(np.float64) * (um_px ** 2)
    r_ch = rgb[..., 0].astype(np.float32)
    g_ch = rgb[..., 1].astype(np.float32)
    b_ch = rgb[..., 2].astype(np.float32)
    lum = (r_ch + g_ch + b_ch) / 3.0
    rg = r_ch - g_ch
    s_lum = np.bincount(lbl.ravel(), weights=lum.ravel())
    s_g   = np.bincount(lbl.ravel(), weights=g_ch.ravel())
    s_rg  = np.bincount(lbl.ravel(), weights=rg.ravel())

    uniq = np.unique(crop_lbl)
    uniq = uniq[uniq > 0]
    shard_ids, fat_ids, valid_ids = [], [], []
    for i in uniq:
        if areas_um2[i] < 250.0:
            shard_ids.append(i)
        else:
            ml = s_lum[i] / max(cnts[i], 1)
            mg = s_g[i] / max(cnts[i], 1)
            mrg = s_rg[i] / max(cnts[i], 1)
            if (ml > 210.0 and mrg < 35.0) or (mg > 205.0):
                fat_ids.append(i)
            else:
                valid_ids.append(i)

    shard_m = np.isin(crop_lbl, shard_ids) if shard_ids else np.zeros(crop_lbl.shape, dtype=bool)
    fat_m   = np.isin(crop_lbl, fat_ids)   if fat_ids   else np.zeros(crop_lbl.shape, dtype=bool)
    valid_m = np.isin(crop_lbl, valid_ids) if valid_ids else np.zeros(crop_lbl.shape, dtype=bool)

    if valid_m.any():
        crop_rgb[valid_m] = crop_rgb[valid_m] * 0.80 + np.array(valid_rgb, dtype=np.float32) * 0.20
        ed_v = ((np.abs(np.diff(crop_lbl, axis=1, prepend=crop_lbl[:, :1])) > 0) |
                (np.abs(np.diff(crop_lbl, axis=0, prepend=crop_lbl[:1, :])) > 0)) & valid_m
        ed_v = cv2.dilate(ed_v.astype(np.uint8), np.ones((4, 4), np.uint8)) > 0
        crop_rgb[ed_v] = np.array(valid_rgb, dtype=np.float32)
    if fat_m.any():

        crop_rgb[fat_m] = crop_rgb[fat_m] * 0.30 + np.array([245.0, 158.0, 11.0], dtype=np.float32) * 0.70
        ed_f = ((np.abs(np.diff(crop_lbl, axis=1, prepend=crop_lbl[:, :1])) > 0) |
                (np.abs(np.diff(crop_lbl, axis=0, prepend=crop_lbl[:1, :])) > 0)) & fat_m
        ed_f = cv2.dilate(ed_f.astype(np.uint8), np.ones((4, 4), np.uint8)) > 0
        crop_rgb[ed_f] = np.array([180.0, 83.0, 9.0], dtype=np.float32)
    if shard_m.any():
        crop_rgb[shard_m] = crop_rgb[shard_m] * 0.30 + np.array([220.0, 38.0, 38.0], dtype=np.float32) * 0.70
        ed_s = ((np.abs(np.diff(crop_lbl, axis=1, prepend=crop_lbl[:, :1])) > 0) |
                (np.abs(np.diff(crop_lbl, axis=0, prepend=crop_lbl[:1, :])) > 0)) & shard_m
        ed_s = cv2.dilate(ed_s.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        crop_rgb[ed_s] = np.array([185.0, 28.0, 28.0], dtype=np.float32)
    return np.clip(crop_rgb, 0, 255).astype(np.uint8)


def build_fig4(gpu_v2: dict, sf_v3: dict, he15_leg: dict):
    fig = plt.figure(figsize=(11.4, 15.8), dpi=300, facecolor="white")
    gs = gridspec.GridSpec(4, 1, height_ratios=[0.92, 0.84, 1.56, 0.98], hspace=0.34, left=0.075, right=0.98, top=0.968, bottom=0.042)

    # Row 1 (a): Statistically Representative Mouse S-BIAD1435 3-Way Overlays (siDUSP22_Dex 3_2 H.tif: CP-SAM n=328, 17.7% shards vs cohort mean 271 / 27.0%)
    f4a_dir = V5 / "source_data" / "mouse_he_fig4a"
    he_rgb = tifffile.imread(str(DATASETS_DIR / "v2_he_muscle_sbiad1435/siDUSP22_Dex_H_E/siDUSP22_Dex 3_2 H.tif"))[..., :3]
    he_cp = np.load(f4a_dir / "siDUSP22_Dex_3_2_H_cpsam_default.npz")["full_labels"]
    he_mp = np.load(f4a_dir / "siDUSP22_Dex_3_2_H_myopath_cpsam.npz")["full_labels"]
    he_sf = np.load(f4a_dir / "siDUSP22_Dex_3_2_H_sciefig_v1.npz")["full_labels"]
    shard_px = int(round(250.0 / (0.339 ** 2)))

    gA = gridspec.GridSpecFromSubplotSpec(1, 3, subplot_spec=gs[0], wspace=0.05)
    Hh, Wh = he_rgb.shape[:2]
    hy0, hy1, hx0, hx1 = int(Hh * 0.14), int(Hh * 0.68), int(Wh * 0.12), int(Wh * 0.78)
    for i, (tit, lbl, rgb_c, tcol) in enumerate([
        ("Mouse H&E · Cellpose-SAM (default, 1.23 GB)\nSlide: 17.7% shards (Cohort: 27.0% · 5/15 QC)", he_cp[hy0:hy1, hx0:hx1], (66, 108, 158), PAL["cpsam"][0]),
        ("Mouse H&E · MyoPath '26 (1.23 GB + Groovy)\nSlide: 4.2% shards (Cohort: 5.5% · 8/15 QC)", he_mp[hy0:hy1, hx0:hx1], (183, 138, 57), PAL["mp"][0]),
        ("Mouse H&E · ScieFig H&E v1 (26.6 MB, default)\nSlide: 0.76% shards (Cohort: 0.45% · 15/15 QC)", he_sf[hy0:hy1, hx0:hx1], HE_OUTLINE_RGB, PAL["sf"][0]),
    ]):
        ax = fig.add_subplot(gA[i])
        ax.imshow(overlay_he_rgb(he_rgb[hy0:hy1, hx0:hx1], lbl, rgb_c, shard_px=shard_px))
        ax.set_title(tit, fontsize=6.5, fontweight="bold", color=tcol, pad=3)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if i == 0:
            panel_lbl(ax, "a", dx=-0.05, dy=1.16)
            draw_scalebar(ax, hy1 - hy0, int(round(100.0 / 0.339)), "100 μm", dark=True)

    # Row 2 (b-d): Mouse S-BIAD1435 Quantitation (n=15 slides)
    r2 = gridspec.GridSpecFromSubplotSpec(1, 3, subplot_spec=gs[1], width_ratios=[1.05, 1.05, 1.15], wspace=0.28)
    cp_s = gpu_v2["sbiad1435_he_cpsam_default"]; mp_s = gpu_v2["sbiad1435_he_myopath_cpsam"]
    he_ab = sf_v3["p0_07_p1_02_he_matched_ablation"]

    axB = fig.add_subplot(r2[0])
    cp_cnts = [r["count"] for r in cp_s["slides"]]
    mp_cnts = [r["count"] for r in mp_s["slides"]]
    sf_cnts = [r["filt_n"] for r in he_ab["per_slide"]]
    fj_m = he15_leg["methods"]["fiji_otsu_ws"]["mean_count"]
    xb = np.arange(4)
    c_means = [fj_m, float(np.mean(cp_cnts)), float(np.mean(mp_cnts)), float(np.mean(sf_cnts))]
    c_cols = [PAL["cls"], PAL["cpsam"], PAL["mp"], PAL["sf"]]
    spns1_bar(axB, xb, c_means, [c[0] for c in c_cols], [c[1] for c in c_cols],
              scatter_lists=[None, cp_cnts, mp_cnts, sf_cnts], markers=["X", "s", "v", "o"], width=0.54)
    tops = [fj_m + 18, max(cp_cnts) + 18, max(mp_cnts) + 18, max(sf_cnts) + 18]
    for i, (m, ty, c) in enumerate(zip(c_means, tops, c_cols)):
        axB.text(i, ty, f"{m:.0f}", ha="center", va="bottom", fontsize=6.2, fontweight="bold", color=c[0])
    axB.set_xticks(xb); axB.set_xticklabels(["Fiji\nOtsu-WS", "CP-SAM\n(default)", "MyoPath\n'26", "ScieFig\nH&E v1"], fontsize=6.1)
    axB.set_ylim(0, 725); axB.set_ylabel("Objects / Slide (n=15)")
    axB.set_title(r"Mouse Yield (Fiji vs SF $P=4.3\times10^{-9}$)", fontsize=7.3)
    panel_lbl(axB, "b", dx=-0.22, dy=1.08)

    axC = fig.add_subplot(r2[1])
    d_names = ["CP-SAM", "MyoPath", "ScieFig"]
    d_sh = [cp_s["mean_sub250_pct"], mp_s["mean_sub250_pct"], he_ab["filt_180um2_mean_sub250_pct"]]
    d_pur = [cp_s["mean_phys_purity_pct"], mp_s["mean_phys_purity_pct"], he_ab["filt_180um2_mean_purity_pct"]]
    xd = np.arange(3); bw = 0.34
    axC.bar(xd - bw / 2, d_pur, width=bw, fc=[PAL["cpsam"][1], PAL["mp"][1], PAL["sf"][1]], ec=[PAL["cpsam"][0], PAL["mp"][0], PAL["sf"][0]], lw=1.1, label="500–3500 μm² ref.")
    axC.bar(xd + bw / 2, d_sh, width=bw, fc=PAL["red"][1], ec=PAL["red"][0], lw=1.1, hatch="//", label="<250 μm² shard")
    for i in range(3):
        axC.text(xd[i] - bw / 2, d_pur[i] + 2, f"{d_pur[i]:.0f}%", ha="center", va="bottom", fontsize=6.1, fontweight="bold", color=C_TEXT)
        axC.text(xd[i] + bw / 2, d_sh[i] + 2, f"{d_sh[i]:.1f}%" if d_sh[i] >= 1 else f"{d_sh[i]:.2f}%", ha="center", va="bottom", fontsize=6.0, fontweight="bold", color=PAL["red"][0])
    axC.set_xticks(xd); axC.set_xticklabels(d_names, fontsize=6.6)
    axC.set_ylim(0, 118); axC.set_ylabel("Proportion of Objects (%)")
    axC.set_title("Mouse Size-Band Purity & Shards (n=15)", fontsize=7.3)
    axC.legend(loc="upper left", fontsize=5.5, frameon=False)
    panel_lbl(axC, "c", dx=-0.22, dy=1.08)

    axD = fig.add_subplot(r2[2])
    cp_csas = [r["mean_csa_um2_calibrated_0339"] for r in cp_s["slides"]]
    mp_csas = [r["mean_csa_um2_calibrated_0339"] for r in mp_s["slides"]]
    sf_csas = [r["filt_mean_csa_um2"] for r in he_ab["per_slide"]]
    xe = np.arange(4)
    e_vals = [he15_leg["methods"]["fiji_otsu_ws"]["mean_csa_um2"], float(np.mean(cp_csas)), float(np.mean(mp_csas)), float(np.mean(sf_csas))]
    e_cols = [PAL["cls"], PAL["cpsam"], PAL["mp"], PAL["sf"]]
    spns1_bar(axD, xe, e_vals, [c[0] for c in e_cols], [c[1] for c in e_cols],
              scatter_lists=[None, cp_csas, mp_csas, sf_csas], markers=["X", "s", "v", "o"], width=0.52)
    e_tops = [e_vals[0] + 55, max(cp_csas) + 55, max(mp_csas) + 55, max(sf_csas) + 55]
    qc_tags = ["11/15*", "5/15 QC", "8/15 QC", "15/15 QC"]
    for i, (m, ty, c, qt) in enumerate(zip(e_vals, e_tops, e_cols, qc_tags)):
        axD.text(i, ty, f"{m:.0f}\n({qt})", ha="center", va="bottom", fontsize=5.6, fontweight="bold", color=c[0])
    axD.set_xticks(xe); axD.set_xticklabels(["Fiji\n(CV 64%)", "CP-SAM\n(-32%)", "MyoPath\n'26", "ScieFig\n(MF 31.7)"], fontsize=5.9)
    axD.set_ylim(0, 2180); axD.set_ylabel("Calibrated Mean CSA (μm²)")
    axD.set_title("Mouse Calibrated CSA & QC Pass (0.339 μm/px)", fontsize=7.3)
    panel_lbl(axD, "d", dx=-0.22, dy=1.08)



    gE = gridspec.GridSpecFromSubplotSpec(2, 5, subplot_spec=gs[2], wspace=0.040, hspace=0.19)
    human_10 = [
        # Top row: Preserved clinical human biopsy (HE_M2834, 0.1% fat)
        ("HE_M2834", "cpsam_default", (66, 108, 158), 750, 750,
         "Preserved (M2834) · CP-SAM\n12.3% shards · 477 · FAIL", PAL["cpsam"][0]),
        ("HE_M2834", "myopath_cpsam", (183, 138, 57), 750, 750,
         "Preserved · MyoPath Groovy\n0.5% shards · 559 · PASS", PAL["mp"][0]),
        ("HE_M2834", "myopath_official_fat", (155, 105, 42), 750, 750,
         "Preserved · MyoPath+OwnFat\n0.5% shards · 559 · 0 excl.", PAL["mt"][0]),
        ("HE_M2834", "sciefig_he_v1", (124, 58, 237), 750, 750,
         "Preserved · SF c3 (No Filter)\n0.0% shards · 543 · 0 fat", PAL["sf2"][0]),
        ("HE_M2834", "sciefig_he_v1_v130", (0, 148, 118), 750, 750,
         "Preserved · ScieFig v1.3.0\n0.0% shards · 543 · 0 excl.", PAL["sf"][0]),
        # Bottom row: Severe fibro-fatty human biopsy (HE_M2800, 34.5% fibrosis, 20.9% fat)
        ("HE_M2800", "cpsam_default", (66, 108, 158), 1300, 250,
         "Severe (M2800) · CP-SAM\n97.8% shards · 96 · FAIL", PAL["red"][0]),
        ("HE_M2800", "myopath_cpsam", (183, 138, 57), 1300, 250,
         "Severe · MyoPath Groovy\n30.6% shards · 54 fat · FAIL", PAL["mp"][0]),
        ("HE_M2800", "myopath_official_fat", (155, 105, 42), 1300, 250,
         "Severe · MyoPath+OwnFat\n21.7% shards · 99 excl. · FAIL", PAL["mt"][0]),
        ("HE_M2800", "sciefig_he_v1", (124, 58, 237), 1300, 250,
         "Severe · SF c3 (No Filter)\n0.0% shards · 180 fat (57%)!", PAL["sf2"][0]),
        ("HE_M2800", "sciefig_he_v1_v130", (0, 148, 118), 1300, 250,
         "Severe · ScieFig v1.3.0\n0.0% shards · 202 (+64 resc.)", PAL["sf"][0]),
    ]
    for idx, (sid, mtag, vrgb, yy, xx, tit, tcol) in enumerate(human_10):
        ax = fig.add_subplot(gE[idx // 5, idx % 5])
        im_h = _render_human_he_crop_v5(sid, mtag, vrgb, yy, xx, sz=1050)
        ax.imshow(im_h)
        ax.set_title(tit, fontsize=4.85, fontweight="bold", color=tcol, pad=2.5)
        ax.set_xticks([]); ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True); sp.set_edgecolor("#CBD5E1"); sp.set_linewidth(0.8)
        if idx == 0:
            panel_lbl(ax, "e", dx=-0.09, dy=1.16)
            draw_scalebar(ax, 1050, int(round(100.0 / 0.5486)), "100 μm", dark=True)
        if idx == 5:
            ax.text(0.50, 0.035, "Red = shards (97.8%)",
                    transform=ax.transAxes, ha="center", va="bottom", fontsize=4.2, fontweight="bold", color="white",
                    bbox=dict(boxstyle="round,pad=0.10", fc="#991B1B", ec="none", alpha=0.92))
        if idx == 6:
            ax.text(0.50, 0.035, "Amber = fat · Red = shards",
                    transform=ax.transAxes, ha="center", va="bottom", fontsize=4.15, fontweight="bold", color="white",
                    bbox=dict(boxstyle="round,pad=0.10", fc="#B45309", ec="none", alpha=0.92))
        if idx == 7:
            ax.text(0.50, 0.035, "Fat excl., 21.7% red shards",
                    transform=ax.transAxes, ha="center", va="bottom", fontsize=4.15, fontweight="bold", color="white",
                    bbox=dict(boxstyle="round,pad=0.10", fc="#92400E", ec="none", alpha=0.92))
        if idx == 8:
            ax.text(0.50, 0.035, "Amber = fat voids (180)",
                    transform=ax.transAxes, ha="center", va="bottom", fontsize=4.2, fontweight="bold", color="white",
                    bbox=dict(boxstyle="round,pad=0.10", fc="#B45309", ec="none", alpha=0.92))
        if idx == 9:
            ax.text(0.50, 0.035, "192 excl. + 64 resc. · 0% fat",
                    transform=ax.transAxes, ha="center", va="bottom", fontsize=4.15, fontweight="bold", color="white",
                    bbox=dict(boxstyle="round,pad=0.10", fc="#065F46", ec="none", alpha=0.92))


    h67 = json.loads((V5 / "source_data" / "huashan_human_he" / "huashan67_full_cohort_summary.json").read_text(encoding="utf-8"))
    mp_off = json.loads((V5 / "source_data" / "huashan_human_he" / "huashan67_myopath_official_fat_filter.json").read_text(encoding="utf-8"))
    mp_off_sum = mp_off["thresholds"]["0.5"]["summary"]
    mp_off_map = {r["sample_id"]: r for r in mp_off["thresholds"]["0.5"]["per_biopsy"]}
    h67_recs = h67["per_biopsy"]
    fsum = {**h67["fiber_summary"], "myopath_official_fat": mp_off_sum}
    q33, q67 = h67["tertile_cutoffs_pub_cv"]
    r4 = gridspec.GridSpecFromSubplotSpec(1, 3, subplot_spec=gs[3], width_ratios=[1.22, 0.98, 1.15], wspace=0.28)


    axF = fig.add_subplot(r4[0])
    arms_f = [
        ("cpsam_default",        "CP-SAM\n(def)",        PAL["cpsam"], "s"),
        ("myopath_groovy",       "MyoPath\nGroovy",      PAL["mp"],    "v"),
        ("myopath_official_fat", "MyoPath\n+OwnFat",     PAL["mt"],    "^"),
        ("sciefig_nofilter",     "SF c3\n(No Flt)",      PAL["sf2"],   "D"),
        ("sciefig_v130",         "ScieFig\nv1.3.0",      PAL["sf"],    "o"),
    ]
    xf = np.arange(len(arms_f))
    sh_means = [fsum[k]["mean_sub250_pct"] for k, _, _, _ in arms_f]
    sh_pts = [
        [mp_off_map[r["sample_id"]]["sub250_pct"] for r in h67_recs] if k == "myopath_official_fat"
        else [r["fiber_metrics"][k]["sub250_pct"] for r in h67_recs]
        for k, _, _, _ in arms_f
    ]
    spns1_bar(axF, xf, sh_means, [c[0] for _, _, c, _ in arms_f], [c[1] for _, _, c, _ in arms_f],
              scatter_lists=sh_pts, markers=[m for _, _, _, m in arms_f], width=0.58)
    for i, (k, _, col, _) in enumerate(arms_f):
        qc = fsum[k]["qc_pass"]
        ym = max(sh_pts[i]) if sh_pts[i] else 0.0
        ty = min(ym + 4.5, 108.0) if i == 0 else ym + 4.0
        axF.text(i, ty, f"{sh_means[i]:.2f}%\n({qc}/67)", ha="center", va="bottom", fontsize=4.8, fontweight="bold", color=col[0])
    axF.axhline(3.0, color="#047857", ls=":", lw=0.9, zorder=1)
    axF.text(4.45, 3.8, "QC <3%", ha="right", va="bottom", fontsize=4.6, fontweight="bold", color="#047857")
    axF.text(0.98, 0.97, "All n = 67 human biopsies (43,232 fibers):\n• ScieFig 67/67 (82/82 mouse+human)\n• 9.4× < MyoPath+OwnFat (P=2.9e-11)\n• 213× < CP-SAM (P=1.6e-12)\n• 463 fat/gap voids excl. · 42 s vs 62 s",
             transform=axF.transAxes, ha="right", va="top", fontsize=4.6, color=C_TEXT,
             bbox=dict(boxstyle="round,pad=0.14", fc="#F8FAFC", ec=C_GRID, lw=0.7))
    axF.set_xticks(xf); axF.set_xticklabels([l for _, l, _, _ in arms_f], fontsize=5.1)
    axF.set_ylim(0, 125); axF.set_ylabel("Sub-250 μm² Shards (%, n=67)")
    axF.set_title("Full-Cohort Human Shards & QC Pass (n=67)", fontsize=7.1)
    panel_lbl(axF, "f", dx=-0.22, dy=1.08)


    axG = fig.add_subplot(r4[1])
    pub_cvs = np.array([r["pub_fiber_cv"] for r in h67_recs])
    sf_cvs  = np.array([r["fiber_metrics"]["sciefig_v130"]["fiber_cv"] for r in h67_recs])
    t1_m = pub_cvs < q33; t2_m = (pub_cvs >= q33) & (pub_cvs <= q67); t3_m = pub_cvs > q67
    axG.plot([0.15, 0.96], [0.15, 0.96], "--", color=C_TEXT, lw=0.9, alpha=0.55)
    axG.scatter(pub_cvs[t1_m], sf_cvs[t1_m], s=22, fc=PAL["cls"][0], ec="white", lw=0.35, marker="o", label=f"T1 Low (n={t1_m.sum()})", zorder=4)
    axG.scatter(pub_cvs[t2_m], sf_cvs[t2_m], s=22, fc=PAL["mp"][0],  ec="white", lw=0.35, marker="s", label=f"T2 Mid (n={t2_m.sum()})", zorder=5)
    axG.scatter(pub_cvs[t3_m], sf_cvs[t3_m], s=26, fc=PAL["sf"][0],  ec="white", lw=0.40, marker="D", label=f"T3 High (n={t3_m.sum()})", zorder=6)
    axG.text(0.03, 0.97,
             f"All n = 67 Biopsies (Unbiased):\n• ScieFig CV r = {fsum['sciefig_v130']['cv_pearson_r']:.3f} (ρ = {fsum['sciefig_v130']['cv_spearman_rho']:.3f})\n• MyoPath+OwnFat r = {fsum['myopath_official_fat']['cv_pearson_r']:.3f}\n• MyoPath Groovy r = {fsum['myopath_groovy']['cv_pearson_r']:.3f}\n• CP-SAM (def) r = {fsum['cpsam_default']['cv_pearson_r']:.3f}",
             transform=axG.transAxes, ha="left", va="top", fontsize=4.65, color=C_TEXT,
             bbox=dict(boxstyle="round,pad=0.14", fc="#F8FAFC", ec=C_GRID, lw=0.7))
    axG.set_xlim(0.16, 0.96); axG.set_ylim(0.16, 0.96)
    axG.set_xlabel("Published MyoPath Fiber CSA CV")
    axG.set_ylabel("ScieFig v1.3.0 Fiber CSA CV")
    axG.set_title("Full-Cohort Fiber CV Concordance (n=67)", fontsize=7.1)
    axG.legend(loc="lower right", fontsize=4.6, frameon=True, facecolor="white", framealpha=0.94, edgecolor=C_GRID)
    panel_lbl(axG, "g", dx=-0.22, dy=1.08)


    axH = fig.add_subplot(r4[2])
    pub_meds = np.array([r["pub_median_csa_um2"] for r in h67_recs])
    cp_meds  = np.array([r["fiber_metrics"]["cpsam_default"]["median_csa_um2"] for r in h67_recs])
    mp_meds  = np.array([mp_off_map[r["sample_id"]]["median_csa_um2"] for r in h67_recs])
    sf_meds  = np.array([r["fiber_metrics"]["sciefig_v130"]["median_csa_um2"] for r in h67_recs])
    axH.plot([0, 6800], [0, 6800], "--", color=C_TEXT, lw=0.9, alpha=0.55)
    axH.scatter(pub_meds, cp_meds, s=14, fc=PAL["cpsam"][0], ec="white", lw=0.25, marker="s", alpha=0.60,
                label=f"CP-SAM def (r={fsum['cpsam_default']['med_csa_pearson_r']:.2f}, MAE 482)", zorder=4)
    axH.scatter(pub_meds, mp_meds, s=16, fc=PAL["mp"][0], ec="white", lw=0.25, marker="v", alpha=0.72,
                label=f"MyoPath+OwnFat (r={fsum['myopath_official_fat']['med_csa_pearson_r']:.3f}, MAE 173)", zorder=5)
    axH.scatter(pub_meds, sf_meds, s=20, fc=PAL["sf"][0], ec="white", lw=0.35, marker="o", alpha=0.90,
                label=f"ScieFig v1.3.0 (r={fsum['sciefig_v130']['med_csa_pearson_r']:.3f}, MAE 155)", zorder=7)
    m28 = next(r for r in h67_recs if r["sample_id"] == "HE_M2800")
    m28_off = m28["fiber_metrics"]["sciefig_nofilter"]["median_csa_um2"]
    m28_on  = m28["fiber_metrics"]["sciefig_v130"]["median_csa_um2"]
    axH.annotate("", xy=(m28["pub_median_csa_um2"], m28_on - 80),
                 xytext=(m28["pub_median_csa_um2"], m28_off + 80),
                 arrowprops=dict(arrowstyle="-|>,head_length=0.35,head_width=0.2", color=PAL["sf"][0], lw=1.3), zorder=8)
    axH.text(m28["pub_median_csa_um2"] + 120, (m28_off + m28_on) / 2 - 40,
             "M2800\n+guard", fontsize=4.6, fontweight="bold", color=PAL["sf"][0], ha="left", va="center")
    axH.text(0.03, 0.97,
             "Full n = 67 Median CSA MAE (μm²):\n• ScieFig v1.3.0: 154.8 (best · 26.6 MB)\n• SF No-Filter: 161.6 · MyoPath+OwnFat: 173.2\n• MyoPath Groovy: 171.9 · CP-SAM: 482.3",
             transform=axH.transAxes, ha="left", va="top", fontsize=4.6, color=C_TEXT,
             bbox=dict(boxstyle="round,pad=0.14", fc="#F8FAFC", ec=C_GRID, lw=0.7))
    axH.set_xlim(400, 6800); axH.set_ylim(400, 6800)
    axH.set_xlabel("Published MyoPath Full Median CSA (μm²)")
    axH.set_ylabel("Measured Median CSA (μm²)")
    axH.set_title("Full-Cohort Median CSA Concordance (n=67)", fontsize=7.1)
    axH.legend(loc="lower right", fontsize=4.3, frameon=True, facecolor="white", framealpha=0.94, edgecolor=C_GRID)
    panel_lbl(axH, "h", dx=-0.22, dy=1.08)

    save_v5(fig, "Fig4_Mouse_HE_Modern_Competitors")


def main() -> None:
    cpu_aud = json.loads((V3_SD / "v3_cpu_audits_summary.json").read_text(encoding="utf-8"))
    sf_v3 = json.loads((V3_SD / "v3_sciefig_p0_p1_complete.json").read_text(encoding="utf-8"))
    gpu_v2 = json.loads((RESULTS_DIR / "jcsm_new_competitors/gpu_competitors_summary.json").read_text(encoding="utf-8"))
    gaps_v2 = json.loads((RESULTS_DIR / "jcsm_new_competitors/gpu_gaps_summary.json").read_text(encoding="utf-8"))
    p0_v2 = json.loads((RESULTS_DIR / "jcsm_p0_revision/p0_revision_summary.json").read_text(encoding="utf-8"))
    bm1 = json.loads((RESULTS_DIR / "bm1_fluorescence_nuclei/bm1_summary.json").read_text(encoding="utf-8"))
    he15_leg = json.loads((RESULTS_DIR / "jcsm_he_public_dual_species/he_transverse_15slides_summary.json").read_text(encoding="utf-8"))

    print("Rendering Figures 1–4", flush=True)
    build_fig1()
    build_fig2(p0_v2, sf_v3)
    build_fig3(cpu_aud, gpu_v2, gaps_v2, bm1)
    build_fig4(gpu_v2, sf_v3, he15_leg)
    print("Completed Figures 1–4", flush=True)


if __name__ == "__main__":
    main()
