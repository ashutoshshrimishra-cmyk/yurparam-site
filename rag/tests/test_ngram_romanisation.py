"""R5: romanised spellings must meet the index (character n-gram folding).

``fold_for_ngrams`` is applied to chunk text when an index is built AND to every query word,
so both sides must use the same folding. All strings here are plain examples.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

import unified_index as u

CONFIG_PATH = Path(__file__).resolve().parents[1] / "index_config.json"
OLD_FOLDING = "latin-diacritics-removed-casefolded"

# One entry per Ayurveda term: every spelling a user or a source may use. Each group must fold
# to ONE form (so any spelling finds any other), and different groups must stay different.
SPELLINGS = {
    "dosha": ["dosha", "Dosha", "DOSHA", "doṣa", "Doṣa", "dosa"],
    "ashwagandha": ["ashwagandha", "Ashwagandha", "ashvagandha", "aśvagandhā", "Aśvagandhā", "asvagandha"],
    "prakriti": ["prakriti", "Prakriti", "prakṛti", "Prakṛti", "pra" + "kr\u0325ti"],
    "vikriti": ["vikriti", "vikṛti"],
    "vata": ["vata", "vaata", "vāta", "Vāta"],
    "pitta": ["pitta", "Pitta"],
    "kapha": ["kapha", "Kapha"],
    "agni": ["agni", "Agni"],
    "ama": ["ama", "āma", "aama"],
    "ojas": ["ojas", "Ojas"],
    "dhatu": ["dhatu", "dhātu", "dhaatu"],
    "rasa": ["rasa", "Rasa"],
    "rakta": ["rakta", "Rakta"],
    "mamsa": ["mamsa", "māṃsa"],
    "meda": ["meda", "Meda"],
    "asthi": ["asthi", "Asthi"],
    "majja": ["majja", "majjā"],
    "shukra": ["shukra", "śukra", "sukra"],
    "mutra": ["mutra", "mūtra", "mootra"],
    "purisha": ["purisha", "purīṣa", "pureesha"],
    "srotas": ["srotas", "Srotas"],
    "amrita": ["amrita", "amṛta"],
    "rishi": ["rishi", "ṛṣi", "risi"],
    "ushna": ["ushna", "uṣṇa"],
    "sheeta": ["sheeta", "śīta", "sita"],
    "mula": ["moola", "mūla", "mula"],
    "rasayana": ["rasayana", "rasāyana"],
    "vajikarana": ["vajikarana", "vājīkaraṇa", "vaajeekarana"],
    "panchakarma": ["panchakarma", "Panchakarma", "pañchakarma"],
    "vamana": ["vamana", "Vamana"],
    "virechana": ["virechana", "Virechana"],
    "basti": ["basti", "Basti"],
    "nasya": ["nasya", "Nasya"],
    "abhyanga": ["abhyanga", "abhyaṅga"],
    "shirodhara": ["shirodhara", "śirodhārā", "shirodhaara"],
    "svedana": ["svedana", "swedana"],
    "snehana": ["snehana", "Snehana"],
    "brahmi": ["brahmi", "brāhmī", "brahmee"],
    "guduchi": ["guduchi", "Guduchi"],
    "haritaki": ["haritaki", "harītakī", "hareetakee"],
    "amalaki": ["amalaki", "āmalakī", "aamalakee"],
    "triphala": ["triphala", "triphalā", "triphalaa"],
    "tulasi": ["tulasi", "tulasī", "tulasee"],
    "shatavari": ["shatavari", "śatāvarī", "shatavaree"],
    "pippali": ["pippali", "pippalī", "pippalee"],
    "guggulu": ["guggulu", "Guggulu"],
    "agnimandya": ["agnimandya", "agnimāndya", "agnimaandya"],
    "svasthya": ["svasthya", "swasthya", "svāsthya"],
}



def test_dosha_doṣa_dosa_share_one_folded_form():
    assert {u.fold_for_ngrams(value) for value in ("dosha", "doṣa", "dosa")} == {"dosa"}


def test_ashwagandha_and_aśvagandhā_share_one_folded_form():
    assert u.fold_for_ngrams("ashwagandha") == u.fold_for_ngrams("aśvagandhā") == "asvagandha"


def test_prakriti_and_prakṛti_share_one_folded_form():
    # The vocalic ṛ has to become "ri" before the dot below is dropped, or it would fold to "prakrti".
    assert u.fold_for_ngrams("prakriti") == u.fold_for_ngrams("prakṛti") == "prakriti"
    assert u.fold_for_ngrams("prakr\u0325ti") == "prakriti"  # r + combining ring below, the other IAST way to write ṛ


@pytest.mark.parametrize("term", sorted(SPELLINGS))
def test_every_spelling_of_a_term_folds_to_one_form(term):
    assert len({u.fold_for_ngrams(value) for value in SPELLINGS[term]}) == 1, term


def test_different_terms_never_fold_to_the_same_form():
    owner: dict[str, str] = {}
    for term, values in SPELLINGS.items():
        folded = u.fold_for_ngrams(values[0])
        assert folded not in owner, f"{term!r} and {owner[folded]!r} both fold to {folded!r}"
        owner[folded] = term


def test_folding_is_idempotent_on_real_terms():
    for values in SPELLINGS.values():
        for value in values:
            once = u.fold_for_ngrams(value)
            assert u.fold_for_ngrams(once) == once, value


@pytest.mark.parametrize(
    "text",
    ["वात दोष", "अश्वगन्धा", "प्रकृति", "दोषाः", "आयुर्वेद: स्वास्थ्य", "ॐ नमः शिवाय", "१२३ वात"],
)
def test_devanagari_comes_back_unchanged(text):
    assert u.fold_for_ngrams(text) == text


def test_rules_touch_only_the_latin_part_of_mixed_text():
    assert u.fold_for_ngrams("doṣa दोष ashwagandha अश्वगन्धा") == "dosa दोष asvagandha अश्वगन्धा"
    assert u.fold_for_ngrams("दोषsh") == "दोषs"  # a Latin run right after Devanagari is still folded


def test_existing_behaviour_is_kept():
    assert u.fold_for_ngrams("Dīrghañjīvitīyam") == "dirghanjivitiyam"
    assert u.fold_for_ngrams("") == ""


def test_known_limit_ś_ṣ_and_s_cannot_be_told_apart():
    # Intended and not new: the diacritic step always merged them. Nothing here can separate
    # words that differ only by ś/ṣ/s, for example śara and sara.
    assert u.fold_for_ngrams("śara") == u.fold_for_ngrams("sara") == u.fold_for_ngrams("shara")


@pytest.mark.xfail(strict=True, reason="c / ch is not merged yet (not in the approved R5 rule list)")
@pytest.mark.parametrize(("iast", "roman"), [("virecana", "virechana"), ("pañcakarma", "panchakarma"), ("candra", "chandra")])
def test_known_gap_c_and_ch_are_not_merged_yet(iast, roman):
    # IAST "c" is written "ch" in everyday romanisation. Adding ("ch", "c") to ROMANISATION_RULES would
    # close this gap; then this test starts to pass, strict xfail fails, and the marker should be removed.
    assert u.fold_for_ngrams(iast) == u.fold_for_ngrams(roman)


def test_config_folding_id_matches_the_code():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    assert config["lexical"]["ngram_folding"] == u.NGRAM_FOLDING_ID
    assert u.NGRAM_FOLDING_ID != OLD_FOLDING


def test_index_built_with_the_old_folding_is_refused(tmp_path):
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    old_manifest = {
        "index_format": config["index_format"],
        "schema_version": config["schema_version"],
        "embedding": config["embedding"],
        "lexical": {**config["lexical"], "ngram_folding": OLD_FOLDING},
        "collections": {},
    }
    (tmp_path / "manifest.json").write_text(json.dumps(old_manifest), encoding="utf-8")
    problems = u.validate_manifest(tmp_path, config, verify_checksums=False)
    assert any("lexical.ngram_folding" in problem and OLD_FOLDING in problem for problem in problems)


@pytest.fixture
def ngram_table():
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("CREATE VIRTUAL TABLE ngrams USING fts5(chunk_id UNINDEXED, folded, tokenize='trigram')")
    except sqlite3.OperationalError:
        connection.close()
        pytest.skip("this SQLite has no FTS5 trigram tokenizer")
    for chunk_id, text in (
        ("dosha", "Tridoṣa: vāta, pitta and kapha doṣa in the body"),
        ("ashwagandha", "Aśvagandhā (Withania somnifera) is a rasāyana"),
        ("prakriti", "Prakṛti decides the constitution"),
        ("other", "Triphalā and brāhmī are used in many formulas"),
    ):
        connection.execute("INSERT INTO ngrams VALUES (?, ?)", (chunk_id, u.fold_for_ngrams(text)))
    yield connection
    connection.close()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("dosha", "dosha"),
        ("doṣa", "dosha"),
        ("ashwagandha", "ashwagandha"),
        ("ashvagandha", "ashwagandha"),
        ("prakriti", "prakriti"),
        ("prakṛti", "prakriti"),
        ("rasayana", "ashwagandha"),
        ("brahmee", "other"),
    ],
)
def test_query_side_and_index_side_meet_in_the_ngram_table(ngram_table, query, expected):
    match = u.make_ngram_query(query)
    assert match is not None
    ids = {row[0] for row in ngram_table.execute("SELECT chunk_id FROM ngrams WHERE ngrams MATCH ?", (match,))}
    assert expected in ids
