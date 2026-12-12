from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import textwrap


def _pdf_escape(text: str) -> str:
    safe = (text or "").encode("ascii", errors="replace").decode("ascii")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = [
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
]


def _int_to_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts: list[str] = []

    def under_1000(num: int) -> str:
        res: list[str] = []
        if num >= 100:
            res.append(f"{_ONES[num // 100]} Hundred")
            num %= 100
        if num >= 20:
            t = _TENS[num // 10]
            o = _ONES[num % 10]
            res.append(f"{t} {o}".strip())
        elif num > 0:
            res.append(_ONES[num])
        return " ".join(res)

    scales = [
        (1_000_000_000, "Billion"),
        (1_000_000, "Million"),
        (1_000, "Thousand"),
        (1, ""),
    ]
    rem = n
    for divisor, label in scales:
        chunk, rem = divmod(rem, divisor)
        if chunk:
            chunk_words = under_1000(chunk)
            parts.append(f"{chunk_words} {label}".strip())
    return " ".join(parts)


def amount_to_words(amount: Decimal | float | str | int, currency: str = "PKR") -> str:
    """Converts a monetary amount and currency code into readable English words."""
    try:
        dec = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        dec = Decimal("0.00")
    if dec < 0:
        dec = abs(dec)

    whole = int(dec)
    frac = int((dec - Decimal(whole)) * 100)

    cur = (currency or "PKR").strip().upper()
    currency_names: dict[str, tuple[str, str]] = {
        "PKR": ("Rupees", "Paisa"),
        "INR": ("Rupees", "Paise"),
        "USD": ("Dollars", "Cents"),
        "EUR": ("Euros", "Cents"),
        "GBP": ("Pounds", "Pence"),
        "AED": ("Dirhams", "Fils"),
        "SAR": ("Riyals", "Halalas"),
    }
    major_name, minor_name = currency_names.get(cur, (cur, "Cents"))

    whole_words = _int_to_words(whole)
    if frac > 0:
        frac_words = _int_to_words(frac)
        return f"{major_name} {whole_words} And {frac_words} {minor_name} Only"
    return f"{major_name} {whole_words} Only"


def _org_initials(name: str) -> str:
    words = [w for w in (name or "FM").replace("-", " ").split() if w and w[0].isalnum()]
    if not words:
        return "FM"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def _fmt_money(value: Decimal | float | str | int | None, currency: str = "") -> str:
    try:
        dec = Decimal(str(value if value is not None else "0")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError):
        dec = Decimal("0.00")
    formatted = f"{dec:,.2f}"
    return f"{currency} {formatted}".strip() if currency else formatted


def _fmt_num(value: Decimal | float | str | int | None) -> str:
    try:
        dec = Decimal(str(value if value is not None else "0")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError):
        dec = Decimal("0.00")
    if dec == dec.to_integral_value():
        return f"{int(dec):,}"
    return f"{dec:,.2f}"


def _approx_width(text: str, font_size: float, bold: bool = False) -> float:
    # Approximate Helvetica average glyph width for crisp right/center alignment
    factor = 0.54 if bold else 0.51
    return len(text) * font_size * factor


def _wrap_lines(lines: list[str], width: int, max_lines: int) -> list[str]:
    out: list[str] = []
    for raw in lines:
        cleaned = (raw or "").strip()
        if not cleaned:
            continue
        for chunk in textwrap.wrap(cleaned, width=width, break_long_words=True):
            out.append(chunk)
            if len(out) >= max_lines:
                return out
    return out


def generate_styled_invoice_pdf(
    *,
    document_title: str,
    brand_name: str,
    billed_by_lines: list[str],
    billed_to_lines: list[str],
    meta_rows: list[tuple[str, str]],
    items: list[dict],
    currency: str,
    subtotal: Decimal | str | float,
    discount_amount: Decimal | str | float = Decimal("0"),
    tax_amount: Decimal | str | float = Decimal("0"),
    total_amount: Decimal | str | float = Decimal("0"),
    paid_amount: Decimal | str | float = Decimal("0"),
    balance_due: Decimal | str | float = Decimal("0"),
    bank_rows: list[tuple[str, str]] | None = None,
    payment_rows: list[tuple[str, str]] | None = None,
    thank_you_text: str = "Thank You",
) -> bytes:
    """Pure-Python PDF 1.4 invoice renderer matching the warm parchment & dark-brown reference layout.

    All content is strictly populated from live ERP organization, party, item, tax, bank,
    and payment records (zero hardcoded sample data).
    """
    W = 595.0
    H = 842.0
    L = 28.0
    R = W - 28.0
    CW = R - L  # 539 pt

    # Reference color palette
    BG_PARCHMENT = "0.886 0.835 0.757"   # #E2D5C1
    BROWN_DARK = "0.353 0.224 0.082"     # #5A3915 (table header bar)
    BROWN_BORDER = "0.455 0.322 0.169"   # #74522B (thin borders & rules)
    BRONZE_LABEL = "0.525 0.376 0.212"   # #866036 (section labels)
    INK_DARK = "0.145 0.106 0.067"       # #251B11 (primary text)
    WHITE = "1.0 1.0 1.0"
    BADGE_DARK = "0.118 0.106 0.094"     # #1E1B18
    SEAL_BLUE = "0.145 0.325 0.569"      # #255391 (clean stamp ring)

    cmds: list[str] = []

    def rect_fill(x: float, y: float, w: float, h: float, rgb: str) -> None:
        cmds.append(f"{rgb} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")

    def rect_stroke(x: float, y: float, w: float, h: float, rgb: str = BROWN_BORDER, lw: float = 0.75) -> None:
        cmds.append(f"{lw:.2f} w {rgb} RG {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")

    def hline(x1: float, x2: float, y: float, rgb: str = BROWN_BORDER, lw: float = 0.65) -> None:
        cmds.append(f"{lw:.2f} w {rgb} RG {x1:.2f} {y:.2f} m {x2:.2f} {y:.2f} l S")

    def draw_text(
        text: str,
        x: float,
        y: float,
        size: float = 9.0,
        rgb: str = INK_DARK,
        font: str = "/F1",
        align: str = "left",
    ) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        tx = x
        if align == "right":
            tx = x - _approx_width(clean, size, bold=(font == "/F2"))
        elif align == "center":
            tx = x - (_approx_width(clean, size, bold=(font == "/F2")) / 2.0)
        cmds.append(f"BT {rgb} rg {font} {size:.1f} Tf 1 0 0 1 {tx:.2f} {y:.2f} Tm ({_pdf_escape(clean)}) Tj ET")

    def draw_circle(cx: float, cy: float, radius: float, rgb: str, lw: float = 1.0) -> None:
        # 4-segment cubic Bezier circle approximation
        k = 0.5522847498 * radius
        cmds.append(f"{lw:.2f} w {rgb} RG")
        cmds.append(f"{cx + radius:.2f} {cy:.2f} m")
        cmds.append(f"{cx + radius:.2f} {cy + k:.2f} {cx + k:.2f} {cy + radius:.2f} {cx:.2f} {cy + radius:.2f} c")
        cmds.append(f"{cx - k:.2f} {cy + radius:.2f} {cx - radius:.2f} {cy + k:.2f} {cx - radius:.2f} {cy:.2f} c")
        cmds.append(f"{cx - radius:.2f} {cy - k:.2f} {cx - k:.2f} {cy - radius:.2f} {cx:.2f} {cy - radius:.2f} c")
        cmds.append(f"{cx + k:.2f} {cy - radius:.2f} {cx + radius:.2f} {cy - k:.2f} {cx + radius:.2f} {cy:.2f} c S")

    # 1. Warm parchment background across full page
    rect_fill(0, 0, W, H, BG_PARCHMENT)

    # 2. Top-Left Brand Badge (50x50 pt) + Centered Document Title
    badge_x, badge_y, badge_s = L, H - 72.0, 50.0
    rect_fill(badge_x, badge_y + 16.0, badge_s, badge_s - 16.0, WHITE)
    rect_fill(badge_x, badge_y, badge_s, 16.0, BADGE_DARK)
    rect_stroke(badge_x, badge_y, badge_s, badge_s, BROWN_BORDER, 0.5)
    initials = _org_initials(brand_name)
    draw_text(initials, badge_x + badge_s / 2.0, badge_y + 27.0, size=15.0, rgb=BROWN_DARK, font="/F2", align="center")
    draw_text("ERP BILLING", badge_x + badge_s / 2.0, badge_y + 5.5, size=5.6, rgb=WHITE, font="/F2", align="center")

    title_display = document_title[:42]
    draw_text(title_display, W / 2.0, H - 52.0, size=19.0, rgb=INK_DARK, font="/F1", align="center")

    # 3. Three-Column Metadata Block (Billed By | Billed To | Invoice Meta)
    meta_top = H - 102.0
    col1_x = L
    col2_x = 228.0
    col3_label_x = 400.0
    col3_colon_x = 456.0
    col3_val_x = 464.0

    draw_text("Billed By", col1_x, meta_top, size=9.0, rgb=BRONZE_LABEL, font="/F2")
    draw_text("Billed To", col2_x, meta_top, size=9.0, rgb=BRONZE_LABEL, font="/F2")

    by_wrapped = _wrap_lines(billed_by_lines, width=32, max_lines=9)
    to_wrapped = _wrap_lines(billed_to_lines, width=27, max_lines=9)

    y1 = meta_top - 14.0
    for idx, line in enumerate(by_wrapped):
        draw_text(line, col1_x, y1, size=8.5, rgb=INK_DARK, font="/F2" if idx == 0 else "/F1")
        y1 -= 11.5

    y2 = meta_top - 14.0
    for idx, line in enumerate(to_wrapped):
        draw_text(line, col2_x, y2, size=8.5, rgb=INK_DARK, font="/F2" if idx == 0 else "/F1")
        y2 -= 11.5

    y3 = meta_top
    for lbl, val in meta_rows[:5]:
        draw_text(lbl, col3_label_x, y3, size=8.5, rgb=BRONZE_LABEL, font="/F1")
        draw_text(":", col3_colon_x, y3, size=8.5, rgb=INK_DARK, font="/F1")
        draw_text(str(val)[:22], col3_val_x, y3, size=8.5, rgb=INK_DARK, font="/F2")
        y3 -= 13.0

    # 4. Itemized Table + Totals Container
    table_top = min(y1, y2, y3) - 14.0
    if table_top > H - 210.0:
        table_top = H - 210.0
    if table_top < 470.0:
        table_top = 470.0

    # Columns inside table [L..R]
    c_sno = L + 10.0
    c_prod = L + 40.0
    c_unit = L + 258.0
    c_rate_r = L + 365.0
    c_qty_r = L + 432.0
    c_amt_r = R - 10.0

    hdr_h = 20.0
    # Dark brown header bar
    rect_fill(L + 2.0, table_top - hdr_h - 2.0, CW - 4.0, hdr_h, BROWN_DARK)
    hdr_text_y = table_top - 15.0
    draw_text("S.No", c_sno, hdr_text_y, size=8.2, rgb=WHITE, font="/F2")
    draw_text("Product / Description", c_prod, hdr_text_y, size=8.2, rgb=WHITE, font="/F2")
    draw_text("Unit", c_unit, hdr_text_y, size=8.2, rgb=WHITE, font="/F2")
    draw_text("Rate", c_rate_r, hdr_text_y, size=8.2, rgb=WHITE, font="/F2", align="right")
    draw_text("Qty", c_qty_r, hdr_text_y, size=8.2, rgb=WHITE, font="/F2", align="right")
    draw_text("Amount", c_amt_r, hdr_text_y, size=8.2, rgb=WHITE, font="/F2", align="right")

    cur_y = table_top - hdr_h - 4.0
    hline(L, R, cur_y, BROWN_BORDER, 0.7)

    max_rows = 9
    display_items = items[:max_rows]
    if not display_items:
        display_items = [{"description": "No line items", "unit": "-", "unit_price": 0, "quantity": 0, "line_total": 0}]

    row_h = 18.0
    for idx, it in enumerate(display_items, start=1):
        row_text_y = cur_y - 12.5
        desc = str(it.get("description") or "Item")[:38]
        unit = str(it.get("unit") or "-")[:10]
        rate = _fmt_num(it.get("unit_price", 0))
        qty = _fmt_num(it.get("quantity", 0))
        line_amt = _fmt_money(it.get("line_total", 0), currency)

        draw_text(str(idx), c_sno + 4.0, row_text_y, size=8.5, rgb=INK_DARK, font="/F1")
        draw_text(desc, c_prod, row_text_y, size=8.5, rgb=INK_DARK, font="/F1")
        draw_text(unit, c_unit, row_text_y, size=8.2, rgb=INK_DARK, font="/F1")
        draw_text(rate, c_rate_r, row_text_y, size=8.5, rgb=INK_DARK, font="/F1", align="right")
        draw_text(qty, c_qty_r, row_text_y, size=8.5, rgb=INK_DARK, font="/F1", align="right")
        draw_text(line_amt, c_amt_r, row_text_y, size=8.5, rgb=INK_DARK, font="/F1", align="right")

        cur_y -= row_h
        hline(L, R, cur_y, BROWN_BORDER, 0.5)

    if len(items) > max_rows:
        draw_text(
            f"... and {len(items) - max_rows} additional item(s)",
            c_prod,
            cur_y - 12.0,
            size=8.0,
            rgb=BRONZE_LABEL,
            font="/F3",
        )
        cur_y -= 16.0
        hline(L, R, cur_y, BROWN_BORDER, 0.5)

    # Right-aligned Summary Rows inside container
    sub_dec = Decimal(str(subtotal or 0))
    disc_dec = Decimal(str(discount_amount or 0))
    tax_dec = Decimal(str(tax_amount or 0))
    tot_dec = Decimal(str(total_amount or 0))
    paid_dec = Decimal(str(paid_amount or 0))
    bal_dec = Decimal(str(balance_due or 0))

    summary_rows: list[tuple[str, str]] = [("Sub Total", _fmt_money(sub_dec, currency))]
    if disc_dec > 0:
        summary_rows.append(("Discount", f"-{_fmt_money(disc_dec, currency)}"))
    summary_rows.append(("Tax", _fmt_money(tax_dec, currency)))
    if paid_dec > 0:
        summary_rows.append(("Paid Amount", _fmt_money(paid_dec, currency)))
        summary_rows.append(("Balance Due", _fmt_money(bal_dec, currency)))

    sum_lbl_x = 378.0
    sum_colon_x = 456.0
    cur_y -= 4.0
    for lbl, val in summary_rows:
        cur_y -= 14.5
        draw_text(lbl, sum_lbl_x, cur_y, size=8.5, rgb=INK_DARK, font="/F1")
        draw_text(":", sum_colon_x, cur_y, size=8.5, rgb=INK_DARK, font="/F1")
        draw_text(val, c_amt_r, cur_y, size=8.5, rgb=INK_DARK, font="/F1", align="right")

    cur_y -= 7.0
    # Full-width Total band
    hline(L, R, cur_y, BROWN_BORDER, 0.8)
    total_band_h = 22.0
    total_text_y = cur_y - 14.5
    draw_text("Total", L + 10.0, total_text_y, size=9.5, rgb=INK_DARK, font="/F2")
    draw_text(":", 295.0, total_text_y, size=9.5, rgb=INK_DARK, font="/F2")
    draw_text(_fmt_money(tot_dec, currency), c_amt_r, total_text_y, size=10.0, rgb=INK_DARK, font="/F2", align="right")
    cur_y -= total_band_h

    # Outer border around entire table + totals block
    rect_stroke(L, cur_y, CW, table_top - cur_y, BROWN_BORDER, 0.85)

    # 5. Amount in Words Box
    cur_y -= 6.0
    words_h = 21.0
    words_str = amount_to_words(tot_dec, currency)
    rect_stroke(L, cur_y - words_h, CW, words_h, BROWN_BORDER, 0.75)
    draw_text(words_str[:92], L + 8.0, cur_y - 14.0, size=8.5, rgb=INK_DARK, font="/F1")
    cur_y -= words_h + 14.0

    # 6. Bank Details Section (matching bordered table box from reference)
    bank_entries = bank_rows or [
        ("Bank Name", "Not Configured"),
        ("Holder Name", brand_name),
        ("Account Number", "Configure in Cash & Bank Accounts"),
        ("Branch / Code", "-"),
    ]
    draw_text("Bank Details:", L, cur_y, size=8.8, rgb=BRONZE_LABEL, font="/F2")
    cur_y -= 6.0
    bank_row_h = 15.5
    bank_box_h = bank_row_h * len(bank_entries) + 6.0
    rect_stroke(L, cur_y - bank_box_h, CW, bank_box_h, BROWN_BORDER, 0.75)
    by_cursor = cur_y - 13.0
    for lbl, val in bank_entries:
        draw_text(lbl, L + 8.0, by_cursor, size=8.3, rgb=BRONZE_LABEL, font="/F1")
        draw_text(":", 196.0, by_cursor, size=8.3, rgb=INK_DARK, font="/F1")
        draw_text(str(val)[:58], 246.0, by_cursor, size=8.3, rgb=INK_DARK, font="/F1")
        by_cursor -= bank_row_h
    cur_y -= bank_box_h + 12.0

    # 7. Payment Details Section (matching lower boxed payment section from reference)
    pay_entries = payment_rows or [
        ("Payment Status", "Unpaid"),
        ("Paid / Balance", f"{_fmt_money(paid_dec, currency)} Paid  |  {_fmt_money(bal_dec, currency)} Balance Due"),
        ("Payment Method", "Bank Transfer / Cash / Cheque"),
    ]
    draw_text("Payment Details:", L, cur_y, size=8.8, rgb=BRONZE_LABEL, font="/F2")
    cur_y -= 6.0
    pay_row_h = 15.5
    pay_box_h = pay_row_h * len(pay_entries) + 6.0
    rect_stroke(L, cur_y - pay_box_h, CW, pay_box_h, BROWN_BORDER, 0.75)
    py_cursor = cur_y - 13.0
    for lbl, val in pay_entries:
        draw_text(lbl, L + 8.0, py_cursor, size=8.3, rgb=BRONZE_LABEL, font="/F1")
        draw_text(":", 196.0, py_cursor, size=8.3, rgb=INK_DARK, font="/F1")
        draw_text(str(val)[:58], 246.0, py_cursor, size=8.3, rgb=INK_DARK, font="/F1")
        py_cursor -= pay_row_h

    # 8. Bottom Seal & Signature Boxes + Thank You Footer
    box_s = 60.0
    box_y = 48.0
    label_y = box_y + box_s + 8.0

    # Seal box (left)
    draw_text("Seal", L, label_y, size=8.8, rgb=BRONZE_LABEL, font="/F2")
    rect_fill(L, box_y, box_s, box_s, WHITE)
    rect_stroke(L, box_y, box_s, box_s, BROWN_BORDER, 0.5)
    scx, scy = L + box_s / 2.0, box_y + box_s / 2.0
    draw_circle(scx, scy, 22.0, SEAL_BLUE, 1.3)
    draw_circle(scx, scy, 17.5, SEAL_BLUE, 0.6)
    draw_text(initials, scx, scy + 1.0, size=10.5, rgb=SEAL_BLUE, font="/F2", align="center")
    draw_text("VERIFIED", scx, scy - 9.0, size=5.2, rgb=SEAL_BLUE, font="/F2", align="center")

    # Signature box (right)
    sig_x = R - box_s
    draw_text("Signature", R, label_y, size=8.8, rgb=BRONZE_LABEL, font="/F2", align="right")
    rect_fill(sig_x, box_y, box_s, box_s, WHITE)
    rect_stroke(sig_x, box_y, box_s, box_s, BROWN_BORDER, 0.5)
    # Minimal decorative signature baseline & label
    hline(sig_x + 8.0, sig_x + box_s - 8.0, box_y + 22.0, BROWN_BORDER, 0.5)
    draw_text("Authorized", sig_x + box_s / 2.0, box_y + 11.0, size=6.5, rgb=BRONZE_LABEL, font="/F3", align="center")

    # Thank You & bottom rule
    draw_text(thank_you_text, W / 2.0, 26.0, size=10.0, rgb=BRONZE_LABEL, font="/F2", align="center")
    hline(L, R, 16.0, BROWN_BORDER, 1.0)

    stream_bytes = "\n".join(cmds).encode("ascii")

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R /F2 5 0 R /F3 6 0 R >> >> /Contents 7 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >>\nendobj\n",
        f"7 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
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


def generate_order_pdf(*, title: str, header_lines: list[str], table_headers: list[str], rows: list[list[str]], footer_lines: list[str]) -> bytes:
    """Pure-Python deterministic PDF 1.4 generator for Purchase Orders, Sales Orders, and Reports."""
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


def generate_khata_statement_pdf(
    *,
    org_name: str,
    party_type: str,
    party_name: str,
    party_code: str,
    party_phone: str | None = None,
    party_city: str | None = None,
    currency: str = "PKR",
    date_from: str | None = None,
    date_to: str | None = None,
    opening_balance: str = "0.0000",
    total_debits: str = "0.0000",
    total_credits: str = "0.0000",
    advance_balance: str = "0.0000",
    closing_balance: str = "0.0000",
    balance_side: str = "settled",
    statement_lines: list[dict] | None = None,
) -> bytes:
    """Generate a clean, printable Party Khata Statement PDF (pure Python, zero dependencies)."""
    title = f"{org_name} — {'Supplier' if party_type == 'supplier' else 'Customer'} Khata Statement"
    period_str = (
        f"{date_from or 'Beginning'} to {date_to or 'Present'}"
        if (date_from or date_to)
        else "All Transactions"
    )
    header_lines = [
        f"Party: {party_name} ({party_code})",
        f"Contact: {party_phone or '-'}   |   City: {party_city or '-'}",
        f"Statement Period: {period_str}   |   Currency: {currency}",
        f"Opening / B-F: {_fmt_money(opening_balance, currency)}   |   Unallocated Advance: {_fmt_money(advance_balance, currency)}",
    ]
    table_headers = ["Date", "Ref #", "Particulars", "Method", "Debit", "Credit", "Balance"]
    rows: list[list[str]] = []
    for ln in statement_lines or []:
        rows.append(
            [
                str(ln.get("date", ""))[:10],
                str(ln.get("number", ""))[:12],
                str(ln.get("particulars", ""))[:28],
                str(ln.get("payment_method") or "-")[:10],
                _fmt_num(ln.get("debit", "0")),
                _fmt_num(ln.get("credit", "0")),
                _fmt_num(ln.get("balance", "0")),
            ]
        )
    if not rows:
        rows.append(["-", "-", "No transactions in period", "-", "0.00", "0.00", _fmt_num(closing_balance)])

    footer_lines = [
        f"Period Debits: {_fmt_money(total_debits, currency)}   |   Period Credits: {_fmt_money(total_credits, currency)}",
        f"Closing Balance: {_fmt_money(closing_balance, currency)} ({balance_side.upper()})",
        f"In Words: {amount_to_words(abs(Decimal(str(closing_balance))), currency)}",
    ]
    return generate_order_pdf(
        title=title,
        header_lines=header_lines,
        table_headers=table_headers,
        rows=rows,
        footer_lines=footer_lines,
    )
