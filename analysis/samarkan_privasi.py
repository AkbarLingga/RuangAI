"""Menyamarkan data pribadi pada data mentah dan data siap mining.

Hasilnya dua arsip untuk pengumpulan laporan akhir:
- Mentah_<NIM>.7z      : data mentah yang dipakai alur, dengan identitas disamarkan
- SiapMining_<NIM>.7z  : 6.000 komentar hasil praproses, siap dipakai model

Setiap entitas diberi kode samaran yang konsisten. Penulis yang sama selalu
mendapat kode yang sama di semua file, dan ID komentar pada data mentah
memakai kode yang sama dengan source_id pada data siap mining.

Pemakaian:
    python analysis/samarkan_privasi.py 2401020003
"""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import pandas as pd
import py7zr

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_FILE = ROOT / "data" / "processed" / "social_ai_processed.csv"
OUT_DIR = ROOT / "docs"

RAW_FILES = {
    "YouTube": [
        "youtube/komentar_youtube_relevan_ai_impact_and_effects.csv",
        "youtube/komentar_youtube_relevan_ai_impact_and_effect.csv",
        "youtube/komentar_youtube_relevan_ai_impact_and_ai_effects.csv",
    ],
    "Reddit": ["reddit/reddit_ai_raw.csv", "reddit/reddit_ai_raw_batch2.csv"],
    "X": ["x/x_ai_raw.csv", "x/x_ai_raw_batch2.csv"],
}
PREFIX = {"YouTube": "YT", "Reddit": "RD", "X": "X"}
NOT_A_PERSON = {"", "[deleted]", "[removed]", "automoderator"}

MENTION = re.compile(r"@([A-Za-z0-9_][A-Za-z0-9_.\-]*[A-Za-z0-9_])")
REDDIT_USER = re.compile(r"(?<![\w/])/?u/([A-Za-z0-9_\-]{3,20})")
EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
PHONE = re.compile(r"(?<![\w+])(?:\+\d{1,3}[\s.\-]?\(?\d{2,4}\)?(?:[\s.\-]?\d{3,4}){2}|\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4})(?![\w])")
URL = re.compile(r"(?:https?://|www\.)\S+")
X_PREFIX = re.compile(r"^(RT\s+@?|@?)([A-Za-z0-9_]{1,15}):(?=\s)")
TWITTER_URL = re.compile(r"https?://(?:www\.|mobile\.)?(?:twitter|x)\.com/([A-Za-z0-9_]{1,15})(/status/(\d+))?[^\s)\]]*")
REDDIT_USER_URL = re.compile(r"https?://(?:www\.|old\.)?reddit\.com/u(?:ser)?/([A-Za-z0-9_\-]{3,20})[^\s)\]]*")
YOUTUBE_HANDLE_URL = re.compile(r"https?://(?:www\.|m\.)?youtube\.com/@([A-Za-z0-9_.\-]+)[^\s)\]]*")
TWITTER_RESERVED = {"i", "home", "search", "hashtag", "intent", "share", "explore", "settings"}


class Codebook:
    """Memberi kode samaran berurutan dan selalu sama untuk nilai yang sama."""

    def __init__(self, prefix: str, width: int):
        self.prefix, self.width, self.codes = prefix, width, {}

    def __call__(self, value: str) -> str:
        key = value.strip().lower()
        if key not in self.codes:
            self.codes[key] = f"{self.prefix}{len(self.codes) + 1:0{self.width}d}"
        return self.codes[key]


class Masker:
    def __init__(self):
        self.users = {p: Codebook(f"{PREFIX[p]}-U", 5) for p in PREFIX}
        self.posts = {p: Codebook(f"{PREFIX[p]}-K", 6) for p in PREFIX}
        self.reddit_threads = Codebook("RD-P", 5)
        self.emails = Codebook("EMAIL-", 3)
        self.phones = Codebook("TELP-", 3)
        self.counts = {"mention": 0, "email": 0, "telepon": 0, "url_akun": 0}

    def user(self, platform: str, name: str) -> str:
        name = (name or "").strip()
        if name.lower() in NOT_A_PERSON:
            return name
        return self.users[platform](name.lstrip("@"))

    def post(self, platform: str, post_id: str) -> str:
        post_id = (post_id or "").strip()
        return self.posts[platform](post_id) if post_id else ""

    def text(self, platform: str, value: str) -> str:
        if not value:
            return value

        def twitter(m):
            self.counts["url_akun"] += 1
            if m.group(1).lower() in TWITTER_RESERVED:
                return m.group(0)
            url = f"https://x.com/{self.user('X', m.group(1))}"
            return url + (f"/status/{self.post('X', m.group(3))}" if m.group(3) else "")

        def reddit_url(m):
            self.counts["url_akun"] += 1
            return f"https://reddit.com/u/{self.user('Reddit', m.group(1))}"

        def youtube_url(m):
            self.counts["url_akun"] += 1
            return f"https://youtube.com/@{self.user('YouTube', m.group(1))}"

        def email(m):
            self.counts["email"] += 1
            return self.emails(m.group(0))

        url_spans = [u.span() for u in URL.finditer(value)]

        def phone(m):
            if any(a <= m.start() < b for a, b in url_spans) or len(re.sub(r"\D", "", m.group(0))) < 10:
                return m.group(0)
            self.counts["telepon"] += 1
            return self.phones(re.sub(r"\D", "", m.group(0)))

        def mention(m):
            self.counts["mention"] += 1
            return "@" + self.user(platform, m.group(1))

        def reddit_user(m):
            self.counts["mention"] += 1
            return "u/" + self.user("Reddit", m.group(1))

        def x_prefix(m):
            name = m.group(2)
            if not m.group(1).startswith("RT") and name.lower() not in self.users["X"].codes:
                return m.group(0)
            self.counts["mention"] += 1
            return f"{m.group(1)}{self.user('X', name)}:"

        if platform == "X":
            value = X_PREFIX.sub(x_prefix, value)
        value = TWITTER_URL.sub(twitter, value)
        value = REDDIT_USER_URL.sub(reddit_url, value)
        value = YOUTUBE_HANDLE_URL.sub(youtube_url, value)
        value = EMAIL.sub(email, value)
        value = PHONE.sub(phone, value)
        value = MENTION.sub(mention, value)
        return REDDIT_USER.sub(reddit_user, value)


def mask_raw(m: Masker, platform: str, df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if platform == "YouTube":
        df["author"] = df["author"].map(lambda v: m.user("YouTube", v))
        df["comment_id"] = df["comment_id"].map(lambda v: m.post("YouTube", v))
        df["parent_comment_id"] = df["parent_comment_id"].map(lambda v: m.post("YouTube", v))
        df["text"] = df["text"].map(lambda v: m.text("YouTube", v))
    elif platform == "Reddit":
        thread = df["permalink"].str.extract(r"/comments/([^/]+)/", expand=False).fillna("")
        df["author"] = df["author"].map(lambda v: m.user("Reddit", v))
        df["comment_id"] = df["comment_id"].map(lambda v: m.post("Reddit", v))
        df["permalink"] = [
            f"r/{sub}/comments/{m.reddit_threads(t) if t else ''}/{cid}"
            for sub, t, cid in zip(df["subreddit"], thread, df["comment_id"])
        ]
        df["post_title"] = df["post_title"].map(lambda v: m.text("Reddit", v))
        df["body"] = df["body"].map(lambda v: m.text("Reddit", v))
    else:
        df["user"] = df["user"].map(lambda v: m.user("X", v))
        df["tweet_id"] = df["tweet_id"].map(lambda v: m.post("X", v))
        df["url"] = [f"https://x.com/{u}/status/{t}" for u, t in zip(df["user"], df["tweet_id"])]
        df["raw_text"] = df["raw_text"].map(lambda v: m.text("X", v))
    return df


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")


README_MENTAH = """Data mentah proyek Analisis Sentimen dan Topik Kekhawatiran terhadap AI di Media Sosial.
Isi: file mentah yang dipakai alur analisis (YouTube 3 file, Reddit 2 file, X 2 file), isi teks tidak diubah
kecuali bagian yang dapat mengidentifikasi orang.

Penyamaran privasi (kode konsisten: entitas yang sama selalu mendapat kode yang sama):
- Nama akun penulis (author/user) dan akun yang disebut di teks (@nama, u/nama, RT nama:) -> YT-U00001, RD-U00001, X-U00001
- ID komentar/tweet dan parent_comment_id -> YT-K000001, RD-K000001, X-K000001
  (kode ini sama dengan kolom source_id pada data siap mining)
- ID thread Reddit pada permalink -> RD-P00001
- URL tweet dan URL profil akun -> disusun ulang memakai kode samaran
- Alamat email dan nomor telepon di dalam teks -> EMAIL-001, TELP-001
Judul video, nama subreddit, kueri pencarian, dan hashtag tidak disamarkan karena bukan data pribadi.
[deleted] dan [removed] dibiarkan karena bukan nama orang.
"""

README_SIAP = """Data siap mining: 6.000 komentar (2.000 per platform) hasil praproses.
Tahap praproses: penyeragaman skema dan tanggal UTC, penghapusan duplikat ID, pembersihan teks,
penghapusan noise, penghapusan duplikat teks, filter bahasa Inggris, sampling seimbang (seed 42),
dan penandaan topik berbasis kata kunci.

Kolom:
- platform       : X, Reddit, atau YouTube
- source_id      : kode samaran komentar (sama dengan kode pada data mentah)
- date           : waktu komentar dalam UTC
- source_context : judul video, subreddit, atau kelompok kueri X
- engagement     : like (YouTube, X) atau score (Reddit)
- clean_text     : teks bersih yang menjadi masukan model RoBERTa
- topic          : satu atau beberapa topik, dipisah tanda titik koma

Akun yang masih tersebut di clean_text (misalnya u/nama) sudah diganti kode samaran yang sama dengan data mentah.
"""


def main(nim: str) -> None:
    m = Masker()
    raw = {}
    author_col = {"YouTube": "author", "Reddit": "author", "X": "user"}
    for platform, files in RAW_FILES.items():
        for rel in files:
            raw[rel] = pd.read_csv(RAW_DIR / rel, dtype=str, keep_default_na=False)
            for name in raw[rel][author_col[platform]]:
                m.user(platform, name)  # daftarkan semua penulis dulu agar nama di teks dikenali
    mentah = {"BACA_SAYA.txt": README_MENTAH.encode("utf-8")}
    for platform, files in RAW_FILES.items():
        for rel in files:
            df = raw[rel]
            mentah[rel] = to_csv_bytes(mask_raw(m, platform, df))
            print(f"mentah  {rel}: {len(df)} baris")

    data = pd.read_csv(PROCESSED_FILE, dtype=str, keep_default_na=False)
    siap = data[["platform", "source_id", "date", "source_context", "engagement", "clean_text", "topic"]].copy()
    known = {p: set(m.posts[p].codes) for p in PREFIX}
    missing = [(p, s) for p, s in zip(siap["platform"], siap["source_id"]) if s.strip().lower() not in known[p]]
    if missing:
        raise SystemExit(f"{len(missing)} source_id tidak ditemukan di data mentah, contoh: {missing[:3]}")
    siap["source_id"] = [m.post(p, s) for p, s in zip(siap["platform"], siap["source_id"])]
    siap["clean_text"] = [m.text(p, t) for p, t in zip(siap["platform"], siap["clean_text"])]
    siap_files = {"BACA_SAYA.txt": README_SIAP.encode("utf-8"), "siap_mining_6000.csv": to_csv_bytes(siap)}
    print(f"siap mining: {len(siap)} baris")

    for name, files in ((f"Mentah_{nim}.7z", mentah), (f"SiapMining_{nim}.7z", siap_files)):
        path = OUT_DIR / name
        path.unlink(missing_ok=True)
        with py7zr.SevenZipFile(path, "w") as archive:
            for arcname, content in files.items():
                archive.writestr(content, arcname)
        print(f"ditulis {path} ({path.stat().st_size / 1024:.0f} KB)")

    users = {p: len(m.users[p].codes) for p in PREFIX}
    posts = {p: len(m.posts[p].codes) for p in PREFIX}
    print("kode akun:", users, "kode komentar:", posts, "thread reddit:", len(m.reddit_threads.codes))
    print("penggantian di teks:", m.counts, "email unik:", len(m.emails.codes), "telepon unik:", len(m.phones.codes))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "NIM")
