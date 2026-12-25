# CCRAS clinical research database: access status and the plan, 2026-12-25

**No CCRAS data has been extracted. No database has been built. Nothing was added to the site.** This file exists so that nobody mistakes an empty result for a finished one.

## What was asked

Extract the full CCRAS clinical research record from `https://ccras.nic.in/services/clinical-research/` — historical projects, IMR project codes and titles, diseases and formulations, participating institutes, completion status, publications with journal/DOI/year, methodologies and collaborations, research gaps — into a structured, searchable database for ANVESHA, keeping the source URL for every record, inventing nothing.

## Why there is no data yet

The host could not be reached, by either route available to this session:

| Route | Result |
|---|---|
| `curl` through this session's proxy (host allowed) | TLS handshake fails: **"self-signed certificate in certificate chain"**. The CONNECT tunnel is established, so the host is permitted; the certificate chain presented for `ccras.nic.in` does not verify, even with the proxy's own CA bundle supplied explicitly. |
| the separate page-fetch route | **`getaddrinfo ENOTFOUND ccras.nic.in`** — that route has its own host list and does not include this host. |

I did **not** disable certificate verification to get past this. Turning off TLS checks to scrape a government health site would mean accepting data from whatever answered, with no way to tell whether it was CCRAS — the exact opposite of what a provenance-keeping database is for.

So: **zero records extracted, and nothing written from memory.** I know roughly what CCRAS publishes, and I am deliberately not writing it down here, because a plausible list of IMR codes that nobody fetched is worse than an empty file.

## How to unblock it

1. **Fetch it from the Codespace or any ordinary machine** and put the saved HTML/PDFs somewhere I can read. This is the quickest and needs nothing from anyone else. `wget -r -l2 -np -A html,pdf https://ccras.nic.in/services/clinical-research/` into its own folder is enough to start.
2. **Ask for the TLS failure to be looked at.** The certificate chain of `ccras.nic.in` not verifying through the egress proxy is a tooling matter; the host is already permitted for this session.
3. **Check whether CCRAS publishes the same data in a machine-readable form elsewhere** — an annual report PDF, a data portal entry, or AYUSH Research Portal records. Those may sit on hosts that do verify.

## The plan, ready to run once the pages are readable

**Extraction.** One record per project. Fields, each with its own source URL and the date fetched: `project_code` (IMR or other), `title`, `conditions[]`, `formulations[]`, `institutes[]`, `status`, `period`, `design` (as stated), `sample_size`, `outcomes[]`, `publications[]` (journal, year, DOI, PMID, URL), `collaborators[]`, `source_url`, `fetched_at`, `notes`. Any field not on the page is **absent**, not guessed, not inferred from a similar project.

**The distinction that matters most.** "Project completed" and "result published" are different facts and get different fields. A completed project with no publication is recorded as completed with `publications: []` — never as evidence that anything worked. The database must make it impossible to read a completion date as a clinical result.

**Linking to real publications.** For each stated publication, resolve it against Crossref and Europe PMC (both reachable from here) to get a DOI and PMID, and record the match confidence. A publication CCRAS names but that cannot be found gets `resolved: false` and stays visible as unresolved — it is not dropped, and it is not treated as found.

**Missing-data audit.** A per-record list of what is absent: no sample size, no outcome measures, no design stated, no publication, no registration number (CTRI). That audit is the most useful output of the whole exercise, and it is honest about what the source does and does not say.

**Deduplication.** By project code first, then by normalised title plus institute. Merged records keep every source URL they came from.

## How it would fit the site without breaking anything

**A third lane, not a change to the existing two.** ANVESHA's retrieval has a modern lane (Europe PMC) and a classical lane (SARIT), with licence gating and a claim checker over both. CCRAS material is neither: it is **programme and administrative information**, mostly without peer review.

- It goes in its **own collection** with its own `source_id` in `rag/classical_sources.json`-style registry form, its own licence lane, and its own index — never merged into the modern lane, because that lane's records carry study types and peer review that CCRAS project entries do not.
- The UI shows it as a clearly separate block, labelled as a government research programme record, never beside a peer-reviewed study as if comparable.
- **It must not feed the claim checker as evidence.** A sentence must not become "verified" because a CCRAS project exists on the same topic. If anything, CCRAS records are useful on the *gap* side: a project completed years ago with no publication is a documented gap, which is exactly what the gap panel is for.
- No new dependency, no change to `api/chat.mjs`, `api/lanes.mjs` or the verifier. A new collection plus a new panel, which is the pattern the classical lane already established.

None of this is built. It is what I would build, after the data exists and you have agreed to the separation above.
