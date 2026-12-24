"""Language metadata, directionality, and Bangla formatting helpers."""

from __future__ import annotations

from datetime import date

RTL_LANGS = {"ar", "ur", "fa", "he", "ps", "sd"}

LANG_META: dict[str, dict[str, str]] = {
    "bn": {"name_bn": "বাংলা", "name_en": "Bangla", "dir": "ltr", "script": "bangla"},
    "ar": {"name_bn": "আরবি", "name_en": "Arabic", "dir": "rtl", "script": "arabic"},
    "ur": {"name_bn": "উর্দু", "name_en": "Urdu", "dir": "rtl", "script": "urdu"},
    "fa": {"name_bn": "ফারসি", "name_en": "Farsi", "dir": "rtl", "script": "farsi"},
    "en": {"name_bn": "ইংরেজি", "name_en": "English", "dir": "ltr", "script": "latin"},
    "fr": {"name_bn": "ফরাসি", "name_en": "French", "dir": "ltr", "script": "latin"},
    "de": {"name_bn": "জার্মান", "name_en": "German", "dir": "ltr", "script": "latin"},
    "es": {"name_bn": "স্প্যানিশ", "name_en": "Spanish", "dir": "ltr", "script": "latin"},
    "tr": {"name_bn": "তুর্কি", "name_en": "Turkish", "dir": "ltr", "script": "latin"},
    "ru": {"name_bn": "রুশ", "name_en": "Russian", "dir": "ltr", "script": "latin"},
    "he": {"name_bn": "হিব্রু", "name_en": "Hebrew", "dir": "rtl", "script": "rtl"},
}

SOURCE_TYPE_BN: dict[str, str] = {
    "turath": "তুরাস",
    "epub": "ই-বুক",
    "pdf": "পিডিএফ",
    "scan": "স্ক্যানড পিডিএফ",
    "text": "টেক্সট",
}

STYLE_CHOICES = ("islamic", "literary", "academic", "general")

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
AR_TO_ASCII = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def lang_info(code: str) -> dict[str, str]:
    c = (code or "ar").strip().lower()
    if c in LANG_META:
        return {"code": c, **LANG_META[c]}
    direction = "rtl" if c in RTL_LANGS else "ltr"
    return {
        "code": c,
        "name_bn": c.upper(),
        "name_en": c.upper(),
        "dir": direction,
        "script": "rtl" if direction == "rtl" else "latin",
    }


def bn_num(value: int | str) -> str:
    return str(value).translate(AR_TO_ASCII).translate(BN_DIGITS)


def today_iso() -> str:
    return date.today().isoformat()
