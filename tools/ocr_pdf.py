#!/usr/bin/env python3
"""Get text out of a PDF: use its text layer if it has one, else OCR the pages.

OCR runs offline with Tesseract and the Sanskrit model, so no API key, no
quota and nothing leaves the machine. Output is raw OCR, not proofread.

  python3 tools/ocr_pdf.py book.pdf -o book.txt
  python3 tools/ocr_pdf.py book.pdf -o book.txt --pages 1-10 --lang san+eng
  python3 tools/ocr_pdf.py book.pdf --force-ocr

Needs: poppler-utils (pdftotext, pdftoppm), tesseract-ocr, and san.traineddata
in the directory given by --tessdata (default ~/tessdata).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

MAX_MB = 4


def need(tool):
    if not shutil.which(tool):
        sys.exit(f"{tool} is not installed. See the install notes in this file's header.")


def text_layer(pdf, first, last):
    cmd = ["pdftotext", "-layout"]
    if first:
        cmd += ["-f", str(first)]
    if last:
        cmd += ["-l", str(last)]
    cmd += [pdf, "-"]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300).stdout
    except Exception:
        return ""


def ocr(pdf, first, last, lang, dpi, tessdata, psm):
    """Rasterise the pages once and read them with one Tesseract model."""
    env = dict(os.environ, TESSDATA_PREFIX=tessdata)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["pdftoppm", "-r", str(dpi), "-gray", "-png"]
        if first:
            cmd += ["-f", str(first)]
        if last:
            cmd += ["-l", str(last)]
        cmd += [pdf, os.path.join(tmp, "p")]
        subprocess.run(cmd, check=True, timeout=1800)
        pages = sorted(f for f in os.listdir(tmp) if f.endswith(".png"))
        if not pages:
            sys.exit("pdftoppm produced no pages.")
        for i, page in enumerate(pages, 1):
            print(f"  OCR page {i} of {len(pages)} ...", file=sys.stderr, flush=True)
            r = subprocess.run(
                ["tesseract", os.path.join(tmp, page), "stdout", "-l", lang,
                 "--oem", "1", "--psm", str(psm), "--dpi", str(dpi),
                 "-c", "preserve_interword_spaces=1"],
                capture_output=True, text=True, env=env, timeout=600,
            )
            if r.returncode != 0:
                print(f"  page {i} failed: {r.stderr.strip()[:200]}", file=sys.stderr)
            out.append(f"\n--- page {i} ---\n" + r.stdout)
    return "".join(out)


def main():
    ap = argparse.ArgumentParser(description="PDF to text, with Sanskrit OCR when needed")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out", help="write the text here (default: stdout)")
    ap.add_argument("--pages", help="page range, e.g. 1-10")
    ap.add_argument("--lang", default="Devanagari",
                    help="main tesseract model (Devanagari reads printed verse best in our tests)")
    ap.add_argument("--second-lang", default="san",
                    help="model for the second reading used by --two-pass")
    ap.add_argument("--two-pass", action="store_true",
                    help="read the pages twice and write the second reading beside the first")
    ap.add_argument("--dpi", type=int, default=400)
    ap.add_argument("--psm", type=int, default=6, help="6 = one block of text; 3 = auto")
    ap.add_argument("--tessdata", default=os.path.expanduser("~/tessdata"))
    ap.add_argument("--force-ocr", action="store_true", help="ignore the text layer")
    ap.add_argument("--max-mb", type=float, default=MAX_MB)
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        sys.exit(f"No such file: {args.pdf}")
    with open(args.pdf, "rb") as f:
        if f.read(5) != b"%PDF-":
            sys.exit("That file is not a PDF (it does not start with %PDF-).")
    mb = os.path.getsize(args.pdf) / 1e6
    if mb > args.max_mb:
        sys.exit(f"File is {mb:.1f} MB, over the {args.max_mb} MB limit.")

    first = last = None
    if args.pages:
        bits = args.pages.split("-")
        first = int(bits[0])
        last = int(bits[-1])

    need("pdftotext")
    text, source = "", "text layer"
    if not args.force_ocr:
        text = text_layer(args.pdf, first, last)
    if args.force_ocr or len(text.strip()) < 40:
        need("pdftoppm")
        need("tesseract")
        if not os.path.isfile(os.path.join(args.tessdata, args.lang.split("+")[0] + ".traineddata")):
            sys.exit(f"No {args.lang.split('+')[0]}.traineddata in {args.tessdata}.")
        print("No usable text layer; running OCR.", file=sys.stderr)
        text = ocr(args.pdf, first, last, args.lang, args.dpi, args.tessdata, args.psm)
        source = f"tesseract {args.lang} at {args.dpi} dpi"

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"{len(text)} characters written to {args.out} (from the {source}).", file=sys.stderr)
    else:
        sys.stdout.write(text)

    if args.two_pass and args.out and source != "text layer":
        second_path = os.path.splitext(args.out)[0] + ".second.txt"
        print(f"Second reading with {args.second_lang} ...", file=sys.stderr)
        second = ocr(args.pdf, first, last, args.second_lang, args.dpi, args.tessdata, args.psm)
        with open(second_path, "w", encoding="utf-8") as f:
            f.write(second)
        print(f"Second reading written to {second_path}.", file=sys.stderr)
        print(f"Compare them: python3 tools/sanskrit_vidyut.py {args.out} --second {second_path}",
              file=sys.stderr)
    print("Raw output. Not proofread. Check it before using any line as a quotation.",
          file=sys.stderr)


if __name__ == "__main__":
    main()
