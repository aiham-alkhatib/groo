"""A real PDF built by hand for the tests -- no customer file needed (from experiments/pdf_highlight).

Each page is a list of lines of Helvetica text. A line is a string (placed top-down, 20 points apart)
or (text, y) to put it at a height of its own -- written in the order given, so a table's title can
come AFTER its rows in the text while standing above them on the page, as in a real catalogue. An
empty list is a page with no text layer, like a scan.
"""
from __future__ import annotations

from pathlib import Path


def tiny_pdf(path: Path, pages: list[list], rotate: int = 0, compress: bool = False) -> None:
    """`compress`: the page text Flate-packed, as most real PDFs are -- its words are then not
    readable in the file's bytes, only through a PDF reader."""
    import zlib
    objs: list[tuple[int, bytes]] = []
    kids = []
    font_id = 3 + 2 * len(pages)
    for n, lines in enumerate(pages):
        page_id, content_id = 3 + 2 * n, 4 + 2 * n
        kids.append(page_id)
        body = ""
        for i, line in enumerate(lines):
            text, y = (line if isinstance(line, tuple) else (line, 700 - 20 * i))
            body += f"BT /F1 12 Tf 72 {y} Td ({text}) Tj ET\n"
        stream = body.encode("latin-1")
        packed = b""
        if compress:
            stream, packed = zlib.compress(stream), b" /Filter /FlateDecode"
        objs.append((page_id, (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Rotate {rotate} "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>").encode()))
        objs.append((content_id, b"<< /Length %d%s >>\nstream\n" % (len(stream), packed) + stream + b"\nendstream"))
    objs.insert(0, (2, f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()))
    objs.insert(0, (1, b"<< /Type /Catalog /Pages 2 0 R >>"))
    objs.append((font_id, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))
    objs.sort()
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for oid, data in objs:
        offsets[oid] = len(out)
        out += b"%d 0 obj\n" % oid + data + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for oid in range(1, len(objs) + 1):
        out += b"%010d 00000 n \n" % offsets[oid]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))
