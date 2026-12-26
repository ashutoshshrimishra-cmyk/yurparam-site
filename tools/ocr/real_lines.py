#!/usr/bin/env python3
"""Training lines (.lstmf) from real scanned pages whose text has been checked.

  python3 tools/ocr/real_lines.py pages.json TESSDATA_DIR MODEL OUTPUT.lstmf

pages.json: [[group, picture, file with the right text, one printed line per line], ...]. The page is cut into lines with
the present model, each line is paired with the checked line nearest to it, and pairs that differ too much are left out.
Every line is written twice, with ink, size and noise changed a little. Use only pages you have the right to train on,
and never pages that are also used to measure the model.
"""

import difflib
import json
import random
import re
import struct
import subprocess
import sys
import unicodedata
from pathlib import Path

import cv2
import numpy as np


def like(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def page_lines(picture, truth, tessdata, model):
    text = unicodedata.normalize("NFC", Path(truth).read_text(encoding="utf-8"))
    right = [re.sub(r"\s+", " ", re.sub("[\u200b-\u200d]", "", t)).strip() for t in text.split("\n")]
    right = [t for t in right if len(t) > 5]
    image = cv2.imread(picture, 0)
    command = ["tesseract", picture, "-", "--tessdata-dir", tessdata, "-l", model]
    command += ["-c", "tessedit_create_tsv=1", "-c", "tessedit_create_txt=0"]
    found = {}
    for row in subprocess.run(command, capture_output=True, text=True).stdout.split("\n")[1:]:
        cell = row.split("\t")
        if cell[0] == "4":
            found[tuple(cell[2:5])] = [list(map(int, cell[6:10])), ""]
        elif cell[0] == "5":
            found[tuple(cell[2:5])][1] += cell[11] + " "
    for (x, y, w, h), read in found.values():
        read = read.replace("\u200c", "").strip()
        if len(read) < 6 or not right:
            continue
        best = max(right, key=lambda t: like(read, t))
        if like(read, best) >= 0.72 and abs(len(read) - len(best)) <= max(3, len(best) * 0.12):
            yield image[max(0, y - 4) : y + h + 4, max(0, x - 6) : x + w + 6], best


def changed(image, pick, noise):
    ink = pick.choice([-3, -2, 0, 0, 0, 2, 3])
    if ink:
        shape = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (abs(ink), abs(ink)))
        image = (cv2.erode if ink > 0 else cv2.dilate)(image, shape)
    size = pick.uniform(0.38, 1.0)
    image = cv2.resize(image, None, fx=size * pick.uniform(0.92, 1.08), fy=size, interpolation=cv2.INTER_AREA)
    if pick.random() < 0.5:
        soft = cv2.GaussianBlur(image, (0, 0), pick.uniform(0.4, 0.9)).astype(float)
        image = np.clip(soft + noise.normal(0, pick.uniform(0, 14), image.shape), 0, 255).astype(np.uint8)
    if pick.random() < 0.4:
        image = np.where(image < pick.randint(100, 170), 0, 255).astype(np.uint8)
    width = max(48, round(image.shape[1] * 48 / image.shape[0]))
    return cv2.resize(image, (width, 48), interpolation=cv2.INTER_AREA)


def text_field(data):
    return struct.pack("<I", len(data)) + data


def main(pages, tessdata, model, target):
    pick, noise, out = random.Random(4), np.random.default_rng(4), []
    for _, picture, truth in json.load(open(pages, encoding="utf-8")):
        for image, text in page_lines(picture, truth, tessdata, model):
            label = re.sub("्(?=$|[^\u0900-\u097f])", "्\u200c", text).encode()
            for _ in range(2):
                line = changed(image, pick, noise)
                png = cv2.imencode(".png", line)[1].tobytes()
                head = b"\x01" + text_field(target.encode()) + struct.pack("<i", len(out)) + text_field(png)
                box = struct.pack("<I4h", 1, 0, 0, line.shape[1], 48) + struct.pack("<I", 1)
                out.append(head + text_field(b"") + text_field(label) + box + text_field(label) + b"\x00")
    Path(target).write_bytes(struct.pack("<I", len(out)) + b"".join(out))
    print(len(out), "lines")


if __name__ == "__main__":
    main(*sys.argv[1:5])
