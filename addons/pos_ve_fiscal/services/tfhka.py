"""Command builders for the TFHKA Venezuela direct protocol.

The transport and LRC framing live in the Windows bridge. This module only
builds the documented DATA strings; it never opens a serial port.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


FLAG_21_FORMATS = {
    "00": (8, 2),
    "01": (7, 3),
    "02": (6, 4),
    "11": (9, 1),
    "12": (10, 0),
    "30": (14, 2),
}
_SLOT_COMMANDS = {
    "exempt": " ",
    "rate1": "!",
    "rate2": '"',
    "rate3": "#",
    "rate4": "$",
}


class FiscalPayloadError(ValueError):
    """Raised when an Odoo order cannot be represented by the fiscal device."""


def decimal_value(value, label="amount"):
    try:
        result = Decimal(str(value or 0))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise FiscalPayloadError(f"Invalid {label}.") from error
    if not result.is_finite():
        raise FiscalPayloadError(f"Invalid {label}.")
    return result


def _scaled_digits(value, integer_digits, decimal_digits, label):
    value = decimal_value(value, label)
    if value < 0:
        raise FiscalPayloadError(f"{label} cannot be negative.")
    scale = Decimal(10) ** decimal_digits
    rounded = value.quantize(Decimal(1) / scale, rounding=ROUND_HALF_UP)
    minor_units = int(rounded * scale)
    width = integer_digits + decimal_digits
    if len(str(minor_units)) > width:
        raise FiscalPayloadError(f"{label} exceeds the selected printer format.")
    return f"{minor_units:0{width}d}"


def format_price(value, flag_21):
    try:
        integer_digits, decimal_digits = FLAG_21_FORMATS[str(flag_21)]
    except KeyError as error:
        raise FiscalPayloadError("Unsupported TFHKA Flag 21 value.") from error
    return _scaled_digits(value, integer_digits, decimal_digits, "unit price")


def format_quantity(value, flag_21):
    if str(flag_21) == "30":
        return _scaled_digits(value, 14, 3, "quantity")
    return _scaled_digits(value, 5, 3, "quantity")


def format_payment_amount(value):
    """TFHKA partial-payment amount: 10 integer and 2 decimal digits."""
    return _scaled_digits(value, 10, 2, "payment amount")


def estimate_invoice_total(lines, flag_21, currency_rounding="0.01"):
    """Estimate the amount the printer will total from the encoded unit prices.

    The manual recommends comparing S2 with the administrative system before
    closing. This estimate catches price/quantity precision mismatches before
    sending the transaction; physical acceptance must still verify S2/model
    behavior because printer firmware can round differently.
    """
    try:
        integer_digits, price_decimals = FLAG_21_FORMATS[str(flag_21)]
        rounding = decimal_value(currency_rounding, "currency rounding")
    except (KeyError, FiscalPayloadError) as error:
        raise FiscalPayloadError("Invalid fiscal rounding configuration.") from error
    if rounding <= 0:
        raise FiscalPayloadError("Currency rounding must be positive.")
    total = Decimal("0")
    price_scale = Decimal(10) ** price_decimals
    for line in lines:
        encoded_price = _scaled_digits(
            line.get("unit_price_ves"), integer_digits, price_decimals, "unit price"
        )
        unit_price = Decimal(int(encoded_price)) / price_scale
        quantity = decimal_value(line.get("quantity"), "quantity").quantize(
            Decimal("0.001"), rounding=ROUND_HALF_UP
        )
        subtotal = unit_price * quantity
        slot = line.get("fiscal_slot")
        tax_rate = decimal_value(line.get("tax_rate", 0), "tax rate")
        tax_mode = line.get("tax_mode", "excluded")
        if slot == "exempt" or tax_rate == 0:
            line_total = subtotal
        elif tax_mode == "included":
            line_total = subtotal
        elif tax_mode == "excluded":
            tax_amount = (subtotal * tax_rate / Decimal("100")).quantize(
                rounding, rounding=ROUND_HALF_UP
            )
            line_total = subtotal + tax_amount
        else:
            raise FiscalPayloadError("Invalid fiscal tax mode.")
        total += line_total.quantize(rounding, rounding=ROUND_HALF_UP)
    return total.quantize(rounding, rounding=ROUND_HALF_UP)


def clean_text(value, max_length):
    """Keep printer text single-line and remove protocol control characters."""
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    text = "".join(
        char
        for char in text
        if ord(char) >= 32 and ord(char) not in (0x7F, 0x02, 0x03, 0x04, 0x05, 0x06, 0x15, 0x17)
    )
    # '*' is a delimiter in dynamic customer fields; do not allow input data
    # to inject another field or command.
    return text.replace("*", " ").strip()[:max_length]


def build_invoice_commands(payload):
    """Build the DATA command sequence for a sale invoice.

    The tax rates must already be programmed and verified on the device.
    The HKA-80 foreign-payment/IGTF configuration is validated before this
    function is called.
    """
    flag_21 = str(payload.get("flag_21") or "02")
    model = payload.get("model")
    flag_50_state = str(payload.get("flag_50_state") or "unknown")
    customer = payload.get("customer") or {}
    rif = clean_text(customer.get("vat"), 40)
    name = clean_text(customer.get("name"), 40)
    if not rif or not name:
        raise FiscalPayloadError("Fiscal invoice requires customer RIF/CI and legal name.")

    commands = [f"iR*{rif}", f"iS*{name}"]
    lines = payload.get("lines") or []
    if not lines:
        raise FiscalPayloadError("Fiscal invoice requires at least one product line.")

    max_description = 127 if model == "hka80" else 116
    for line in lines:
        slot = line.get("fiscal_slot")
        command = _SLOT_COMMANDS.get(slot)
        if command is None:
            raise FiscalPayloadError("An order line has no valid TFHKA tax mapping.")
        if slot == "rate4" and model != "hka80":
            raise FiscalPayloadError("TFHKA Tasa 4 is not supported by this printer model.")
        price = format_price(line.get("unit_price_ves"), flag_21)
        quantity = format_quantity(line.get("quantity"), flag_21)
        code = clean_text(line.get("product_code"), 20)
        description = clean_text(line.get("description"), max_description)
        if not description:
            description = "PRODUCTO"
        commands.append(f"{command}{price}{quantity}{code}{description}")

    payments = payload.get("payments") or []
    if not payments:
        raise FiscalPayloadError("Fiscal invoice requires at least one mapped payment.")
    payment_codes = []
    for payment in payments:
        code = int(payment.get("fiscal_code") or 0)
        if code < 1 or code > 24:
            raise FiscalPayloadError("A POS payment method has no valid TFHKA payment code.")
        if model == "hka112" and code > 16:
            raise FiscalPayloadError("HKA-112 only documents payment codes 01–16.")
        if code >= 20 and (model != "hka80" or flag_50_state != "01"):
            raise FiscalPayloadError(
                "Foreign payment codes 20–24 require HKA-80 with verified Flag 50=01."
            )
        payment_codes.append((code, decimal_value(payment.get("amount_ves"), "payment amount")))

    # Use explicit partial-payment amounts for each tender. The device closes
    # when the balance reaches zero (Flag 50=00); with Flag 50=01 the mandatory
    # command 199 closes the document after the payment lines.
    for code, amount in payment_codes:
        commands.append(f"2{code:02d}{format_payment_amount(amount)}")

    # Flag 50=01 requires command 199 to close every fiscal document, including
    # a document paid only with national-currency methods.
    if flag_50_state == "01":
        commands.append("199")
    elif flag_50_state != "00":
        raise FiscalPayloadError("Flag 50 must be verified as 00 or 01 before fiscal emission.")
    return commands


def report_command(report_type):
    if report_type == "x":
        return "I0X"
    if report_type == "z":
        return "I0Z"
    raise FiscalPayloadError("Unsupported fiscal report.")
