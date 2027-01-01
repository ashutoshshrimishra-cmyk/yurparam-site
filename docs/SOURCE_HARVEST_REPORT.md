# Research sources: what was actually fetched

Run from this cloud container on 2027-01-01T09:50:24+00:00. Written by `tools/harvest_sources.py`; every number below is counted
from the database that run produced, not written by hand.

**391 distinct records**, reached by **412** source-to-record links, of which **21** records were
seen by more than one source and merged. Abstract text kept for **66** records; withheld for **75**
where the licence does not clearly allow a third party to keep it.

## Sources that are working

A source is called working only where a real fetch returned records and they were stored. "Up to date" means it
was asked what is new since the last run and answered nothing, which is the system working, not a failure.

| Source | Outcome | New | Already held | API |
|---|---|---|---|---|
| Europe PMC | **working** | 100 | 0 | `https://www.ebi.ac.uk/europepmc/webservices/rest` |
| PubMed (NCBI E-utilities) | **working** | 79 | 21 | `https://eutils.ncbi.nlm.nih.gov/entrez/eutils` |
| Crossref | **working** | 100 | 0 | `https://api.crossref.org` |
| OpenAlex | **working** | 100 | 0 | `https://api.openalex.org` |
| Classical TEI editions (publishers' own repositories) | **working** | 12 | 0 | `https://raw.githubusercontent.com` |
| Open Targets Platform | **working** | 35 | 1 | `https://api.platform.opentargets.org/api/v4/graphql` |
| MONDO disease ontology (via EBI OLS) | **working** | 42 | 1 | `https://www.ebi.ac.uk/ols4/api` |
| ChEMBL | **working** | 48 | 0 | `https://www.ebi.ac.uk/chembl/api/data` |
| LOTUS natural products | **working** | 17 | 14 | `https://lotus.naturalproducts.net/api` |
| PubChem (via NCBI E-utilities, db=pccompound) | **working** | 1 | 15 | `https://eutils.ncbi.nlm.nih.gov/entrez/eutils` |
| ClinicalTrials.gov | **working** | 11 | 0 | `https://clinicaltrials.gov/api/v2` |
| NCBI Taxonomy | **working** | 24 | 0 | `https://eutils.ncbi.nlm.nih.gov/entrez/eutils` |
| SARIT (Search and Retrieval of Indic Texts) | **working** | 2 | 0 | `https://raw.githubusercontent.com/sarit/SARIT-corpus` |

### What went wrong inside a working source

A source can answer and still fail on part of what was asked. That is said here, not hidden behind
the count above.

- **Classical TEI editions (publishers' own repositories)** — 1 edition(s) did not download (sushruta_saktumiva2_sutrasthana_32_end: HTTP 404: 404: Not Found)

## Sources that are not harvested, and why

Each was probed in this run. None is called integrated, and none is harvested.

| Source | Probed | Why not |
|---|---|---|
| AYUSH Research Portal | reachable_no_api (HTTP 200 on the landing page) | No published API. The site's advance-search form and its own scripts expose internal endpoints, but a search page is an interface, not an API: calling it would be reuse the Ministry has not offered. Asked for, not taken. |
| NAMASTE terminology portal | reachable_no_api (HTTP 200 on the landing page) | No published API: /api, /api-docs and /swagger-ui.html all redirect. Whether the terminology list may be reused is not stated on the site. |
| Clinical Trials Registry - India | unreachable (URLError: <urlopen error timed out>) | Deliberately NOT automated. The advance-search form carries a csrf_token and an __ncforminfo anti-automation token; getting past those is getting past an access control. A CTRI number found in a publication may be linked to; the registry is not harvested. |
| e-Charak | reachable_no_api (HTTP 200 on the landing page) | A trading and sector portal for medicinal plants, not a source of research evidence. Out of scope rather than blocked. |
| CCRAS | unreachable (URLError: <urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate in certificate chain (_ssl.c:1011)>) | Not reachable from this container; TLS verification was not disabled to get past it. |
| CCRAS DRAVYA | unreachable (URLError: <urlopen error [SSL: TLSV1_UNRECOGNIZED_NAME] tlsv1 unrecognized name (_ssl.c:1011)>) | Not reachable from this container. |

## What is still to be asked for

- **AYUSH Research Portal** — Ask the Ministry of AYUSH for an API or bulk metadata for research reuse.
- **NAMASTE terminology portal** — Ask whether the NAMASTE terminology may be reused, and under what terms.
- **Clinical Trials Registry - India** — Ask CTRI whether registry metadata is available for research reuse.
- **CCRAS** — Ask CCRAS for the clinical and literary research project lists in a machine-readable form.
- **CCRAS DRAVYA** — Ask CCRAS for the DRAVYA plant data.

## What was stored besides papers

The compound, disease, target, trial, taxon and text sources hold **180 things**, reached by
**209** source-to-thing links, of which **17** were seen by more than one source.

| Kind | Stored |
|---|---|
| compound | 66 |
| disease | 49 |
| drug | 27 |
| taxon | 24 |
| trial | 11 |
| text | 2 |
| target | 1 |

A compound reached from several sources is **one** compound. The InChIKey decides, which is
what that identifier is for; the citation for each source is kept beside it.

| Compound | Formula | Seen by |
|---|---|---|
| ANDROGRAPHOLIDE | `C20H30O5` | chembl, lotus, pubchem |
| BERBERINE | `C20H18NO4+` | chembl, lotus, pubchem |
| BOSWELLIC ACID | `C30H48O3` | chembl, lotus, pubchem |
| CURCUMIN | `C21H20O6` | chembl, lotus, pubchem |
| ELLAGIC ACID | `C14H6O8` | chembl, lotus, pubchem |
| GINGEROL | `C17H26O4` | chembl, lotus, pubchem |
| GLYCYRRHIZIN | `C42H62O16` | chembl, lotus, pubchem |
| GUGGULSTERONE | `C21H28O2` | chembl, lotus, pubchem |
| PIPERINE | `C17H19NO3` | chembl, lotus, pubchem |
| QUERCETIN | `C15H10O7` | chembl, lotus, pubchem |
| WITHAFERIN A | `C28H38O6` | chembl, lotus, pubchem |
| asiaticoside | `C48H78O19` | chembl, lotus, pubchem |
| E-GUGGULSTERONE | `C21H28O2` | chembl, lotus |
| GALLIC ACID | `C7H6O5` | chembl, pubchem |
| PICROSIDE I | `C24H28O11` | chembl, pubchem |
| azadirachtin | `C35H44O16` | lotus, pubchem |
| gingerol | `C19H30O4` | chembl, lotus |

## How a record is kept

- **Duplicates** merge on DOI, else PMID, else a normalised title and year. The merge keeps one row per
  source in `record_sources`, so merging never loses which source saw it or the URL it came from.
- **Updates** are incremental: each source's last run is stored in `harvest_state`, and the next run asks
  only for what is new since then. Re-running does not refetch what is already held.
- **Citation**: every record carries its source, that source's own record id, and the exact API URL.
- **Licence**: abstract text is kept only where the source's terms allow it AND the record itself names
  an open licence. Everything else keeps metadata and is marked `abstract_withheld`.

## What this does not claim

- Nothing here is wired into the answer lanes yet. This harvests and stores; the page still reads the
  pilot index and the live PubMed call.
- A source that answered in this run may still rate-limit or change. The outcome above is this run's.
- `ccras.nic.in` and `dravya.ccras.res.in` failed from **this** container. That is evidence about this
  network path, not proof that the sites are down.
