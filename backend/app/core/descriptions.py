"""A bank's narration, shortened for lists:
"UPI/DR/4471882/RAVI KUMAR/HDFC/ravi@okhdfc/UPI" -> "UPI to Ravi Kumar".

For showing only: the description itself is never changed, and the full
text stays one hover or click away. "" when no rule fits, so the caller
shows the description as it is.
"""

import re

_IFSC = r"[A-Z]{4}0[A-Z0-9]{6}"

# "UPI/CR/<ref>/<name>/..." - SBI ("WDL TFR UPI/DR/...") and Indian Bank.
_UPI_REF_NAME = re.compile(r"\bUPI/(CR|DR)/\d+/([^/]+)", re.IGNORECASE)
# Indian Bank: "<IFSC>/<name>/<account>/<upi id>/UPI/<ref>/<note>".
_IFSC_NAME_UPI = re.compile(rf"^{_IFSC}/([^/]+)/.*/UPI/", re.IGNORECASE)
# HDFC and others: "UPI-<name>-<upi id>-...".
_UPI_DASH_NAME = re.compile(r"^UPI-([^-]+)-[^-]*@", re.IGNORECASE)

_ATM = re.compile(r"\bATM\b.*\bWDL\b|\bATM WDL\b|\bCASH WDL\b", re.IGNORECASE)
_INTEREST = re.compile(r"^(CREDIT INTEREST|INTEREST CREDIT|INT\.? ?PD)\b", re.IGNORECASE)


def _name(raw: str) -> str:
    """The name in a UPI field, without what follows it in the same field
    (a date, a reference) and in Title Case if the bank shouted it."""
    name = re.match(r"[^\d@]*", raw).group(0)
    name = re.sub(r"\s+", " ", name).strip(" .-_")
    if len(re.sub(r"[^A-Za-z]", "", name)) < 2:
        return ""
    return name.title() if name.isupper() or name.islower() else name


def short(description: str, transaction_type: str) -> str:
    text = description.strip()
    incoming = transaction_type == "Income"
    found = _UPI_REF_NAME.search(text)
    if found:
        incoming = found.group(1).upper() == "CR"
        name = _name(found.group(2))
    else:
        found = _IFSC_NAME_UPI.match(text) or _UPI_DASH_NAME.match(text)
        name = _name(found.group(1)) if found else ""
    if name:
        return f"UPI {'from' if incoming else 'to'} {name}"
    if _ATM.search(text):
        return "ATM cash withdrawal"
    if _INTEREST.match(text):
        return "Interest"
    return ""
