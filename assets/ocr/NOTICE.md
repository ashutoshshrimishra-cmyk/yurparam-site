# Sanskrit OCR: sources and licences

| File | Made from | Licence |
|---|---|---|
| `anv.traineddata.gz` (reading model) | Tesseract `tessdata_best` script/Devanagari, trained further here on lines we drew ourselves and 253 lines of real print | Base model: Apache 2.0, https://github.com/tesseract-ocr/tessdata_best |
| `verses.json` | Carakasaṃhitā and Aṣṭāṅgahṛdayasaṃhitā of SARIT; Suśrutasaṃhitā of the Suśruta Project. Changed: written in Devanagari, hyphens, notes and editorial marks removed | CC BY-SA 3.0. This file is under the same licence |
| `words.txt` | Words that occur in the SARIT texts marked CC BY-SA 3.0 or 4.0 | CC BY-SA 4.0 |

Links: https://github.com/sarit/SARIT-corpus , https://github.com/sushrutaproject1/Sushrutasamhita_Saktumiva2 ,
https://creativecommons.org/licenses/by-sa/3.0/ , https://creativecommons.org/licenses/by-sa/4.0/ . The credits of each
text are inside `verses.json`.

The practice lines for the model were drawn from the same texts with fonts under the SIL Open Font License: Shobhika
(Sandhi, IIT Bombay), Tiro Devanagari Sanskrit and Hindi, Sahitya, Sura, Sumana, Kadwa, Martel, Noto Serif and Noto Sans
Devanagari, Karma, Halant, Vesper Libre, Eczar, Mukta, Yantramanav, Cambay, Biryani, Laila, Kurale, Arya, Palanquin, Rajdhani.
No font file is on this site. `sample.jpg` is Caraka Sū. 1.41-48 from `verses.json`, drawn by us (CC BY-SA 3.0).

Programs loaded from jsDelivr: tesseract.js and tesseract.js-core (Apache 2.0), PDF.js (Apache 2.0).

The way of working (doubtful words marked in the text, suggestions, corrections repeated through a book, letter mix-ups
learned from corrections) follows OpenOCRCorrect of IIT Bombay (BSD 3-Clause, https://github.com/rohitsaluja22/OpenOCRCorrect).
None of its code or word lists is used. Lines cut from 13 of its sample pages (Āryabhaṭīyabhāṣya, with corrected text) were
used to train the model. Its notice: Copyright (c) 2017 Framework-for-Error-Detection-and-Corrections-in-Indic-OCR; use and
redistribution are allowed under the BSD 3-Clause licence, provided "as is" without warranty.

Not used, because no licence is stated: tulika612/Sanskrit-OCR (Parinamika), and the training data of
ayushbits/pe-ocr-sanskrit, whose scanned pages were used only to measure this model. NLTM-OCR BhaashaOCR (MIT) was tried
and read these pages less well.
