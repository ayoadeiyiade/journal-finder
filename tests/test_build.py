import json
from pathlib import Path

import pytest

import build_data as B

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def journals():
    js = B.parse_doaj((FIX / "doaj_sample.csv").read_text(encoding="utf-8"))
    B.add_sjr(js, B.parse_sjr((FIX / "sjr_sample.csv").read_text(encoding="utf-8")))
    return {j["title"]: j for j in js}


@pytest.mark.parametrize("raw, expected", [
    ("1234-567x", "1234-567X"), ("1234567X", "1234-567X"), (" 1234 5678 ", "1234-5678"),
    ("", ""), ("12345", ""),
])
def test_norm_issn(raw, expected):
    assert B.norm_issn(raw) == expected


def test_comma_decimals():
    assert B.to_number("2,413") == pytest.approx(2.413)
    assert B.to_number("") is None


def test_doaj_fields(journals):
    j = journals["African Journal of Health Informatics"]
    assert j["issns"] == ["1234-5678", "2345-678X"]
    assert j["fee"] is False and j["fee_amount"] == ""
    assert j["africa"] is True and j["country"] == "Nigeria"
    assert j["weeks"] == 8
    assert j["subjects"] == ["Medicine", "Technology"]
    assert "Electronic computers. Computer science" in j["topics"]
    assert j["publisher"] == "Example Press Lagos"
    assert j["guidelines"].startswith("https://")


def test_fee_and_waiver(journals):
    j = journals["Journal of Explainable Computing"]
    assert j["fee"] is True and j["fee_amount"] == "1500 EUR"
    assert j["waiver"] is True and j["seal"] is True


def test_sjr_matches_on_any_issn(journals):
    # SJR lists this journal under both ISSNs without hyphens
    j = journals["African Journal of Health Informatics"]
    assert j["scopus"] and j["quartile"] == "Q3" and j["sjr"] == pytest.approx(0.512) and j["h_index"] == 14
    assert journals["Journal of Explainable Computing"]["quartile"] == "Q1"


def test_unranked_journal_left_alone(journals):
    j = journals["Kenya Agricultural Research Letters"]
    assert not j["scopus"] and j["quartile"] == "" and j["sjr"] is None


def test_non_journals_ignored_in_sjr():
    sjr = B.parse_sjr((FIX / "sjr_sample.csv").read_text(encoding="utf-8"))
    assert "9999-9999" not in sjr


def test_payload_round_trip(journals, tmp_path):
    payload = B.to_payload(list(journals.values()), {"doaj": 4})
    assert payload["count"] == 4 and payload["fields"] == B.FIELDS
    assert all(len(r) == len(B.FIELDS) for r in payload["rows"])
    titles = [r[0] for r in payload["rows"]]
    assert titles == sorted(titles, key=str.lower)
    json.dumps(payload)  # serialisable


def test_cli_offline(tmp_path):
    out = tmp_path / "j.json"
    B.main(["--doaj", str(FIX / "doaj_sample.csv"), "--sjr", str(FIX / "sjr_sample.csv"), "--no-openalex", "--out", str(out)])
    data = json.loads(out.read_text())
    assert data["sources"] == {"doaj": 4, "scimago": 2}


def test_renamed_columns_still_parse():
    csv_text = "Journal title,Journal EISSN (online version),APC,Country of publisher,Publisher\nX Journal,1111-2222,No,Ghana,Accra Press\n"
    [j] = B.parse_doaj(csv_text)
    assert j["issns"] == ["1111-2222"] and j["africa"] and j["publisher"] == "Accra Press" and not j["fee"]


def test_compact_output():
    j = {"url": "https://j.example.org/", "guidelines": "https://j.example.org/authors", "fee": True}
    assert B.compact(j, "guidelines") == "/authors"
    assert B.compact(j, "fee") == 1
    j2 = {"url": "https://j.example.org", "guidelines": "https://other.org/guide"}
    assert B.compact(j2, "guidelines") == "https://other.org/guide"


def test_missing_sjr_file_is_skipped(tmp_path):
    out = tmp_path / "j.json"
    B.main(["--doaj", str(FIX / "doaj_sample.csv"), "--sjr", str(tmp_path / "nope.csv"), "--no-openalex", "--out", str(out)])
    assert "scimago" not in json.loads(out.read_text())["sources"]
