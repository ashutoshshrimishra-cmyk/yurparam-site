# Sanskrit OCR

Page: `/ocr` (menu: Sanskrit OCR). Everything runs in the reader's browser; pages are not uploaded and books are kept in
IndexedDB on that device. The chat has the same thing in it: attach a PDF or
photos, or open the camera; doubtful words are marked in the read text and corrected there (`inchat.js`), and the pages can be
kept as a book. The chat reads photos, PDFs over 4 MB, and PDFs the server's OCR does not answer for, on the device.

## How a page is read

1. **Clean** (`assets/ocr/engine.js`, `core.js`): even out light, level the lines, bring the letters to the size the model
   reads best, tell one column from several.
2. **Read**: tesseract.js with our model, `assets/ocr/anv.traineddata.gz`.
3. **Check** (`core.js` `check`): a word is marked when its letters cannot stand together, when it is in no word list and
   cannot be made of known words, or when the model was unsure. Verses of the Carakasaṃhitā, Aṣṭāṅgahṛdaya and
   Suśrutasaṃhitā are recognised, and a verse number out of order is marked; a word that agrees with the verse is not marked, a word that differs is.
   Nothing is corrected by itself: editions differ.
4. **Correct** (`reader.js`): the word is shown cut out of the scan with suggestions; one correction can be used in the whole
   book, and letter mix-ups learned in a book come first in its suggestions.
5. **Mark as checked**, with the reader's name. This is possible only when no doubtful word is left.
6. **Use**: search in any spelling (ज्वर, jvara, jwara), download a searchable PDF, text with verse and page numbers, or a
   copy for another device; "Ask ANVESHA about this page" hands the text and its verse references to the chat.

Printed page, section and chapter are taken from the page when they are printed there and can be corrected by hand.

## How right it is

Letters wrong out of 100 (edit distance over Devanagari letters and signs; spaces, digits and dandas are not counted),
26 December 2026. All 45 test pages were kept out of training.

| | 20 clean pages | 21 pages of old printed books |
|---|---|---|
| Before: Tesseract `san` | 1.2 | 20.4 |
| Tesseract Devanagari, not trained further | 0.4 | 14.0 |
| **This page, our model, in Chromium** | **0.4** | **7.1** |

- Clean pages: NLTM-OCR/evaluation (MIT), Caraka and Āyurvedadīpikā among them. Old pages: Brahmasūtrabhāṣya 2.0 to 2.6,
  Golādhyāya 6.1 to 6.9, Grahalāghava 9.2 to 10.2 (many formulas), from ayushbits/pe-ocr-sanskrit, used only to measure.
- The word list has the words of the Caraka and Āyurvedadīpikā e-texts, so the clean pages are a little easier for it.
- 4 more pages of the Āryabhaṭīya: 7.1. They are not in the table because other pages of that book were trained on.
- **No scanned old Ayurveda book is in the test**, because none with checked text and a clear licence was at hand.
  The figure for such a book will be known from the corrections: the reader page shows it for every book.
- Doubtful words, old pages: of 100 wrong words 95 are marked; of 100 marked words 49 are wrong. About 1.5 wrong words in
  100 stay unmarked, so a checked page still has to be read once against the scan.
- Time: about 3.5 seconds a page on two processor cores. A phone takes longer.
- 14 other pages were used to choose the model, the letter size (42) and the limits for doubtful words.

## Train it again

`tools/ocr/train.sh` (lines, learn, pack), `make_lines.py` (practice lines), `real_lines.py` (lines from
checked scans), `fonts.py`, `sarit_text.py`, `build_words.py`,
`build_verses.py`, `measure.py`. Sources and licences: `assets/ocr/NOTICE.md`.

## Memory on phones

Android closes a page that is in the background when memory runs out, for example while the camera app or the file list is
open ("Unable to complete previous operation due to low memory"). So the camera opens inside the page (`camera.js`), the
model and the texts are dropped before the file list opens, pages are drawn smaller on phones, and if the page was closed all
the same, it says so when it comes back. The page cannot prevent the closing itself.

## Known limits

- Printed Devanagari only. Handwriting and manuscripts are not covered.
- Formulas, tables and faint print are read badly.
- Verse matching knows three texts. Other works can be added to `verses.json` once their licence is cleared.
- Books live on one device. "Copy to open on another device" carries them over; there is no shared library.
- The best next step for accuracy is real lines: pages checked by hand can be used for training.
