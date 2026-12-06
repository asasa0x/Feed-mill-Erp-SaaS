from __future__ import annotations


def _pdf_escape(text: str) -> str:
    safe = text.encode("ascii", errors="replace").decode("ascii")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def generate_order_pdf(*, title: str, header_lines: list[str], table_headers: list[str], rows: list[list[str]], footer_lines: list[str]) -> bytes:
    """Pure-Python deterministic PDF 1.4 generator for Purchase Orders and Sales Orders."""
    lines: list[tuple[int, str, bool]] = []
    lines.append((16, title, True))
    lines.append((10, "-" * 86, False))
    for hl in header_lines:
        lines.append((10, hl, False))
    lines.append((10, "-" * 86, False))
    lines.append((9, " | ".join(table_headers), True))
    lines.append((9, "-" * 86, False))
    for r in rows:
        lines.append((9, " | ".join(r), False))
    lines.append((10, "-" * 86, False))
    for fl in footer_lines:
        lines.append((10, fl, True))

    stream_cmds = ["BT"]
    y = 760
    for size, text, bold in lines:
        if y < 50:
            break
        font = "/F2" if bold else "/F1"
        stream_cmds.append(f"{font} {size} Tf")
        stream_cmds.append(f"1 0 0 1 42 {y} Tm")
        stream_cmds.append(f"({_pdf_escape(text[:96])}) Tj")
        y -= size + 6
    stream_cmds.append("ET")
    stream_bytes = "\n".join(stream_cmds).encode("ascii")

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>\nendobj\n",
        f"6 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream\nendobj\n",
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(buf)
