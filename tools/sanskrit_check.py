#!/usr/bin/env python3
"""Screen OCR'd Sanskrit text with Vidyut morphology.

Vidyut's analyses provide the lemma used for lookup. Nothing is corrected silently.
Words stay unassessed when Vidyut or its data are unavailable.

Usage:
  python3 tools/sanskrit_check.py page.txt
  python3 tools/sanskrit_check.py page.txt --json out.json
  cat page.txt | python3 tools/sanskrit_check.py -
Data dir: $VIDYUT_DATA, else rag/lexicon-data/vidyut-data
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

DEFAULT_DATA = Path(os.environ.get(
    "VIDYUT_DATA",
    Path(__file__).resolve().parents[1] / "rag" / "lexicon-data" / "vidyut-data",
)).expanduser()
# Devanagari danda, double danda, digits and punctuation are not words.
PUNCT = re.compile("[\u0964\u0965\u0970\u0971\u200c\u200d0-9]+|[^\\w\u0900-\u097F]+")
WORD = re.compile(r"[\u0900-\u0963\u0971]+")

SOURCES = [
    {
        "id": "vidyut",
        "name": "Vidyut",
        "licence": "MIT software; source-specific data licences",
        "attribution": "Vidyut by Ambuda; bundled data sources as listed in the adjacent notices",
    },
    {
        "id": "cologne_mw",
        "name": "Monier-Williams standalone headwords",
        "licence": "CC BY-NC-SA 3.0 (upstream mwheader.xml)",
        "attribution": "Monier-Williams, Sanskrit-English Dictionary (1899), digitized by the Cologne Digital Sanskrit Dictionaries",
        "detail": "No standalone SLP1/Devanagari headword list is loaded. Vidyut's aggregate data draws on this source; its upstream header says CC BY-NC-SA 3.0, not CC BY-SA 4.0.",
    },
    {
        "id": "dcs",
        "name": "Digital Corpus of Sanskrit word-form list",
        "licence": "CC BY 4.0",
        "attribution": "Digital Corpus of Sanskrit (DCS)",
        "detail": "Vidyut Chedaka uses DCS training data; the separate DCS word-form list is not loaded.",
    },
    {
        "id": "who_2022",
        "name": "WHO International Standard Terminologies on Ayurveda 2022",
        "licence": "CC BY-NC-SA 3.0 IGO",
        "attribution": "WHO International Standard Terminologies on Ayurveda (2022)",
        "detail": "Not loaded: the recorded licence is non-commercial; redistribution permission is required.",
    },
    {
        "id": "namaste",
        "name": "NAMASTE",
        "licence": "No published licence found",
        "attribution": "Ministry of Ayush, Government of India",
        "detail": "Not loaded: no redistribution licence is recorded.",
    },
    {
        "id": "bis_is_18706",
        "name": "BIS IS 18706",
        "licence": "Licence not verified",
        "attribution": "Bureau of Indian Standards, IS 18706",
        "detail": "Terminology file is not installed.",
    },
]


def source_status(vidyut_loaded, vidyut_detail="", dcs_used=False):
    statuses = []
    for source in SOURCES:
        status = {
            "id": source["id"],
            "name": source["name"],
            "licence": source["licence"],
            "attribution": source["attribution"],
            "status": (
                "loaded" if vidyut_loaded and source["id"] == "vidyut"
                else "used" if vidyut_loaded and source["id"] == "cologne_mw"
                else "used" if dcs_used and source["id"] == "dcs"
                else "missing"
            ),
        }
        detail = vidyut_detail if source["id"] == "vidyut" and not vidyut_loaded else source.get("detail", "")
        if detail:
            status["detail"] = detail
        statuses.append(status)
    return statuses


def load(data_dir):
    try:
        from vidyut.cheda import Chedaka
        from vidyut.kosha import Kosha
        from vidyut.lipi import Scheme, transliterate
    except ImportError as error:
        if error.name == "vidyut":
            raise RuntimeError("Vidyut is not installed. Run: pip install vidyut") from error
        raise
    if not (data_dir / "kosha").is_dir():
        raise RuntimeError(
            f"Vidyut data is missing from {data_dir}. Download it with "
            'python3 -c "import vidyut; vidyut.download_data(\'$VIDYUT_DATA\')"'
        )
    return Kosha(str(data_dir / "kosha")), Chedaka(str(data_dir)), transliterate, Scheme


def lookup_forms(slp1):
    forms = [slp1]
    if slp1.endswith("M"):
        forms.append(slp1[:-1] + "m")
    if slp1.endswith("H"):
        forms.extend((slp1[:-1] + "s", slp1[:-1] + "r"))
    return forms


def entries_for_form(slp1, kosha):
    return [entry for form in lookup_forms(slp1) for entry in kosha.get(form)]


def entries_for_token(token, kosha):
    entries = token.data
    if entries:
        return entries if isinstance(entries, (list, tuple)) else [entries]
    return entries_for_form(token.text, kosha)


def lemma_candidates(entries):
    return sorted({entry.lemma for entry in entries if getattr(entry, "lemma", None)})


def make_report(text, lines, tokens, statuses):
    loaded = [source for source in statuses if source["status"] in {"loaded", "used"}]
    missing = [source["name"] for source in statuses if source["status"] != "loaded"]
    attribution = (
        "Lexicon attribution: " + "; ".join(
            f'{source["attribution"]} ({source["licence"]})' for source in loaded
        ) + "."
        if loaded else "Lexicon attribution: no source data was loaded."
    )
    recognised = sum(token["status"] == "matched" for token in tokens)
    uncertain = sum(token["status"] == "uncertain" for token in tokens)
    return {
        "original": text,
        "danda_suggestion": text.replace("||", "॥").replace("|", "।"),
        "danda_applied_to_original": False,
        "lines": lines,
        "words": tokens,
        "recognised_count": recognised,
        "total_count": len(tokens),
        "uncertain_count": uncertain,
        "lexicon_loaded": bool(loaded),
        "source_status": statuses,
        "missing_lexicons": missing,
        "attribution_line": attribution,
        "note": (
            "Vidyut lemmas are used for lookup. Unmatched words stay uncertain; no text is corrected."
            if loaded else "No lexicon is loaded. Words are unassessed, not marked uncertain. Nothing was auto-corrected."
        ),
    }


def analyse(text, data_dir=DEFAULT_DATA):
    try:
        kosha, chedaka, tr, scheme = load(data_dir)
    except RuntimeError as error:
        lines = []
        for number, line in enumerate(text.splitlines(), 1):
            words = WORD.findall(PUNCT.sub(" ", line))
            if words:
                lines.append({
                    "line": number,
                    "text": line,
                    "tokens": [{
                        "word": word,
                        "status": "unavailable",
                        "corrected": False,
                        "note": "Vidyut is not available; this word has not been assessed.",
                    } for word in words],
                })
        words = [token for item in lines for token in item["tokens"]]
        return make_report(text, lines, words, source_status(False, str(error)))

    lines = []
    all_words = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        words = WORD.findall(PUNCT.sub(" ", line))
        if not words:
            continue
        checked = []
        for word in words:
            slp1 = tr(word, scheme.Devanagari, scheme.Slp1)
            entries = entries_for_form(slp1, kosha)
            split = []
            if not entries:
                # Try sandhi segmentation only when the complete OCR token has no analysis.
                for token in chedaka.run(slp1):
                    token_entries = entries_for_token(token, kosha)
                    if not token_entries:
                        split = []
                        break
                    entries.extend(token_entries)
                    split.append(tr(token.text, scheme.Slp1, scheme.Devanagari))
            lemmas = lemma_candidates(entries)
            if lemmas:
                item = {
                    "word": word,
                    "slp1": slp1,
                    "lemma_candidates_slp1": lemmas,
                    "lemma_candidates_devanagari": [
                        tr(lemma, scheme.Slp1, scheme.Devanagari) for lemma in lemmas
                    ],
                    "status": "matched",
                    "corrected": False,
                    "source_id": "vidyut",
                    "source_name": "Vidyut",
                    "licence": "MIT software; linguistic-data sources have source-specific licences",
                    "grammar": "Vidyut morphological analysis",
                }
                if len(lemmas) == 1:
                    item["lemma_slp1"] = lemmas[0]
                    item["lemma_devanagari"] = tr(lemmas[0], scheme.Slp1, scheme.Devanagari)
                if split:
                    item["sandhi_split_candidates"] = split
                checked.append(item)
            else:
                checked.append({
                    "word": word,
                    "slp1": slp1,
                    "status": "uncertain",
                    "corrected": False,
                    "note": "Vidyut did not return a morphological analysis. Not corrected.",
                })
        if checked:
            lines.append({"line": number, "text": line, "tokens": checked})
            all_words.extend(checked)
    return make_report(text, lines, all_words, source_status(True, dcs_used=True))


def main():
    ap = argparse.ArgumentParser(description="Screen OCR'd Sanskrit with Vidyut")
    ap.add_argument("file", help="text file, or - for stdin")
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA, help="Vidyut data directory")
    ap.add_argument("--json", dest="json_out", help="also write a JSON report here")
    ap.add_argument("--json-stdout", action="store_true", help="write only the JSON report to stdout")
    ap.add_argument("--quiet", action="store_true", help="only print the summary")
    args = ap.parse_args()

    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    report = analyse(text, args.data.expanduser())
    if args.json_stdout:
        print(json.dumps(report, ensure_ascii=False))
        return
    if not args.quiet:
        for item in report["lines"]:
            print(f'{item["line"]:4}  {item["text"].strip()}')
            marked = " ".join(
                f'[?{token["word"]}]' if token["status"] == "uncertain" else token["word"]
                for token in item["tokens"]
            )
            print(f"      {marked}")
    pct = (100.0 * report["recognised_count"] / report["total_count"]) if report["total_count"] else 0.0
    print(f'\n{report["recognised_count"]} of {report["total_count"]} words recognised ({pct:.1f}%).')
    if report["missing_lexicons"]:
        print("Missing lexicons: " + "; ".join(report["missing_lexicons"]))
    print(report["attribution_line"])
    print("Screening aid only. Not an accuracy figure.")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"JSON written to {args.json_out}")


if __name__ == "__main__":
    main()
