"""GSTIN rules: 2-digit state code + 10-character PAN + entity number + 'Z' + check character."""
import re

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}
PATTERN = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")

# Which kind of character each position must hold. "?" is a letter or a digit.
SHAPE = "00AAAAA0000A?Z?"
TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7", "A": "4"}
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G", "7": "T", "4": "A"}
SAME_GLYPH = {"0": "O", "O": "0", "1": "I", "I": "1"}


def check_character(first14: str) -> str:
    """The published mod-36 scheme: weights 1, 2, 1, 2..., add the two base-36 digits of each product."""
    total = 0
    for i, ch in enumerate(first14):
        product = ALPHABET.index(ch) * (1 + i % 2)
        total += product // 36 + product % 36
    return ALPHABET[-total % 36]


def is_valid(gstin: str) -> bool:
    return bool(PATTERN.fullmatch(gstin)) and gstin[:2] in STATES and check_character(gstin[:14]) == gstin[14]


def tidy(raw: str) -> str:
    """Fix only what the format itself settles: a letter where a digit must be, and the reverse.

    Where both are allowed (positions 13 and 15), 0/O and 1/I look the same in print, so the check
    character decides. Nothing else is changed: a wrong GSTIN must stay wrong and be caught.
    """
    text = re.sub(r"[^0-9A-Z]", "", raw.upper())
    if len(text) != 15:
        return text
    out = ""
    for ch, kind in zip(text, SHAPE):
        if kind == "0":
            ch = TO_DIGIT.get(ch, ch)
        elif kind == "A":
            ch = TO_LETTER.get(ch, ch)
        elif kind == "Z" and ch in "27":
            ch = "Z"
        out += ch
    if is_valid(out):
        return out
    options = {a + "Z" + b for a in {out[12], SAME_GLYPH.get(out[12], out[12])}
               for b in {out[14], SAME_GLYPH.get(out[14], out[14])}} if out[13] == "Z" else set()
    good = [out[:12] + o for o in options if is_valid(out[:12] + o)]
    return good[0] if len(good) == 1 else out
