# Study-design tiers (methodology only)

Name note: this is NOT the same thing as the retrieval-strength tiers (strong / weak / none) already in the repo. Do not reuse that name.

No third-party data is imported. A tier comes only from fields ANVESHA already holds (publication type, extracted "design" field), and every assignment records which field it came from.

## Order (standard hierarchy; changing it means editing one constant)

1. Systematic review or meta-analysis
2. Randomised controlled trial
3. Cohort or case-control study
4. Case series or case report
5. Preclinical (animal, in vitro, in silico)
6. Unknown design

Separate flag, not a tier: `abstract_only` (full text not checked). It is stored next to the tier and is shown to the reviewer. It never raises a tier.
A trial registry entry (for example CTRI) is not a result. Register it as "registry record", with no tier.
Narrative reviews are not systematic reviews: tier 6 unless the metadata says otherwise.

## Assignment rules

1. Tier comes from metadata (publication type, extracted design). 
2. Missing or contradictory metadata gives tier 6 (unknown). Missing information is never evidence of a higher tier.
3. Store: document id, tier, the field(s) used, timestamp. An expert override is a separate field and never overwrites the machine value.

## How tiers affect mapping proposals (proposal only; the reviewer decides)

- A proposed "direct" label may be shown as supported only when the passage is tier 1 to 3 AND the mapping guard returns "pass" (both checks agree).
- A proposed "partial" label may come from any tier, but a tier 5 or 6 passage can never raise "partial" to "direct".
- "Conflicting" needs at least one passage that contradicts the claim. Tier is recorded beside it and never hides it.
- "Distinct" and "unclear" are not changed by tier.
- If passages at different tiers disagree, the label falls to "conflicting" or "unclear" and the disagreement goes to the reviewer. It is not resolved silently.
- No tier or guard result approves a mapping. Approval comes from the reviewer CSV path only.

## What this does not do

It does not import any external database, does not judge scientific truth, and does not upgrade a tier on its own. Any upgrade is a metadata change that is logged.
