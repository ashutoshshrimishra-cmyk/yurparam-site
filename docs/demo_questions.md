# Sample questions for the chat and the explorer

**Status: not measured yet.** No count below has been measured. Run the checker against the live retrieval API:

```bash
node --env-file=.env.local tools/check_demo_questions.mjs
```

It runs each candidate through the website's `/api/chat` handler, keeps only the questions that returned results, writes them to
`assets/demo_questions.json` (the chips) and replaces this file with the measured counts.

| # | Question | Kind | Modern studies | Classical passages |
|---|---|---|---|---|
| 1 | What does research say about ashwagandha and sleep? | english | not measured | not measured |
| 2 | Is ashwagandha associated with stress scores in studies? | english | not measured | not measured |
| 3 | What do studies report on turmeric and inflammation? | english | not measured | not measured |
| 4 | What is known about triphala and digestion? | english | not measured | not measured |
| 5 | What does research say about brahmi and memory? | english | not measured | not measured |
| 6 | What do studies report on guduchi and immunity? | english | not measured | not measured |
| 7 | What do studies say about amla and antioxidant activity? | english | not measured | not measured |
| 8 | What do studies report on tulsi and blood sugar? | english | not measured | not measured |
| 9 | What is Dinacharya and what does research say about daily routines? | english | not measured | not measured |
| 10 | What is Brahma Muhurta and what does research say about waking early? | english | not measured | not measured |
| 11 | What does Ayurveda say about digestion and agni, and what do studies report? | english | not measured | not measured |
| 12 | What are the three doshas and how are they studied in research? | english | not measured | not measured |
| 13 | What is prakriti and how do studies assess it? | english | not measured | not measured |
| 14 | What is Rasayana and what does research say about it? | english | not measured | not measured |
| 15 | What is Panchakarma and what does research report about it? | english | not measured | not measured |
| 16 | What does Ayurveda say about seasonal routines and Ritucharya? | english | not measured | not measured |
| 17 | What do classical texts and studies say about abhyanga, oil massage? | english | not measured | not measured |
| 18 | What does Ayurveda say about ghee in the diet, and what do studies report? | english | not measured | not measured |
| 19 | What do studies report on pranayama and stress? | english | not measured | not measured |
| 20 | What do Ayurvedic texts and studies say about meditation and sleep? | english | not measured | not measured |
| 21 | What does Ayurveda say about obesity, and what do studies report? | english | not measured | not measured |
| 22 | What is ama in Ayurveda and has it been studied? | english | not measured | not measured |
| 23 | What do studies say about an Ayurvedic diet and metabolic health? | english | not measured | not measured |
| 24 | What is ojas in Ayurveda and what do studies report on immunity? | english | not measured | not measured |
| 25 | What do studies say about neem and skin health? | english | not measured | not measured |
| 26 | What does research say about Ayurvedic herbs and memory? | english | not measured | not measured |
| 27 | What do Ayurvedic texts say about fever, and what do studies report? | english | not measured | not measured |
| 28 | What do Ayurvedic texts and studies say about arthritis? | english | not measured | not measured |
| 29 | What do Ayurvedic texts and studies say about anxiety? | english | not measured | not measured |
| 30 | What do Ayurvedic texts and studies say about asthma? | english | not measured | not measured |
| 31 | nidrā and anidrā in Carakasaṃhitā | iast | not measured | not measured |
| 32 | agni and jaṭharāgni in Carakasaṃhitā | iast | not measured | not measured |
| 33 | doṣa theory in Carakasaṃhitā Sūtrasthāna | iast | not measured | not measured |
| 34 | rasāyana in Carakasaṃhitā | iast | not measured | not measured |
| 35 | dinacaryā in Aṣṭāṅgahṛdaya | iast | not measured | not measured |
| 36 | ṛtucaryā in Aṣṭāṅgahṛdaya | iast | not measured | not measured |
| 37 | ghṛta in Suśrutasaṃhitā | iast | not measured | not measured |
| 38 | pañcakarma in Suśrutasaṃhitā | iast | not measured | not measured |
| 39 | prakṛti in Carakasaṃhitā | iast | not measured | not measured |
| 40 | What do studies and classical texts report on aśvagandhā and nidrā? | mixed | not measured | not measured |
| 41 | What do studies and classical texts say about haridrā, turmeric? | mixed | not measured | not measured |
| 42 | What do studies and classical texts say about triphalā and digestion? | mixed | not measured | not measured |
