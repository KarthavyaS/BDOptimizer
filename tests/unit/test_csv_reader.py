
import pytest

from packages.ingestion.csv_reader import read_csv


# TEST 1: Read a valid CSV file
def test_read_valid_csv(tmp_path):

    csv_file = tmp_path / "machines.csv"

    csv_file.write_text(
        "machine_code,capacity\n"
        "M-01,100\n"
        "M-02,150\n",
        encoding="utf-8"
    )

    result = read_csv(csv_file)

    assert len(result) == 2
    assert result[0]["machine_code"] == "M-01"
    assert result[1]["capacity"] == "150"


# TEST 2: Reject missing file
def test_missing_csv_file():

    with pytest.raises(FileNotFoundError):
        read_csv("missing.csv")


# TEST 3: Reject empty CSV
def test_empty_csv(tmp_path):

    csv_file = tmp_path / "empty.csv"
    csv_file.write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="headers"):
        read_csv(csv_file)


# TEST 4: Reject duplicate headers
def test_duplicate_headers(tmp_path):

    csv_file = tmp_path / "duplicate.csv"

    csv_file.write_text(
        "machine_code,machine_code\n"
        "M-01,M-02\n",
        encoding="utf-8"
    )

    with pytest.raises(ValueError, match="Duplicate"):
        read_csv(csv_file)


# TEST 5: Reject extra values
def test_extra_values_in_row(tmp_path):

    csv_file = tmp_path / "invalid.csv"

    csv_file.write_text(
        "machine_code,capacity\n"
        "M-01,100,extra\n",
        encoding="utf-8"
    )

    with pytest.raises(ValueError, match="more values"):
        read_csv(csv_file)
