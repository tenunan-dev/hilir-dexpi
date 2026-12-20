import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

import dexpi_import
from engines import pid_engine
from example import DOC


def test_document_is_valid_and_renders(tmp_path):
    assert pid_engine.validate_doc(DOC) == []
    svg = open(pid_engine.render_svg(DOC, str(tmp_path / "p.svg")), encoding="utf-8").read()
    assert "T-101" in svg and "P-101" in svg


def test_dexpi_xml_round_trip(tmp_path):
    paths = pid_engine.export_dexpi(DOC, str(tmp_path))
    svg, digest = dexpi_import.parse_dexpi(paths["xml"])
    assert "<svg" in svg and digest["notes"] == []
    assert "T-101" in digest["texts"]


def test_unreadable_xml_is_reported(tmp_path):
    bad = tmp_path / "bad.xml"
    bad.write_text("<not closed")
    with pytest.raises(dexpi_import.UploadError):
        dexpi_import.parse_dexpi(bad)
