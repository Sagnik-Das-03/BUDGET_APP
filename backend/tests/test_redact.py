"""The masked copy of a statement (app/imports/redact.py): layout, dates and
bank words stay; names and numbers don't. Every value here is made up."""
import re

from app.imports import redact

STATEMENT = """Statement of Account - Priya Ramaswamy
Account No: 123456789012  IFSC: ABCD0001234  Branch: Koramangala
Date        Narration                              Debit       Credit      Balance
03-04-2026  UPI/412345678901/Swiggy/priya.r@okaxis    1,234.50                45,678.90
05-04-2026  NEFT FROM Ramesh Kumar SALARY                       85,000.00   1,30,678.90
07-04-2026  ATM CASH WITHDRAWAL 10:42                 1,234.50                1,29,444.40
"""


def test_names_and_numbers_go_dates_and_bank_words_stay():
    out = redact.Redactor(seed=1).text(STATEMENT)
    for secret in ("Priya", "Ramaswamy", "Ramesh", "Kumar", "Koramangala", "Swiggy", "okaxis",
                   "123456789012", "412345678901", "0001234", "45,678.90", "85,000.00", "1,30,678.90"):
        assert secret not in out, secret
    for kept in ("Statement of Account", "IFSC", "Branch", "Narration", "Debit", "Credit", "Balance",
                 "03-04-2026", "05-04-2026", "NEFT FROM", "SALARY", "ATM CASH WITHDRAWAL", "10:42", "UPI/"):
        assert kept in out, kept
    assert out.count("\n") == STATEMENT.count("\n")
    # Same shape: an Indian-grouped amount stays one, an account number keeps its length.
    assert re.search(r"Account No: \d{12} ", out)
    assert re.search(r"\b\d,\d\d,\d{3}\.\d\d\b", out)


def test_one_number_is_masked_the_same_everywhere():
    out = redact.Redactor(seed=2).text(STATEMENT)
    lines = out.splitlines()
    first, again = lines[3].split()[-2], lines[5].split()[-2]  # 1,234.50 on both rows
    assert first == again and first != "1,234.50"
    assert redact.Redactor(seed=3).text(STATEMENT) != out  # another run, other digits


def test_a_file_gets_a_copy_beside_it_and_only_counts_are_printed(tmp_path, capsys):
    path = tmp_path / "april.txt"
    path.write_text(STATEMENT, encoding="utf-8")
    assert redact.main([str(path), str(tmp_path / "missing.pdf")]) == 0
    copy = tmp_path / "april.redacted.txt"
    assert copy.exists() and "Ramaswamy" not in copy.read_text(encoding="utf-8")
    printed = capsys.readouterr().out
    assert "april.redacted.txt" in printed and "Not a file" in printed
    assert "Ramaswamy" not in printed and "45,678.90" not in printed
