"""Exploratory Data Analysis (EDA) untuk laporan akhir.

Skrip ini membuat ulang statistik dan grafik pada subbab II.3 dan word cloud
kata khas pada subbab V.5. Hasil grafik disimpan di folder reports/eda.

Pemakaian:
    python analysis/eda.py
"""
from __future__ import annotations

import math
import re
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from wordcloud import WordCloud

ROOT = Path(__file__).resolve().parents[1]
RAW_FILE = ROOT / "data" / "interim" / "combined_all.csv"          # gabungan data mentah, belum dibersihkan
FINAL_FILE = ROOT / "data" / "processed" / "social_ai_processed.csv"  # dataset akhir 6.000 komentar
COMPOSITION_FILE = ROOT / "reports" / "data_composition.csv"       # jumlah data tiap tahap
OUT_DIR = ROOT / "reports" / "eda"

PLATFORMS = ["X", "Reddit", "YouTube"]
GREEN, BLUE, RED, GREY, INK = "#58CC02", "#1899D6", "#D32F2F", "#BDBDBD", "#3C3C3C"
SHADES = {
    "Semua": ["#12577D", "#0F6FA0", "#1899D6", "#3C3C3C"],
    "Positif": ["#2E7D00", "#3B8C02", "#46A302"],
    "Netral": ["#12577D", "#0F6FA0", "#1899D6"],
    "Negatif": ["#7F1717", "#A61F1F", "#D32F2F"],
}
WORDCLOUD_FONT = str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans-Bold.ttf")

# [EDA] kata umum (stopword) yang dibuang saat menghitung kata; hanya untuk analisis kata, bukan untuk model
STOPWORDS = set("""the a an and or but if then of to in on at for from by with without about into over under as is
are was were be been being am do does did done have has had having it its this that these those there here i me my
we our you your he she they them their his her him not no so too very can could will would shall should may might
must just than more most some any all also only even really like get got one two what which who whom how when where
why because while out up down off s t don doesn didn isn wasn aren won ve re ll m d""".split())
# [EDA] kata umpatan tidak ditampilkan pada word cloud
SWEAR = {"shit", "fuck", "fucking", "fucked", "bullshit", "asshole", "bitch", "dick", "cunt", "damn", "crap", "ass",
         "retard", "retarded", "pussy", "whore"}
# [EDA] pola gangguan teks yang dicari pada data mentah (Tabel 7 laporan)
NOISE_PATTERNS = {
    "URL": r"https?://\S+|www\.\S+",
    "Mention": r"(?<!\w)@\w+",
    "Hashtag": r"#\w+",
    "HTML entity": r"&(?:amp|lt|gt|quot|#\d+);",
    "Tautan markdown": r"\[[^\]]+\]\([^)]+\)",
    "Tanda kutipan Reddit": r"(?m)^\s*>",
    "Emoji": r"[\U0001F300-\U0001FAFF☀-➿]",
}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#CCCCCC", "axes.labelcolor": INK,
    "text.color": INK, "xtick.color": "#6F6F6F", "ytick.color": "#6F6F6F", "axes.spines.top": False,
    "axes.spines.right": False, "figure.dpi": 170, "savefig.bbox": "tight",
})


def tokens(text: str) -> list[str]:
    """Pecah teks bersih menjadi kata huruf kecil tanpa stopword."""
    return [w for w in re.findall(r"[a-z][a-z']+", text.lower()) if w not in STOPWORDS and len(w) > 2]


def number(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def word_cloud(freq: dict[str, int], palette: str, width: int, height: int, max_words: int) -> WordCloud:
    rng = np.random.default_rng(7)
    colors = SHADES[palette]
    return WordCloud(
        width=width, height=height, background_color="white", max_words=max_words, font_path=WORDCLOUD_FONT,
        prefer_horizontal=0.92, relative_scaling=0.45, margin=3, random_state=42, min_font_size=9,
        color_func=lambda *args, **kwargs: colors[rng.integers(len(colors))],
    ).generate_from_frequencies(freq)


def distinctive_words(counts: dict[str, Counter], min_count: int = 15, top: int = 40) -> dict[str, list]:
    """Skor kata khas: ln[(f_k+1)/(N_k+1)] - ln[(f_lain+1)/(N_lain+1)] (rumus pada subbab V.5)."""
    total = sum(counts.values(), Counter())
    sizes = {label: sum(c.values()) for label, c in counts.items()}
    result = {}
    for label, c in counts.items():
        n_other = sum(sizes.values()) - sizes[label]
        scores = {
            w: math.log((f + 1) / (sizes[label] + 1)) - math.log((total[w] - f + 1) / (n_other + 1))
            for w, f in c.items() if f >= min_count and w not in SWEAR
        }
        best = sorted(scores.items(), key=lambda item: -item[1])[:top]
        result[label] = [(w, c[w], round(score, 3)) for w, score in best]
    return result


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(RAW_FILE, keep_default_na=False)
    final = pd.read_csv(FINAL_FILE, keep_default_na=False)
    composition = pd.read_csv(COMPOSITION_FILE).set_index("Platform")
    final["words"] = final.clean_text.str.split().str.len()
    final["engagement"] = pd.to_numeric(final.engagement)
    final["dt"] = pd.to_datetime(final.date)

    # [EDA 1] kondisi data: jumlah baris dan nilai kosong
    print("Jumlah data mentah per platform:", raw.platform.value_counts().to_dict())
    empty = {c: int((raw[c].astype(str).str.strip() == "").sum()) for c in raw.columns}
    print("Nilai kosong pada data mentah:", {c: n for c, n in empty.items() if n})

    # [EDA 2] statistik dataset akhir per platform (Tabel 5 laporan)
    stats = pd.DataFrame({
        p: {
            "Jumlah komentar": len(g),
            "Median panjang (kata)": g.words.median(),
            "Rata-rata panjang (kata)": round(g.words.mean(), 1),
            "Panjang maksimum (kata)": g.words.max(),
            "Median engagement": g.engagement.median(),
            "Rata-rata engagement": round(g.engagement.mean(), 1),
            "Engagement minimum": g.engagement.min(),
            "Engagement maksimum": g.engagement.max(),
            "Tanggal awal": str(g.dt.min())[:10],
            "Tanggal akhir": str(g.dt.max())[:10],
            "Jumlah bulan berisi data": g.dt.dt.strftime("%Y-%m").nunique(),
            "Jumlah kelompok sumber": g.source_context.nunique(),
        }
        for p, g in final.groupby("platform")
    })[PLATFORMS]
    stats.to_csv(OUT_DIR / "statistik_dataset_akhir.csv")
    print(stats.to_string())

    # [EDA 3] gangguan teks pada data mentah (Tabel 7 laporan)
    text = raw.raw_text.astype(str)
    noise = pd.DataFrame({
        name: raw.assign(hit=text.str.contains(pattern, regex=True)).groupby("platform").hit.sum()
        for name, pattern in NOISE_PATTERNS.items()
    }).T[PLATFORMS]
    noise.to_csv(OUT_DIR / "gangguan_teks_mentah.csv")
    print(noise.to_string())

    # [EDA 4] Gambar 1: jumlah komentar per platform pada tiap tahap
    stages = [("Mentah", "Mentah", GREY), ("Lolos seleksi", "Valid_Setelah_Clean", BLUE), ("Dataset akhir", "Dataset_Final", GREEN)]
    fig, ax = plt.subplots(figsize=(6.6, 3))
    xs = np.arange(len(PLATFORMS))
    for i, (label, column, color) in enumerate(stages):
        values = [int(composition.loc[p, column]) for p in PLATFORMS]
        bars = ax.bar(xs + (i - 1) * 0.27, values, 0.25, label=label, color=color)
        for bar, value in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, value + 50, number(value), ha="center", fontsize=8)
    ax.set_xticks(xs, PLATFORMS)
    ax.set_ylabel("Jumlah komentar")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.17))
    fig.savefig(OUT_DIR / "01_jumlah_per_tahap.png"); plt.close(fig)

    # [EDA 5] Gambar 2: sebaran panjang komentar (dipotong di 150 kata)
    fig, axes = plt.subplots(1, 3, figsize=(6.6, 2.5), sharey=True)
    for ax, p in zip(axes, PLATFORMS):
        words = final[final.platform == p].words
        ax.hist(words.clip(upper=150), bins=30, color=BLUE)
        ax.axvline(words.median(), color=INK, lw=1.2, ls="--")
        ax.set_title(f"{p} (median {int(words.median())} kata)", fontsize=9)
        ax.set_xlabel("Jumlah kata")
    axes[0].set_ylabel("Jumlah komentar")
    fig.savefig(OUT_DIR / "02_panjang_komentar.png"); plt.close(fig)

    # [EDA 6] Gambar 3: jumlah komentar menurut waktu (X per hari, lainnya per bulan)
    fig, axes = plt.subplots(3, 1, figsize=(6.6, 4.4))
    for ax, p in zip(axes, PLATFORMS):
        dates = final[final.platform == p].dt
        if p == "X":
            per_day = dates.dt.strftime("%d %b %Y").value_counts()
            per_day = per_day.loc[sorted(per_day.index, key=pd.to_datetime)]
            ax.bar(per_day.index, per_day.values, color=BLUE)
            ax.tick_params(axis="x", labelsize=7)
            ax.set_title("X, per hari", loc="left", fontsize=9)
        else:
            per_month = dates.dt.strftime("%Y-%m").value_counts().sort_index()
            months = pd.period_range(per_month.index.min(), per_month.index.max(), freq="M").astype(str)
            per_month = per_month.reindex(months, fill_value=0)
            step = max(1, len(per_month) // 8)
            ax.bar(range(len(per_month)), per_month.values, color=BLUE)
            ax.set_xticks(range(0, len(per_month), step), per_month.index[::step], fontsize=7)
            ax.set_title(f"{p}, per bulan", loc="left", fontsize=9)
        ax.set_ylabel("Komentar", fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "03_sebaran_waktu.png"); plt.close(fig)

    # [EDA 7] Gambar 4 dan 5: kata paling sering dan word cloud seluruh dataset
    all_words = Counter()
    per_sentiment = {s: Counter() for s in ("Positif", "Netral", "Negatif")}
    for clean, sentiment in zip(final.clean_text, final.sentiment):
        words = tokens(clean)
        all_words.update(words)
        per_sentiment[sentiment].update(words)
    top15 = all_words.most_common(15)[::-1]
    fig, ax = plt.subplots(figsize=(6.6, 3.5))
    ax.barh([w for w, _ in top15], [n for _, n in top15], color=BLUE)
    for i, (_, n) in enumerate(top15):
        ax.text(n + 8, i, number(n), va="center", fontsize=8)
    ax.set_xlabel("Frekuensi")
    fig.savefig(OUT_DIR / "04_kata_teratas.png"); plt.close(fig)
    print("Kata teratas:", all_words.most_common(10))

    cloud = word_cloud({w: n for w, n in all_words.most_common(150) if w not in SWEAR}, "Semua", 1800, 860, 120)
    fig, ax = plt.subplots(figsize=(7.2, 3.45), dpi=200)
    ax.imshow(cloud, interpolation="bilinear"); ax.axis("off")
    fig.savefig(OUT_DIR / "05_word_cloud.png", pad_inches=0.05); plt.close(fig)

    # [EDA 8] Gambar 6: distribusi topik (satu komentar bisa punya beberapa topik)
    topics = final.topic.str.split("; ").explode().value_counts().sort_values()
    fig, ax = plt.subplots(figsize=(6.6, 3.2))
    ax.barh(topics.index, topics.values, color=[GREY if t == "Lainnya" else BLUE for t in topics.index])
    for i, n in enumerate(topics.values):
        ax.text(n + 20, i, number(n), va="center", fontsize=8)
    ax.set_xlabel("Jumlah komentar (satu komentar bisa punya beberapa topik)")
    fig.savefig(OUT_DIR / "06_distribusi_topik.png"); plt.close(fig)

    # [Interpretasi] Gambar 11 dan Tabel 25: kata khas tiap sentimen
    khas = distinctive_words(per_sentiment)
    fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.75), dpi=200)
    for ax, (sentiment, rows) in zip(axes, khas.items()):
        cloud = word_cloud({w: f for w, f, _ in rows}, sentiment, 900, 760, 40)
        ax.imshow(cloud, interpolation="bilinear"); ax.axis("off")
        ax.set_title(sentiment, fontsize=10, fontweight="bold")
    fig.tight_layout(w_pad=0.6)
    fig.savefig(OUT_DIR / "11_kata_khas_sentimen.png", pad_inches=0.05); plt.close(fig)
    table = pd.DataFrame({s: [f"{w} ({f})" for w, f, _ in rows[:10]] for s, rows in khas.items()}, index=range(1, 11))
    table.to_csv(OUT_DIR / "kata_khas_sentimen.csv", index_label="No")
    print(table.to_string())
    print(f"Grafik dan tabel EDA disimpan di {OUT_DIR}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
