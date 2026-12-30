"""Domain-specific screening criteria. Only trusted, built-in text enters judge instructions."""

import json
import re

from .ingestion import InvalidDataset

Glossary = dict[str, list[list[str]]]
DEFAULT_DOMAIN = "healthcare"
MAX_TERMS = 50
MAX_LENGTH = 80

# Each concept has literal source forms and accepted target alternatives.
PROFILES = {
    "general": (
        "General",
        "Check who did what, requests, timing, tone and changes to the speaker’s intent.",
        {
            "service": [["خدمة", "خدمات"], ["service", "services", "support"]],
            "delay": [["تأخير", "تاخير"], ["delay", "delays", "delayed", "late", "lateness"]],
            "message": [
                ["رسالة", "رسائل"],
                ["message", "messages", "letter", "letters", "text", "email"],
            ],
            "meeting": [["اجتماع", "اجتماعات"], ["meeting", "meetings", "conference"]],
            "address": [["عنوان"], ["address", "location", "title", "heading"]],
            "complaint": [["شكوى", "شكاوى"], ["complaint", "complaints", "grievance", "grievances"]],
        },
    ),
    "healthcare": (
        "Healthcare",
        "Check symptoms and their absence, treatments, dosages, appointments and insurance decisions. Do not infer diagnoses or give medical advice.",
        {},  # Filled from the configured healthcare glossary.
    ),
    "finance": (
        "Finance",
        "Check amounts, currencies, rates, debit versus credit, payment status and due dates.",
        {
            "invoice": [["فاتورة", "فواتير"], ["invoice", "invoices", "bill", "bills"]],
            "balance": [["رصيد"], ["balance", "credit", "funds"]],
            "loan": [["قرض", "قروض"], ["loan", "loans", "lending"]],
            "interest_rate": [
                ["سعر الفائدة", "معدل الفائدة"],
                ["interest rate", "interest rates", "rate of interest"],
            ],
            "deposit": [["إيداع", "ايداع"], ["deposit", "deposited", "credit", "credited"]],
            "withdrawal": [
                ["سحب نقدي", "سحب النقود"],
                ["withdrawal", "withdraw", "withdrew", "withdrawn"],
            ],
            "installment": [
                ["قسط", "أقساط"],
                ["installment", "instalment", "installments", "instalments", "payment", "payments"],
            ],
        },
    ),
    "legal": (
        "Legal",
        "Check which party holds each right or obligation, permission versus requirement, exceptions and deadlines.",
        {
            "contract": [["عقد", "عقود"], ["contract", "contracts", "agreement", "agreements"]],
            "court": [["محكمة", "محاكم"], ["court", "courts", "tribunal"]],
            "lawyer": [["محامي", "محامية", "محام"], ["lawyer", "attorney", "counsel", "solicitor"]],
            "appeal": [["استئناف"], ["appeal", "appeals", "appealed", "appellate"]],
            "clause": [
                ["بند", "بنود"],
                ["clause", "clauses", "provision", "provisions", "terms", "article", "section"],
            ],
            "compensation": [
                ["تعويض", "تعويضات"],
                ["compensation", "damages", "indemnity", "reimbursement"],
            ],
        },
    ),
    "ecommerce": (
        "E-commerce",
        "Check product variants, quantities, order status, delivery promises, refunds and return conditions.",
        {
            "order": [["طلب", "طلبات"], ["order", "orders", "request", "requests", "ordered"]],
            "shipping": [["شحن"], ["shipping", "delivery", "shipment", "shipped", "dispatch"]],
            "cart": [["سلة التسوق", "سلة المشتريات"], ["cart", "basket", "bag"]],
            "discount": [["خصم", "خصومات"], ["discount", "discounts", "off", "saving", "savings"]],
            "refund": [
                ["استرداد المبلغ", "استرجاع المبلغ"],
                ["refund", "refunded", "reimbursement", "money back"],
            ],
            "product": [["منتج", "منتجات"], ["product", "products", "item", "items", "goods"]],
        },
    ),
    "hospitality": (
        "Hospitality",
        "Check stay dates, guest counts, room types, included meals, charges and cancellation terms.",
        {
            "hotel": [["فندق", "فنادق"], ["hotel", "hotels", "resort"]],
            "booking": [
                ["حجز", "حجوزات"],
                ["booking", "bookings", "reservation", "reservations", "booked", "reserved", "book"],
            ],
            "room": [["غرفة", "غرف"], ["room", "rooms", "suite", "suites"]],
            "breakfast": [["فطور", "إفطار", "افطار"], ["breakfast"]],
            "check_in": [
                ["تسجيل الدخول", "تسجيل الوصول"],
                ["check-in", "check in", "arrival", "checked in"],
            ],
            "cancellation": [["إلغاء", "الغاء"], ["cancel", "cancellation", "cancelled", "canceled"]],
        },
    ),
    "government": (
        "Government",
        "Check issuing authorities, eligibility, document requirements, approval status and expiry dates.",
        {
            "passport": [["جواز السفر", "جواز سفر"], ["passport", "passports"]],
            "permit": [["تصريح", "تصاريح"], ["permit", "permits", "authorization", "permission"]],
            "visa": [["تأشيرة", "تأشيرات"], ["visa", "visas"]],
            "renewal": [["تجديد"], ["renewal", "renew", "renewed", "renewing"]],
            "national_id": [
                ["هوية وطنية", "هوية الوطنية"],
                ["national id", "national identity", "identity card"],
            ],
            "license": [["رخصة", "ترخيص"], ["license", "licence", "licensing", "permit"]],
        },
    ),
    "custom": (
        "Custom glossary",
        "Check consistent translation of specialized terms, abbreviations and names in context.",
        {},
    ),
}


def catalog(healthcare: Glossary) -> dict:
    return {
        key: dict(label=label, focus=focus, glossary=healthcare if key == "healthcare" else terms)
        for key, (label, focus, terms) in PROFILES.items()
    }


def select_domain(domains: dict, domain: str, custom: str | None, checks: tuple[str, ...]):
    if domain not in domains:
        raise InvalidDataset("Select a supported evaluation domain.")
    if domain != "custom" and custom is not None:
        raise InvalidDataset("Select Custom glossary to supply your own terms.")
    profile = domains[domain]
    glossary = profile["glossary"]
    if domain == "custom":
        if "terminology" not in checks:
            raise InvalidDataset("Enable Terminology to use a custom glossary.")
        glossary = parse_terms(custom)
    return dict(id=domain, label=profile["label"], focus=profile["focus"]), glossary


def parse_terms(raw: str | None) -> Glossary:
    try:
        terms = json.loads(raw or "")
    except (ValueError, RecursionError) as exc:
        raise InvalidDataset("Supply a JSON list of Arabic and English terms.") from exc
    if not isinstance(terms, list) or not 1 <= len(terms) <= MAX_TERMS:
        raise InvalidDataset(f"Supply 1–{MAX_TERMS} glossary entries.")
    result = {}
    seen = set()
    for i, item in enumerate(terms, 1):
        if (
            not isinstance(item, dict)
            or item.keys() != {"ar", "en"}
            or not all(
                isinstance(value, str) and value.isprintable() and len(value) <= MAX_LENGTH
                for value in item.values()
            )
        ):
            raise InvalidDataset(f"Entry {i} needs ar and en text up to {MAX_LENGTH} characters each.")
        ar = item["ar"].strip()
        en = [v.strip() for v in item["en"].split("|")]
        if not re.search("[ء-ي]", ar) or not all(re.search("[a-zA-Z]", v) for v in en):
            raise InvalidDataset(f"Check Arabic and English wording in entry {i}.")
        if ar in seen:
            raise InvalidDataset(
                f"Repeated Arabic term in entry {i}. Separate English alternatives with |."
            )
        seen.add(ar)
        result[f"term_{i:03}"] = [[ar], en]
    return result
