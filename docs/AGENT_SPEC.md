# Agent spec: AyurParam / Anvesha — Backend Audit, Research-RAG Completion, Frontend Wiring

> **Status: INCOMPLETE.** The owner's message of 11 Dec 2026 said the full spec (Pages 1–6) was pasted below it, but the text was not in the message. The spec has **not** been reconstructed from memory. Paste it and it will be inserted here unchanged, with the addendum below moved under Page 3.
>
> Until then this file holds only text the owner actually sent, copied verbatim. Re-read it before starting each page.

## Pages 1–6

_Not received yet._

## Page 2 instructions from the owner (11 Dec 2026, verbatim)

Page 2 शुरू करो। पहले ये 3 काम:

1) मैं नीचे पूरा spec (Pages 1–6) paste कर रहा हूँ। इसे बिना बदले docs/AGENT_SPEC.md में save और commit करो। हर Page शुरू करने से पहले इसे दोबारा पढ़ना, क्योंकि पुरानी बातचीत summary हो जाती है।

2) docs/AUDIT_REPORT.md बनाओ। Table columns: ID, file:line, severity (Critical/High/Medium/Low), क्या गलत है, reproduce कैसे करें, fix, test। ARCHITECTURE_CURRENT.md के आखिर वाले 7 bugs इसमें लाओ। Author-order bug fixed मानो (तुमने सही पकड़ा: arXiv v2, 8 Oct 2026 में authors का order बदला है)।

3) Critical/High fix करो, हर fix के साथ regression test। अभी repo में test suite नहीं है, इसलिए पहले छोटा test setup बनाओ (Node routes के लिए, Python helpers के लिए pytest)।

मेरी severity राय (code देखकर confirm या बदल सकते हो):
- Vercel chat function में validation/timeout नहीं + raw errors browser को जा रहे हैं: High
- classical_output/ gitignore में नहीं (CC BY-SA text गलती से commit हो सकता है): High
- Duplicate-text papers में दूसरा paper cite नहीं हो सकता: Medium/High (dedupe text-hash पर न हो; दोनों IDs alias में रखो)
- Vercel deep link पर relative asset paths: Medium, पर Vercel पर test नहीं हुआ, इसलिए "unverified" लिखो

दो और बातें:
- AyurParam reference record में arXiv version (v2) और retrieved_at भी store करो। Authors/claims code में hardcode मत करो।
- Charaka के लिए अभी कोई source ingest मत करना। पहले docs/AGENT_SPEC.md के Page 3 में नीचे वाला "CHARAKA SOURCE RULES" जोड़ो।

## Page 3 addendum (owner, 11 Dec 2026, verbatim)

CHARAKA SOURCE RULES (Page 3 में जोड़ो):
- लक्ष्य: commercial deployment। Allowed: CC0, CC BY, OGL-India, CC BY-SA (share-alike track करके)। Excluded: कोई भी NC या ND license।
- Excluded (verified): GRETIL की Carakasaṃhitā-parts file (CC BY-NC-SA 4.0, सिर्फ कुछ हिस्से) और Āyurjñānam, IIT Kanpur (CC BY-NC-SA 4.0)।
- File-level verify करने वाले candidates:
  (a) Digital Corpus of Sanskrit (github.com/OliverHellwig/sanskrit): readme.md में license पढ़ो, देखो Caraka किन sthānas तक है। GRETIL पर Hellwig-input वाली Caraka file NC है, इसलिए हर text का license अलग जाँचो।
  (b) SARIT repo: file list देखकर confirm करो कि कोई Caraka file है या नहीं, और उसका licence element क्या है।
  (c) AIKosh dataset "Charak Samhita Chikitsa" (OGL-India): URL से लगता है सिर्फ Chikitsāsthāna है। Underlying edition और coverage जाँचो।
  (d) Source Library की 1900 scan (CC0, site के label के अनुसार): सिर्फ OCR cross-check के लिए, पहले Internet Archive item पर licence/provenance verify करो।
- vedicsamhita.in जैसे viewer sites scrape मत करो।
- Output: table (source, coverage sthāna/adhyāya, script, verse-ID scheme, licence का text + URL, decision)।

## Page 3 owner decisions on Charaka sources (11 Dec 2026, verbatim)

1. SARIT: मंज़ूरी है। SARIT carakasamhita.xml को मुख्य सोर्स मानकर registry में जोड़ो और उसका parser बनाओ (ID की गड़बड़ियाँ और variant notes हैंडल करते हुए)।
2. AIKosh: अभी इसकी ज़रूरत नहीं है, इसे skip/hold पर रखो।
3. DCS: इसे छोड़ दो (drop कर दो), Hellwig से कन्फर्म करने की ज़रूरत नहीं है।

## Page 3 owner instructions: parser confirmation and translation research (11 Dec 2026, verbatim)

Proceed with the following decisions for Page 3 (Charaka sources):

1. SARIT (`carakasamhita.xml`): APPROVED as the primary source for the mool Sanskrit text. Add it to the registry and build the parser. Make sure the parser handles:
   - Fixing `Ca.2.7.71` -> `Ca.2.7.7.1`
   - Trimming trailing spaces on the 3 affected IDs
   - Handling the ~146 verse groups without IDs cleanly
   - Stripping the 200 inline variant-reading notes from the main verse text

2. AIKosh: SKIP / HOLD for now. Since SARIT provides complete, structured XML, we do not need the PDFs right now.

3. DCS (Hellwig): DROP completely. Do not contact Hellwig.

---

Additional Research Task (DO NOT ingest yet — only verify and document in `docs/CHARAKA_SOURCES.md`):

Check the following sources for English/Hindi translations and Sanskrit commentary. Verify their actual licence/copyright status (do not blindly trust IA tags), coverage, and OCR/text usability:

1. Kaviratna English Translation (Public Domain candidate):
   - BIU Santé scan: https://archive.org/details/BIUSante_47357
   - Direct OCR text: https://archive.org/stream/BIUSante_47357/BIUSante_47357_djvu.txt
   - Combined Vol 1–5: https://archive.org/details/charakasamhitaagnivesaavinashchandrakaviratnavolume15translation_335_

2. Hindi / Multi-language Candidates (verify copyright term carefully):
   - Gulabkunwerba Ayurvedic Society Vol. 1 (1949): https://archive.org/details/in.ernet.dli.2015.326549
   - Satya Narayana Shastri Hindi Vol. 1 (1962): https://archive.org/details/in.ernet.dli.2015.429875

3. SARIT Sanskrit Commentary:
   - Inspect `cakrapanidatta-ayurvedadipika.xml` for coverage, verse-ID mapping against `carakasamhita.xml`, and the exact CC BY-SA 3.0 vs 4.0 header conflict.

Report back with the parser status for SARIT Caraka and a brief verdict table for these translation/commentary sources.

Also (owner, same message): "upaer jo kiya h plese bug check kr lena step by step". Additional owner-supplied link: Kaviratna HathiTrust record, https://catalog.hathitrust.org/Record/002074393.

## Page 3 owner review and instructions (11 Dec 2026, verbatim)

Page 3 review ho gaya। जवाब:

1) A-18 (Aṣṭāṅgahṛdaya): हाँ, अभी ठीक करो, Caraka वाले तरीके से।
- पहले सभी 499 irregular IDs को pattern के हिसाब से group करो और एक table बनाओ: pattern, count, एक उदाहरण, और file/header के हिसाब से उसका मतलब।
- जहाँ मतलब साफ़ न हो (जैसे "029and-1-a"), वहाँ canonical reference मत बनाओ। Source-native ID line_ids में रखो और passage पर reference_uncertain लगाओ।
- पूरी file तब ही reject हो जब duplicate IDs जैसी असली गड़बड़ी हो। एक अजीब ID से पूरी file reject मत करो।
- Caraka जैसी character-conservation जाँच और regression tests जोड़ो।

2) A-13 (licence): AH और Suśruta पर अभी फ़ैसला नहीं। दोनों license_review: pending रखो और public/HF dataset export से बाहर रखो। AH की SARIT header का सार दो: licence text, availability, encoders, source edition। उसके बाद मैं फ़ैसला दूँगा।

3) SARIT Caraka के लिए ये जोड़ो:
a) हर passage के metadata में edition लिखो (SARIT header के अनुसार: Yādavaśarman Trivikramātmaja Ācārya, 1981, Āyurvidyā Mudraṇālaya, Puṇyapattane) और attribution (Yamashita, Muroya, Yamanaka, Madhu K. P.; TEI: Dominik Wujastyk; SARIT; CC BY-SA 3.0)।
b) "Ca.1.4.7+1" जैसे reference सिर्फ़ internal ID हैं, source के verse number नहीं। UI में इन्हें "Ca.1.4.7 के बाद, बिना number का पाठ" दिखाओ, और citation verifier इन्हें verse number की तरह cite न होने दे।
c) UI में sthāna का नाम दिखाओ (Ca. Sū. 1.3), SARIT ID के साथ। Sthāna number→नाम का mapping config/data file में हो, UI code में नहीं।
d) edition_footnotes और variant_readings को public export में तब तक मत डालो जब तक मैं उनका licence review न कर लूँ।
e) पहली और दूसरी report में गिनती अलग है: 146 verse groups बनाम 571 unnumbered passages। इसका breakdown docs में लिखो (verse group, prose, footnote-only)।

4) Translations का docs/CHARAKA_SOURCES.md में फ़ैसला वैसा ही रखो (Kaviratna: Hold, Gulabkunverba और Vidyotini: Excluded)। इन बातों को जोड़ो:
- Kaviratna: बाद के fascicles Pareshnath Sarma ने जारी रखे। उनका मृत्यु-वर्ष खोजो। Numbering बाद के translations से अलग है (Cikitsā 5 में एक ank का फ़र्क़), इसलिए SARIT IDs से alignment अलग manual काम है।
- Source Library को source मत बनाओ: उसकी terms में "AI training requires a license" लिखा है और OCR Gemini से हुआ है। IA की "CC0" वाली tag को भी प्रमाण मत मानो।
- Vidyotini के commentators के नाम title page से दोबारा पढ़ो। मेरी जानकारी में catalog Kāśīnātha Śāstrī को Hindi commentator और Gaṃgasahāya Pāṇḍeya को editor बताते हैं, जो तुम्हारी report से अलग है।
- Wisdomlib का English Caraka असल में Gulabkunverba 1949 से copy है, इसलिए Wisdomlib वाला rule वैसा ही रहे।

5) A-19: Suśruta की खाली stanzas की warnings को एक summary count में बदलो।

हर काम के बाद STEP REPORT में बताओ क्या चलाया, क्या नहीं, और क्या verify नहीं हो सका।
