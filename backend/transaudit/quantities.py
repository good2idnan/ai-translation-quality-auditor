"""Extract comparable facts without converting units or guessing ambiguous dates."""

import re
from collections import Counter, defaultdict
from decimal import Decimal

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬٪", "01234567890123456789.,%")
UNITS = {
    "mg": "ملغ|مجم|ملجم|ميليغرام|milligrams?|mg",
    "g": "غرام|جرام|غم|غ|grams?|g",
    "ml": "مل|ملليلتر|milliliters?|ml",
    "kg": "كيلوغرام|كجم|kg|kilograms?",
    "SAR": "ريال سعودي|ريالات|ريال|ر[.]س|sar|riyals?",
    "USD": "دولار|usd|dollars?",
    "minutes": "دقائق|دقيقة|minutes?|mins?",
    "hours": "ساعات|ساعة|hours?|hrs?",
    "days": "أيام|ايام|يوم|days?",
    "%": "percent|بالمئة|بالمائة|%",
}
WORDS = {
    "ساعتين": (2, "hours"),
    "ساعتان": (2, "hours"),
    "ساعة واحدة": (1, "hours"),
    "ساعة": (1, "hours"),
    "دقيقتين": (2, "minutes"),
    "يومين": (2, "days"),
    "two hours": (2, "hours"),
    "one hour": (1, "hours"),
    "an hour": (1, "hours"),
    "three hours": (3, "hours"),
    "ثلاث ساعات": (3, "hours"),
    "two minutes": (2, "minutes"),
    "two days": (2, "days"),
}
UNIT = "|".join(f"(?:{v})" for v in UNITS.values())
TOKEN = re.compile(
    r"(?<!\d)(?P<date>\d{1,4}[-/]\d{1,2}[-/]\d{1,4})(?!\d)"
    r"|(?<!\d)(?P<time>\d{1,2}:\d{2})(?:\s*(?P<period>am|pm|ص|م)(?!\w))?"
    r"|(?P<prefix>(?:(?:\bSAR|\bUSD|\$)\s*)?)(?P<value>[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    rf"(?:\s*(?P<unit>{UNIT})(?![A-Za-zء-ي]))?"
    r"|\b(?P<word>" + "|".join(WORDS) + r")\b",
    re.I,
)


def extract(text: str) -> dict[str, list[tuple[str, str]]]:
    values = defaultdict(list)
    for m in TOKEN.finditer(text.translate(DIGITS)):
        tag = m.lastgroup
        if tag == "date":
            parts = re.split("[-/]", m["date"])
            key = "date"
            # Preserve order and year position, including ambiguous day/month pairs.
            value = ("Y-" if len(parts[0]) == 4 else "") + "-".join(str(int(p)) for p in parts)
        elif tag in ("time", "period"):
            h, minute = map(int, m["time"].split(":"))
            if m["period"]:
                h = h % 12 + (12 if m["period"].lower() in {"pm", "م"} else 0)
            key, value = "time", f"{h}:{minute}"
        else:
            if tag == "word":
                number, unit = WORDS[m["word"].lower()]
            else:
                number = Decimal(m["value"].replace(",", ""))
                u = m["unit"] or m["prefix"].strip().replace("$", "USD")
                unit = next((k for k, v in UNITS.items() if re.fullmatch(v, u, re.I)), "")
            key = (
                "duration"
                if unit in {"minutes", "hours", "days"}
                else "unit"
                if unit in {"mg", "g", "ml", "kg"}
                else "currency"
                if unit in {"SAR", "USD"}
                else "percentage"
                if unit == "%"
                else "number"
            )
            value = (
                format(number, "f").rstrip("0").rstrip(".") if "." in str(number) else str(number)
            ) + unit
        values[key].append((value, text[m.start() : m.end()]))
    return values


def differences(source: str, target: str):
    left, right = extract(source), extract(target)
    # A dropped unit and the resulting bare number describe one issue.
    for key in sorted((left.keys() | right.keys()) - {"number"}):
        for side, other in ((left, right), (right, left)):
            extra = Counter(v for v, _ in side[key]) - Counter(v for v, _ in other[key])
            for v in extra.elements():
                for pair in other["number"]:
                    if pair[0] == re.sub(r"[a-zA-Z%]+$", "", v):
                        other["number"].remove(pair)
                        other[key].append(pair)
                        break
    for key in sorted(left.keys() | right.keys()):
        a, b = left[key], right[key]
        va, vb = Counter(v for v, _ in a), Counter(v for v, _ in b)
        if va != vb:

            def quote(pairs, delta):
                return next((q for v, q in pairs if delta[v]), None)

            yield key, quote(a, va - vb), quote(b, vb - va)
