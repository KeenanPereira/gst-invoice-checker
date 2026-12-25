"""The label of an invoice, in the same shape the parser returns."""

FIELDS = ("invoice_number", "invoice_date", "supplier_gstin", "buyer_gstin", "place_of_supply",
          "taxable_value", "cgst", "sgst", "igst", "grand_total")


def truth(label: dict) -> dict:
    t = label["totals"]
    local = label["supply_type"] == "intra_state"
    return {
        "invoice_number": label["invoice_number"], "invoice_date": label["invoice_date"],
        "supplier_gstin": label["supplier"]["gstin"], "buyer_gstin": label["buyer"]["gstin"],
        "place_of_supply": label["place_of_supply"][-3:-1],
        "taxable_value": t["taxable_value"],
        # A tax the invoice does not carry is not printed, so the right reading is "none"
        "cgst": t["cgst"] if local else None, "sgst": t["sgst"] if local else None,
        "igst": None if local else t["igst"],
        "grand_total": t["grand_total"],
    }


def right(read: dict, true: dict) -> dict:
    return {f: read[f] == true[f] for f in FIELDS}
