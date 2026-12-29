"""Small PDFs for tests: text at given places on each page, in Helvetica (a
font every PDF reader has, so nothing is embedded). Enough for the statement
readers to be tried from a real PDF file, not only from its text."""


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("cp1252")


def make_pdf(pages: list[list[tuple[float, float, str]]], size: float = 8) -> bytes:
    """`pages`: for each page, (x, y, text) with y counted up from the bottom of an A4 page."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for page in pages:
        stream = b"".join(b"BT /F1 %g Tf %g %g Td (%s) Tj ET\n" % (size, x, y, _escape(text)) for x, y, text in page)
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                       b"/Contents %d 0 R >>" % len(objects))
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = len(out)
    out += b"xref\n0 %d\n%010d 65535 f \n" % (len(objects) + 1, 0)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table)
    return bytes(out)


def lines(text_lines: list[str], top: float = 800, step: float = 14) -> list[tuple[float, float, str]]:
    """One page with these lines, top to bottom. Two or more spaces split a
    line into columns, each set further right, the way statements lay out."""
    page = []
    for n, line in enumerate(text_lines):
        x = 40
        for column in line.split("  "):
            if column.strip():
                page.append((x, top - n * step, column.strip()))
            x += max(60, 4.6 * len(column) + 12)
    return page
