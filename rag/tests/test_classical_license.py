"""TEI licence gate: allowlisted phrases are not enough when NC/ND terms are present."""

from __future__ import annotations

import pytest

import classical_ingest as c

ALLOWLIST = [
    {
        "license_id": "CC-BY-SA-3.0",
        "required_phrases": [
            "creative commons attribution-sharealike 3.0",
            "creativecommons.org/licenses/by-sa/3.0",
        ],
    },
    {"license_id": "PUBLIC-DOMAIN", "required_phrases": ["public domain"]},
]

# Shape copied from the real Saktumiva 2 / SARIT headers (availability status="restricted").
TEI = """<TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc><publicationStmt>
<availability status="restricted"><p>{body}</p></availability>
</publicationStmt></fileDesc></teiHeader><text/></TEI>"""

REAL_SHAPE = (
    '<ref target="http://creativecommons.org/licenses/by-sa/3.0/" type="licence">Distributed by SARIT under a '
    "Creative Commons Attribution-ShareAlike 3.0 Unported License.</ref>"
)


def gate(body):
    root = c.parse_tei(TEI.format(body=body).encode(), "test")
    return c.validate_tei_license(root, "test", ALLOWLIST)


def test_real_header_shape_is_accepted_and_status_recorded():
    result = gate(REAL_SHAPE)
    assert result["license_id"] == "CC-BY-SA-3.0"
    assert result["availability_status"] == "restricted"


@pytest.mark.parametrize(
    "body",
    [
        "This edition is in the public domain; the encoding is CC BY-NC-SA 4.0.",
        "Creative Commons Attribution-ShareAlike 3.0. Non-commercial use only.",
        '<ref target="https://creativecommons.org/licenses/by-nc-sa/4.0/">Public domain text, see licence.</ref>',
        "Public domain. No derivatives may be distributed.",
    ],
)
def test_nc_or_nd_terms_reject_even_with_allowed_phrase(body):
    with pytest.raises(c.LicenseRejectedError, match="non-commercial or no-derivatives"):
        gate(body)


def test_unknown_licence_is_rejected():
    with pytest.raises(c.LicenseRejectedError, match="no allowlisted"):
        gate("All rights reserved.")


CONFLICT_ALLOWLIST = ALLOWLIST + [
    {
        "license_id": "CC-BY-SA-4.0",
        "required_phrases": [
            "creative commons attribution-sharealike 4.0",
            "creativecommons.org/licenses/by-sa/4.0",
        ],
    }
]


def test_text_and_link_naming_different_licences_is_rejected():
    # Shape of SARIT cakrapanidatta-ayurvedadipika.xml: text says 4.0, link says 3.0.
    body = (
        '<ref target="http://creativecommons.org/licenses/by-sa/3.0/" type="licence">Distributed by SARIT under a '
        "Creative Commons Attribution-ShareAlike 4.0 Unported License.</ref>"
    )
    root = c.parse_tei(TEI.format(body=body).encode(), "test")
    with pytest.raises(c.LicenseRejectedError, match="contradictory"):
        c.validate_tei_license(root, "test", CONFLICT_ALLOWLIST)


def test_consistent_text_and_link_still_pass_with_larger_allowlist():
    root = c.parse_tei(TEI.format(body=REAL_SHAPE).encode(), "test")
    assert c.validate_tei_license(root, "test", CONFLICT_ALLOWLIST)["license_id"] == "CC-BY-SA-3.0"
