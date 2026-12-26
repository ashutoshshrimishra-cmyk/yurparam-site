#!/usr/bin/env python3
"""Practice lines that look like old Devanagari printing, as a multi-page TIFF with a WordStr box file for Tesseract.

  python3 tools/ocr/make_lines.py SEED COUNT OUTPUT_NAME

Runs in a work folder that has:
  ttf/                  fonts under the SIL Open Font License (tools/ocr/fonts.py, and Shobhika)
  corpus.json           lines of Devanagari text; made from cls/classical_passages.jsonl when it is missing
  dv.lstm-unicharset    signs the starting model knows (combine_tessdata -u Devanagari.traineddata dv.)
CORP names another text file; FOCUS=1 keeps only lines rich in the signs old print loses most (repha, rakar and so on).
Caraka Su. 1 and 26 are never used: they are on the test pages.
"""

import json
import random
import re
import sys
import os
import unicodedata
import numpy as np
import cv2
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rag"))
import text_normalize as tn


def corpus():
    f = os.environ.get("CORP", "corpus.json")
    if os.path.exists(f):
        return json.load(open(f))
    out = []
    skip = []
    for row in open("cls/classical_passages.jsonl"):
        p = json.loads(row)
        r = p["canonical_reference"] or p["xml_id"] or ""
        src = p["source"]["source_id"]
        # Caraka Su. 1 and 26 are in the test pages, so they are never trained on
        if (
            src.startswith("sarit_car")
            and str(p["sthana"].get("number")) == "1"
            and str(p["adhyaya"].get("number")) in ("1", "26")
        ):
            skip.append(r)
            continue
        t = p["text"]
        if src.startswith("sarit_ast"):
            t = re.sub(r"(?<=\w)-(?=\w)", "", t).replace("'-", "'").replace("-", "")
        if src.startswith("sarit_car"):
            t = re.sub(r"'a(?=[^\W\d_])", "'", t).replace("//", " || ").replace("/", " | ")
        t = re.sub(r"[^\w\s'|.,;:?!()\-\u0300-\u036f]", " ", t)
        d = tn.iast_to_deva(t)
        d = re.sub(r"[A-Za-zÀ-ɏḀ-ỿ]+", " ", d)
        d = re.sub(r"[ \t\n]+", " ", d).strip()
        if len(d) > 12:
            out.append(d)
    print("left out for the test:", len(skip), skip[:2], skip[-2:])
    json.dump(out, open(f, "w"), ensure_ascii=False)
    return out


V = {"अ": "", "आ": "ा", "इ": "ि", "ई": "ी", "उ": "ु", "ऊ": "ू", "ऋ": "ृ", "ए": "े", "ऐ": "ै", "ओ": "ो", "औ": "ौ"}


def printed(t, R):
    """Join words the way printed books do: तत् अत्र -> तदत्र is not attempted, only final consonant + vowel / consonant."""
    if R.random() < 0.75:
        t = re.sub(r"([क-ह])् ([अआइईउऊऋएऐओऔ])", lambda m: m[1] + V[m[2]], t)
    if R.random() < 0.6:
        t = re.sub(r"([क-ह]्) (?=[क-ह])", r"\1", t)
    t = t.replace(" ऽ", "ऽ")
    if R.random() < 0.7:
        t = re.sub(r"म् (?=[क-ह])", "ं ", t)
    if R.random() < 0.5:
        t = re.sub(r"[ङञणनम]्(?=[कखगघचछजझटठडढतथदधपफबभ])", "ं", t) if R.random() < 0.4 else t
    return t


D = "०१२३४५६७८९"


def num(R, n=3):
    return "".join(R.choice(D) for _ in range(R.randint(1, n)))


def lines(T, R):
    H = [
        "सूत्रस्थानम्",
        "निदानस्थानम्",
        "चिकित्सितस्थानम्",
        "शारीरस्थानम्",
        "विमानस्थानम्",
        "कल्पस्थानम्",
        "सिद्धिस्थानम्",
        "उत्तरतन्त्रम्",
        "चरकसंहिता",
        "सुश्रुतसंहिता",
        "अष्टाङ्गहृदयम्",
        "अध्यायः",
    ]
    while True:
        r = R.random()
        if r < 0.05:
            yield R.choice(
                [
                    f"{num(R)} {R.choice(H)} ।",
                    f"{R.choice(H)} {num(R)}",
                    f"( {num(R)} ) {R.choice(H)}",
                    f"अ० {num(R, 2)} ]  {R.choice(H)}  {num(R)}",
                ]
            )
            continue
        i = R.randrange(len(T) - 3)
        t = printed(" ".join(T[i : i + 3]), R)
        w = t.split(" ")
        a = R.randrange(max(1, len(w) - 3))
        L = R.randint(12, 62)
        s = ""
        for x in w[a:]:
            if len(s) + len(x) > L and s:
                if len(x) > 8 and R.random() < 0.35:
                    c = clusters(x)
                    k = R.randint(1, len(c) - 1) if len(c) > 1 else 1
                    s += " " + "".join(c[:k]) + "-"
                break
            s = (s + " " + x).strip()
        if R.random() < 0.12:
            q = s.split(" ")
            q.insert(
                R.randrange(len(q) + 1),
                R.choice(
                    [
                        num(R) + "।" + num(R),
                        "(" + R.choice(q).strip("-।॥|") + ")",
                        "[" + num(R) + "]",
                        num(R),
                        "-",
                        "“" + R.choice(q).strip("-।॥|") + "”",
                        R.choice("१२३४५६") + ".",
                    ]
                ),
            )
            s = " ".join(q)
        if R.random() < 0.3:
            s = re.sub(r"॥ ([०-९]+) ॥", lambda m: R.choice(["॥%s॥", "॥ %s॥", "॥%s ॥"]) % m[1], s)
        if R.random() < 0.3:
            s = re.sub(r" ([।॥])", r"\1", s)
        if len(s) > 4:
            yield s


def clusters(s):
    return re.findall(r"(?:[क-ह]़?्)*[क-ह]़?[ऀ-ःा-्ॢॣ]*|.", s)


F = []


def fonts():
    W = {
        "Shobhika-Regular": 9,
        "Shobhika-Bold": 6,
        "tiro-devanagari-sanskrit": 5,
        "tiro-devanagari-hindi": 2,
        "sahitya": 2,
        "sura": 2,
        "sumana": 1.5,
        "kadwa": 1.5,
        "martel": 1.5,
        "noto-serif": 2,
        "karma": 1,
        "halant": 1,
        "vesper": 1,
        "eczar": 0.7,
        "noto-sans": 0.7,
        "mukta": 0.5,
        "yantramanav": 0.4,
        "cambay": 0.4,
        "biryani": 0.2,
        "laila": 0.3,
        "kurale": 0.3,
        "arya": 0.2,
        "palanquin": 0.2,
        "rajdhani": 0.1,
    }
    for f in sorted(os.listdir("ttf")):
        w = [v for k, v in W.items() if f.startswith(k)]
        if w:
            F.append(("ttf/" + f, w[0]))


fonts()

CMAP = {f: set(TTFont(f).getBestCmap()) for f, _ in F}
FC = {}


def render(s, R, np_r, hard):
    f = R.choices([x[0] for x in F], [x[1] for x in F])[0]
    if any(ord(c) not in CMAP[f] and c != " " for c in s):
        f = "ttf/Shobhika-Regular.otf"
    if any(ord(c) not in CMAP[f] and c != " " for c in s):
        return None
    sz = 72
    ft = FC.setdefault(f, ImageFont.truetype(f, sz, layout_engine=ImageFont.Layout.RAQM))
    x = 20
    im = Image.new("L", (int(ft.getlength(s) * 1.7) + 300, 190), 255)
    d = ImageDraw.Draw(im)
    sp = R.uniform(0.7, 2.2) if R.random() < 0.6 else 1
    for w in s.split(" "):
        d.text((x, 125), w, font=ft, fill=0, anchor="ls", language="sa")
        x += ft.getlength(w) + ft.getlength(" ") * sp * R.uniform(0.8, 1.2)
    a = np.asarray(im)[:, : int(x) + 20].copy()
    ink = a < 128
    ys = np.where(ink.any(1))[0]
    if len(ys) < 5:
        return None
    # metal type: the headline is cut between pieces of type, which also sit a little up or down
    if R.random() < (0.8 if hard else 0.35):
        row = ink.sum(1)
        hl = int(np.argmax(row))
        band = ink[max(0, hl - 7) : hl + 8].any(0)
        rest = ink.copy()
        rest[max(0, hl - 7) : hl + 8] = False
        only = band & ~rest.any(0)
        p = R.uniform(0.3, 1)
        parts = []
        last = 0
        c = 0
        n = a.shape[1]
        while c < n:
            if only[c]:
                e = c
                while e < n and only[e]:
                    e += 1
                if e - c >= 2 and R.random() < p:
                    k = (c + e) // 2
                    parts.append((last, k))
                    last = k
                c = e
            else:
                c += 1
        parts.append((last, n))
        out = []
        for row, r in parts:
            g = a[:, row:r]
            dy = R.choice([0, 0, 0, 1, -1, 2, -2]) if hard else 0
            if dy:
                g = np.roll(g, dy, 0)
            out.append(g)
            out.append(np.full((a.shape[0], R.choice([0, 1, 2, 3, 4, 6])), 255, np.uint8))
        a = np.concatenate(out, 1)
    ys = np.where((a < 128).any(1))[0]
    a = a[max(0, ys[0] - R.randint(-1, 22)) : ys[-1] + R.randint(0, 22)]
    if R.random() < 0.5:
        a = cv2.resize(a, (int(a.shape[1] * R.uniform(0.85, 1.15)), a.shape[0]))
    if hard:
        k = R.choice([-3, -2, -2, 0, 0, 0, 2, 2, 3, 4])
        if k:
            e = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (abs(k), abs(k)))
            a = (cv2.erode if k > 0 else cv2.dilate)(a, e)
        # uneven ink: a slow random field moves the threshold, so strokes thicken and break
        b = cv2.GaussianBlur(a, (0, 0), R.uniform(1, 3.2)).astype(np.float32)
        h, w = a.shape
        n1 = cv2.resize(
            np_r.normal(0, 1, (max(2, h // 12), max(2, w // 12))).astype(np.float32),
            (w, h),
            interpolation=cv2.INTER_CUBIC,
        )
        n2 = cv2.GaussianBlur(np_r.normal(0, 1, (h, w)).astype(np.float32), (0, 0), R.uniform(1, 2.5))
        n2 /= n2.std() + 1e-6
        b += n1 * R.uniform(0, 28) + n2 * R.uniform(0, 38)
        a = np.where(b < R.uniform(105, 165), 0, 255).astype(np.uint8)
        if R.random() < 0.5:
            q = np_r.random((h, w)) < R.uniform(0, 0.0008)
            a[cv2.dilate(q.astype(np.uint8), np.ones((R.randint(1, 4), R.randint(1, 4)), np.uint8)) > 0] = 0
    if R.random() < 0.6:
        h, w = a.shape
        an = R.uniform(-0.7, 0.7)
        M = cv2.getRotationMatrix2D((w / 2, h / 2), an, 1)
        pad = int(abs(np.sin(np.radians(an))) * w / 2) + 1
        M[1, 2] += pad
        a = cv2.warpAffine(a, M, (w, h + 2 * pad), borderValue=255)
    t = R.uniform(22, 40) if hard and R.random() < 0.65 else R.uniform(40, 64)
    h, w = a.shape
    k = t / h * 1.0
    a = cv2.resize(a, (max(8, int(w * k)), max(8, int(h * k))), interpolation=cv2.INTER_AREA)
    if hard and R.random() < 0.6:
        q = [1, R.randint(35, 90)]
        a = cv2.imdecode(cv2.imencode(".jpg", a, q)[1], 0)
    if R.random() < 0.35:
        a = np.where(a < R.randint(110, 175), 0, 255).astype(np.uint8)
    if not hard or R.random() < 0.3:
        g = R.uniform(0, 45)
        a = np.clip(a * (255 - g) / 255 + R.uniform(0, g) + np_r.normal(0, R.uniform(0, 6), a.shape), 0, 255).astype(
            np.uint8
        )
    return (
        a if a.shape[0] >= 48 else cv2.resize(a, (int(a.shape[1] * 48 / a.shape[0]), 48), interpolation=cv2.INTER_CUBIC)
    )


def main(seed, n, out, hard_p=0.75):
    U = set("".join(row.split(" ")[0] for row in open("dv.lstm-unicharset").read().split("\n")[1:] if row)) | set(
        " \u200c"
    )
    prev = None
    R = random.Random(seed)
    nr = np.random.default_rng(seed)
    T = corpus()
    it = lines(T, R)
    ims = []
    box = []
    while len(ims) < n:
        s = unicodedata.normalize("NFC", next(it))
        if set(s) - U or re.search(r"(?:^|[^\u0900-\u0963])[\u0901-\u0903\u093e-\u094d]|[\u093e-\u094c]{2}", s):
            continue
        if os.environ.get("FOCUS") and len(re.findall("र्[क-ह]|्र|ृ|ै|ौ|ङ्|ष्ठ|ष्ट|ळ|द्[क-ह]|ह्|भ|झ|घ|ध", s)) < len(s) / 9:
            continue
        a = render(s, R, nr, R.random() < hard_p)
        if a is None or a.shape[1] > 2600 or a.shape[1] < 60:
            continue
        own = a
        if prev is not None and R.random() < 0.3:  # bits of the lines above and below
            a = a.copy()
            w = min(a.shape[1], prev.shape[1])
            k = R.randint(1, 5)
            if R.random() < 0.5:
                a[:k, :w] = np.minimum(a[:k, :w], prev[-k - 6 : -6, :w])
            else:
                a[-k:, :w] = np.minimum(a[-k:, :w], prev[8 : 8 + k, :w])
        prev = own
        z = re.sub(r" +", " ", s).strip()
        z = re.sub(r"्(?=$|[^\u0900-\u097f])", "्\u200c", z)
        h, w = a.shape
        k = len(ims)
        box += [f"WordStr 0 0 {w} {h} {k} #{z}", f"\t 0 0 {w} {h} {k}"]
        ims.append(Image.fromarray(a))
    ims[0].save(out + ".tif", save_all=True, append_images=ims[1:], compression="tiff_lzw", dpi=(300, 300))
    open(out + ".box", "w").write("\n".join(box) + "\n")


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
