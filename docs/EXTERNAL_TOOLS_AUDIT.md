# ANVESHA: audit of external Sanskrit and Ayurveda open-source projects — stage 1

Written 2026-12-25 by an AI agent. **No production code, verifier, SARIT data or search pipeline was changed. Nothing was integrated. Nothing was deployed.** This is the licence and capability report; the 50-passage benchmark is stage 2 and has **not** been run (see "What is not done yet").

Everything below is from a file I read or a request I made. Where I could not verify something, it says so.

## 1. What I could and could not reach

| Resource | Reachable from this session? | How |
|---|---|---|
| The 9 GitHub repositories in the list | **Yes**, all cloned (shallow) | `git clone` through the git proxy. The GitHub **API** refuses them ("not enabled for this session"), but git read works. |
| `sanskrit.uohyd.ac.in` (Samsaadhanii / SCL) | **Yes** for pages | Added to this session's network allowlist, with your approval |
| Samsaadhanii **CGI APIs** | **Not from this container** | The tunnel closes mid-exchange (`ws_closed_mid_exchange`) after ~15 s on every call, while plain page requests succeed. Being retried by another route; result in §5. |
| `www.cfilt.iitb.ac.in`, `sanskrit.iitk.ac.in`, `ltrc.iiit.ac.in`, `homepages.iitb.ac.in` | Allowed, not yet fetched | stage 2 |
| `ccras.nic.in` | **No** | Its TLS certificate chain does not verify through the proxy ("self-signed certificate in certificate chain"), and the separate fetch route cannot resolve the host at all. I did **not** disable certificate verification. See `docs/CCRAS_STATUS.md`. |

## 2. Licences — read from the repositories themselves

This is the part that decides what may be touched at all, so it comes first.

| Project | Licence (from the file in the repo) | Verdict |
|---|---|---|
| `samsaadhanii/scl` | **GPL-2.0** (`COPYING`) | **Do not vendor.** Call it as a service, or not at all — see below. |
| `UniversalDependencies/UD_Sanskrit-Vedic` | **CC BY-SA 4.0** (`LICENSE.txt`) | Usable as data **with attribution and share-alike**. Share-alike applies to the data, so keep it in its own folder with its own licence file, exactly as SARIT is kept now. |
| `sciencewithsaucee-sudo/herb-database` | **CC BY 4.0** (`LICENSE`) | Usable with attribution. The lightest obligation of anything in this list. |
| `sciencewithsaucee-sudo/Siddhanta-Kosha` | **CC BY 4.0** (`License`) | Same. |
| `sciencewithsaucee-sudo/ShlokaAI` | **MIT** (`LICENSE`), Zenodo DOI `10.5281/zenodo.17506828` | Usable; it is a front-end, so there is little to take. |
| `amri-tah/ayumaton.github.io` | **MIT** (`LICENSE`) | Usable; hackathon web tool, little to take. |
| `hrishikeshrt/sangrahaka` | **No licence file, no licence statement in the README** | **Do not use.** Published research software (ESEC/FSE 2021, IIT Kanpur) with no licence grant is "all rights reserved" by default. Ask the author first. |
| `pratiksgawande/Ayurgenix` | **No licence file** | **Do not use.** Same reason. |
| `anupamkr1708/AyurProject` | **No licence file**, and it ships `Cologne_dict.zip`, a "Sanskrit Dataset Collection" folder and a PDF | **Do not use, and do not copy anything out of it.** No grant from this author, and the bundled third-party dictionary and PDF carry their own terms that this repository cannot pass on. |

Three of nine have no licence at all. Your own rule — never copy a copyrighted or restricted dataset without permission — rules them out on its own, whatever their code quality.

## 3. What each project actually contains

Verified by reading the clone, not the description.

**`samsaadhanii/scl`** (GPL-2.0, 1.1 GB, 24,371 files). The Sanskrit Computational Linguistics tool suite from the University of Hyderabad (Amba Kulkarni's group). Contains sandhi splitter, morphological analyser, compound (samāsa) analysis, kāraka/dependency parsing and the Anusaaraka Sanskrit→Hindi system. **`API_DOC/API_DOC.pdf` in the repo documents seven JSON HTTP endpoints** — I read it:

| Endpoint | What it does | Relevant to |
|---|---|---|
| `sandhi_splitter.cgi` (`mode=word|sent`) | splits sandhi | need 1 |
| `morph.cgi` | morphological analysis | needs 3, 4 (dhātu, vibhakti, rūpa) |
| `anusaaraka.cgi` (`compound_analysis=YES`, `text_type=Sloka`, `tlang=Hindi`) | full parse, compound analysis, **Sanskrit→Hindi** | needs 2, 6, 7 |
| `noun_gen.cgi`, `verb_gen.cgi`, `kqw_gen.cgi`, sandhi joiner | form generation | need 4 |

All of them accept **`encoding=IAST`** — the exact form SARIT text is already in — and return `mode=json`. On paper this is the single best match in the whole list for needs 1-4, 6 and 7, and it is the only project in the list that addresses them at all.

**`UD_Sanskrit-Vedic`** (CC BY-SA 4.0, 34 MB). 4,000 sentences, 27,000 words, with POS, morphology and dependencies, in CoNLL-U. **Important caveat the list does not mention: it is *Vedic*** — Ṛgveda, Atharvaveda (Śaunaka), Maitrāyaṇīsaṃhitā, Aitareya- and Śatapatha-Brāhmaṇa. ANVESHA's corpus is classical medical Sanskrit (Caraka, Suśruta, Aṣṭāṅgahṛdaya), a different register, vocabulary and period. Useful as **evaluation data for a parser**, close to useless as a source of Ayurvedic terminology.

**`herb-database`** (CC BY 4.0, 360 herbs, one JSON file). Structured and genuinely well shaped: `name`, `botanical_name`, `family`, `english_name`, `sanskrit_synonyms[]`, `part_used[]`, `main_indications[]`, `rasa[]`, `guna[]`, `virya`, `vipaka`, `prabhav[]`, `pacify[]`/`aggravate[]` dosha, a source link. The **Sanskrit synonyms and botanical names are the valuable part** for ANVESHA's lexicon. **`main_indications` are therapeutic claims with no evidence citation** — they must never be shown as findings, and must not enter any path that produces treatment wording.

**`Siddhanta-Kosha`** (CC BY 4.0, 162 entries, one JSON file). Each entry: `name` (Sanskrit + Devanagari), `category`, `shloka` in Devanagari, `shloka_ref` (e.g. "Ashtanga Hrudayam, Sutrasthana 13/25") and an `explanation` in English. This is a **concept glossary tied to verse references** — the closest thing in the list to what ANVESHA's concept-mapping layer does by hand.

**`sangrahaka`** (no licence, 42 MB). A web annotation and querying framework with a graph database back end — the tool you would use to *build* a knowledge graph, not a graph itself. Award-winning, published. Unusable until licensed.

**`Ayurgenix` / `AyurProject`** (no licence). Student/hackathon RAG and herb-recommendation projects: a CSV, a pickled BERT+GNN model, notebooks. Both recommend herbs for diseases — which is the kind of output ANVESHA deliberately does not produce. Nothing here that ANVESHA needs, and no licence to take it under.

**`ShlokaAI`, `ayumaton.github.io`** (MIT). Front-end web tools. Nothing to integrate; worth a look only for interface ideas.

## 4. Against what ANVESHA already has

| # | Capability | ANVESHA today | Best external option | Honest verdict |
|---|---|---|---|---|
| 1 | Sandhi splitting | **None.** `rag/text_normalize.py` transliterates; there is no splitter | Samsaadhanii `sandhi_splitter.cgi` | **Real gap.** This is why a search for `aśvagandhā` misses it inside `ajagandhā'aśvagandhā ca`. |
| 2 | Samāsa analysis | **None** | Samsaadhanii `anusaaraka.cgi` (`compound_analysis=YES`) | **Real gap**, and it matters: classical verses are mostly compounds (`kuṣṭhaśrīveṣṭakodīcyasaralaṃ`). |
| 3 | Dhātu identification | **None** | Samsaadhanii `morph.cgi` | Gap; lowest priority for a retrieval product. |
| 4 | Vibhakti / śabda-rūpa | Partial: character n-grams fold inflection crudely (`NGRAM_FOLDING_ID`) | Samsaadhanii `morph.cgi` + generators | Gap, partly covered. The n-gram fold already tolerates inflection; morphology would make it principled. |
| 5 | Ayurvedic terminology | **Strong**: `rag/lexicon-data/`, reviewed lexicon, concept mapping, owner keyword mapping (D-78) | `herb-database` Sanskrit synonyms | **Ours is better** and reviewer-controlled. The external data is worth it only as *additional synonyms*, each marked with its source. |
| 6 | Sanskrit→Hindi meaning | **None** (verses are shown untranslated) | Samsaadhanii `anusaaraka.cgi` `tlang=Hindi` | **Real gap**, and the most visible one to a user. Also the riskiest: a machine translation of a medical verse shown as if authoritative. |
| 7 | Shloka semantic understanding | Weak: lexical + e5 embeddings; the /verify review showed English-about-Sanskrit fails outright (`docs/VERIFY_HUMAN_REVIEW.md`) | Anusaaraka parse (structural, not semantic) | Gap; no external project in this list solves it. |
| 8 | Ayurvedic knowledge graph | **None** (evidence maps are generated per topic, not a graph) | `sangrahaka` (framework, unlicensed) | Gap, but no usable option in this list. |
| 9 | Classical text search | **Strong**: SARIT ingest, licence lanes, FAISS hybrid, citation index | — | **Ours is clearly better.** Change nothing. |
| 10 | Evidence-based QA | **Strong and unmatched**: two lanes, claim checker, licence gating, gap analysis | — | **Ours is clearly better.** Nothing in the list does evidence verification at all. |

The pattern is clean: **ANVESHA is ahead on retrieval, evidence and licence discipline; it has a genuine hole in Sanskrit linguistic processing (1, 2, 3, 4, 6), and Samsaadhanii is the only serious answer to that hole.**

## 5. The real test — status

The point of this audit is not the licence table, it is whether these tools work on *our* passages. That test is **not finished**. What I know so far:

- The Samsaadhanii API is documented and takes IAST, which is our format. That is promising, not proof.
- **Every API call from this container failed the same way**: the proxy tunnel closes mid-exchange after about 15 s, while ordinary page requests to the same host succeed. So I have **not** yet seen a single real analysis come back. A second route is being tried; the result goes in §5a below, and if it also fails, this test has to run from a machine with direct network access.
- Until then, every row in §4 about Samsaadhanii is **capability on paper**.

### 5a. API test result — the test did not succeed

I tried two independent routes and **neither returned a single analysis**:

| Route | Attempted | Result |
|---|---|---|
| `curl` through this container's proxy | Sandhi splitter with the documentation's own example (`word=rAmAlayaH&encoding=WX`), twice, once forced to HTTP/1.1 with a 180 s timeout | `Recv failure: Connection reset by peer` after ~15 s, both times. The proxy reported `ws_closed_mid_exchange`. Ordinary page requests to the same host succeed, so the host is reachable and the **CGI requests specifically** are being cut off. |
| The separate page-fetch route | All six URLs (documentation example, three real SARIT words in IAST, morph analyser, Anusaaraka on the Caraka verse) | `getaddrinfo ENOTFOUND sanskrit.uohyd.ac.in` — that route has its own host list and does not include this host. Only the first URL was attempted; the rest were skipped as same-host. |

So: **nothing in §4 or §6 about what Samsaadhanii actually outputs has been verified.** The API is documented and accepts IAST; whether it returns a usable split of `atinidrāyānidrāya` or a Hindi gloss of a Caraka verse is **unknown**. Do not let the table in §4 read as if it had been tested.

The test URLs are ready to run, verbatim, as soon as there is a route. Three ways, in the order I would try them:

1. **Run them from the Codespace or any machine with ordinary internet.** `curl` with those exact query strings; 10 lines of shell. This is the quickest.
2. **Ask for the proxy limitation to be looked at** — long-running CGI requests through this session's egress proxy are being dropped, which is a tooling problem rather than a policy one.
3. **Run SCL locally.** The repository is GPL-2.0 and self-hostable (1.1 GB), which removes the network question entirely and would be the right answer anyway for a build-time pipeline — but it is a day of work, not a test.

## 6. Recommendation (subject to the test in §5)

**Add, if the API test passes:** Samsaadhanii as an **external service**, called over HTTP, never vendored.

- GPL-2.0 is why: calling a network service is not linking, so ANVESHA's licensing is unaffected. Copying 1.1 GB of GPL-2.0 code into this repository would raise a copyleft question over the whole product. **Do not vendor it.**
- Use it **offline, at index build time**, not in the request path: split and analyse each classical chunk once, store the result beside the chunk, and search the stored forms. A CGI endpoint that takes seconds per word cannot sit inside a 55 s request budget that already holds retrieval, a model call and the sentence check (D-101).
- Treat its output as **machine-generated and uncertain**, exactly as the claim checker's scores are treated: store it, show it labelled, never let it silently change what a user is told a verse means.
- Ask Amba Kulkarni's group about acceptable call rates before running anything at scale. A few thousand automated requests to a university CGI service without asking is rude and may get the host blocked.

**Take data only, with attribution, from:** `herb-database` (Sanskrit synonyms and botanical names → lexicon candidates, reviewer-approved as all lexicon entries are; **indications excluded**) and `Siddhanta-Kosha` (162 concepts with verse references → concept-mapping candidates). Both CC BY 4.0, both small, both in their own folder with their own licence file and source URL, both marked as external so no reviewer mistakes them for SARIT.

**Use as test data only:** `UD_Sanskrit-Vedic` (CC BY-SA 4.0) — to measure a parser, not to feed the product. Keep share-alike in mind.

**Do not add:** `sangrahaka`, `Ayurgenix`, `AyurProject` (no licence; `AyurProject` also carries third-party material it cannot license on), `ShlokaAI`, `ayumaton.github.io` (front-ends with nothing we need). Where a tool duplicates what we already do — classical search, evidence QA — change nothing.

**What ANVESHA would gain, if the above is done:** a verse that is split into its words, with compounds broken out, so `aśvagandhā` is findable inside a compound; a Hindi gloss shown beside a verse, labelled as machine-made; a few hundred reviewed Sanskrit synonyms and 162 sourced concept definitions in the lexicon. What it would **not** gain: any improvement to evidence verification, which is where the product's real weakness is.

## 7. What is not done yet

1. **The 50-passage benchmark.** Blocked on §5. When it runs: 50 passages drawn from the SARIT chunks already in this repository (Caraka, Suśruta, Aṣṭāṅgahṛdaya), each recorded as original IAST → tool output → expected result → error, with a Sanskrit reader checking the expected column. **Bhāvaprakāśa Nighaṇṭu is not in our corpus** — there is nothing of it to test against, and I will not pretend otherwise.
2. **The four university sites** (`cfilt` Sanskrit WordNet, `sanskrit.iitk.ac.in` Ayurveda KG, `ltrc` Sangrahaka, `homepages.iitb.ac.in`) — allowed now, not yet read.
3. **CCRAS** — blocked; see `docs/CCRAS_STATUS.md`.
4. **Research papers** behind these projects — not read; Crossref and OpenAlex are reachable and this is a stage-2 task.

Nothing in §6 should be acted on until §5 and §7.1 are done. A licence table is not a benchmark.
