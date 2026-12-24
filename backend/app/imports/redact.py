"""A masked copy of a bank statement, safe to share when a new statement
format needs a parser: the layout, the dates and the bank's own words stay,
so the copy still reads like the real thing, but names become xxxx and every
number (amounts, balances, account and reference numbers) gets other digits
in the same shape. One number is masked the same way everywhere in the file,
so a row's amount and the same amount elsewhere still match.

    python -m app.imports.redact <statement.pdf | .txt | .csv> [more files]

Writes <name>.redacted.txt beside each file and prints only counts, never
what it read. Look the copy over before sharing it: a name the bank wrote in
an unusual way, or one that is also a banking word, can slip through."""
import random
import re
import sys
from pathlib import Path

# Kept as they are: what statements are made of, never anyone's name.
KEEP = set("""
a an and at by for from in of on or the to via with no not per
date value txn tran trans transaction transactions remarks remark narration description particulars details
amount amt balance bal debit credit withdrawal withdrawals deposit deposits dr cr ref reference chq cheque check
opening closing total totals sub subtotal brought forward carried page pages statement account acct accounts branch
ifsc micr customer cust id period from to type mode nature status name address joint holder nominee currency inr rs
interest int charges charge fee fees gst igst cgst sgst tax tds service commission penalty
upi neft imps rtgs atm pos nach ecs ach emi sip si mandate autopay auto debit standing instruction
salary sal transfer trf xfer self own cash card debitcard creditcard online net banking netbanking mobile internet
refund reversal rev reversed returned return failed bounce cancelled charges cashback reward
payment pay paid purchase bill recharge loan insurance premium rent fd rd ppf nps mutual fund mf
savings saving sb ca current od cc
jan feb mar apr may jun jul aug sep sept oct nov dec
january february march april june july august september october november december
mon tue wed thu fri sat sun monday tuesday wednesday thursday friday saturday sunday
search criteria list my your our report generated printed list nil
""".split())

_DATE = r"\d{1,2}[-/.](?:\d{1,2}|[A-Za-z]{3,9})[-/.]\d{2,4}|\d{4}-\d{2}-\d{2}"
_TIME = r"\d{1,2}:\d{2}(?::\d{2})?"
_AMOUNT = r"\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+\.\d{1,2}"
_TOKEN = re.compile(rf"(?P<date>{_DATE})|(?P<time>{_TIME})|(?P<amount>{_AMOUNT})|(?P<word>[A-Za-z0-9]+)")


class Redactor:
    """One per file: the same number or name is masked the same way throughout."""

    def __init__(self, seed=None):
        self._random = random.Random(seed)
        self._numbers: dict[str, str] = {}
        self.counts = {"names": 0, "numbers": 0, "kept": 0}

    def _digits(self, token: str) -> str:
        if token not in self._numbers:
            out, first = [], True
            for ch in token:
                if ch.isdigit():
                    out.append(str(self._random.randint(1 if first else 0, 9)))
                    first = False
                else:
                    out.append(ch)
            self._numbers[token] = "".join(out)
            self.counts["numbers"] += 1
        return self._numbers[token]

    def _word(self, word: str) -> str:
        if word.isalpha():
            if word.lower() in KEEP or len(word) <= 2:
                self.counts["kept"] += 1
                return word
            self.counts["names"] += 1
            return "".join("X" if ch.isupper() else "x" for ch in word)
        # Letters and digits together (a reference, a UPI handle): digits
        # changed, letters masked.
        self.counts["numbers"] += 1
        return "".join("X" if ch.isupper() else "x" if ch.isalpha() else ch
                       for ch in self._digits(word))

    def _one(self, m: re.Match) -> str:
        if m.group("date") or m.group("time"):
            return m.group(0)
        if m.group("amount"):
            return self._digits(m.group("amount"))
        return self._word(m.group("word"))

    def text(self, text: str) -> str:
        return _TOKEN.sub(self._one, text)


def read(path: Path) -> str:
    from app.imports.statements.common import decode_text, pdf_text
    content = path.read_bytes()
    return pdf_text(content) if path.suffix.lower() == ".pdf" else decode_text(content)


def redact_file(path: Path) -> tuple[Path, dict]:
    redactor = Redactor()
    out = path.with_name(f"{path.stem}.redacted.txt")
    out.write_text(redactor.text(read(path)), encoding="utf-8")
    return out, redactor.counts


def main(paths: list[str]) -> int:
    if not paths:
        print(__doc__)
        return 2
    for name in paths:
        path = Path(name.strip('"'))
        if not path.is_file():
            print(f"Not a file: {path}")
            continue
        try:
            out, counts = redact_file(path)
        except Exception as e:  # a PDF that won't open, say: say so, go on with the next
            print(f"Couldn't read {path.name}: {e}")
            continue
        print(f"{path.name} -> {out.name}: {counts['names']} names and {counts['numbers']} numbers masked, "
              f"{counts['kept']} bank words kept. Dates are kept. Look it over before sharing.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
