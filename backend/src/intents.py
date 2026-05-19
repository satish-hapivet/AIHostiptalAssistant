"""Rule-based intent router — queries nims_hospital_db via repository.

No hospital master data is hardcoded here. All department, doctor, ward,
and hospital_info data comes exclusively from PostgreSQL.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import repository

SUPPORTED = ("en", "te", "hi", "ta")

_ASCII_RE = re.compile(r"^[a-z0-9 .'\-]+$")

# ---------------------------------------------------------------------------
# Emergency keywords — inline only (safety-critical; must never depend on DB)
# ---------------------------------------------------------------------------

EMERGENCY_KEYWORDS = [
    # English
    "emergency", "chest pain", "heart attack", "bleeding", "unconscious",
    "fainted", "fainting", "not breathing", "stroke", "seizure", "accident",
    "help me", "dying",
    # Telugu
    "ఎమర్జెన్సీ", "అత్యవసర", "ఛాతీ నొప్పి", "గుండెపోటు", "రక్తస్రావం",
    "స్పృహ తప్పి", "ఊపిరి", "సహాయం",
    # Hindi
    "आपातकाल", "आपातकालीन", "इमरजेंसी", "बेहोश", "खून",
    "सीने में दर्द", "दिल का दौरा", "साँस", "मदद",
    # Tamil
    "அவசரம்", "மார்பு வலி", "மயக்கம்", "ரத்தப்போக்கு", "உதவி",
]

# ---------------------------------------------------------------------------
# Multilingual UI strings — presentation layer only, not hospital data
# ---------------------------------------------------------------------------

_FOLLOW_UP = {
    "en": [
        {"id": "repeat", "label": "Repeat",           "icon": "🔁"},
        {"id": "qr",     "label": "Send to my phone", "icon": "📱"},
        {"id": "more",   "label": "Anything else?",   "icon": "💬"},
        {"id": "done",   "label": "Done",             "icon": "✅"},
    ],
    "te": [
        {"id": "repeat", "label": "మళ్ళీ చెప్పండి",    "icon": "🔁"},
        {"id": "qr",     "label": "నా ఫోన్‌కి పంపండి", "icon": "📱"},
        {"id": "more",   "label": "ఇంకేమైనా?",         "icon": "💬"},
        {"id": "done",   "label": "అయిపోయింది",        "icon": "✅"},
    ],
    "hi": [
        {"id": "repeat", "label": "दोहराएँ",            "icon": "🔁"},
        {"id": "qr",     "label": "मेरे फ़ोन पर भेजें", "icon": "📱"},
        {"id": "more",   "label": "और कुछ?",            "icon": "💬"},
        {"id": "done",   "label": "हो गया",             "icon": "✅"},
    ],
    "ta": [
        {"id": "repeat", "label": "மீண்டும் சொல்லுங்கள்",     "icon": "🔁"},
        {"id": "qr",     "label": "என் தொலைபேசிக்கு அனுப்பு", "icon": "📱"},
        {"id": "more",   "label": "வேறு ஏதாவது?",              "icon": "💬"},
        {"id": "done",   "label": "முடிந்தது",                 "icon": "✅"},
    ],
}

_EMERGENCY_OPTIONS = {
    "en": [
        {"id": "wheelchair_yes", "label": "Yes, wheelchair",       "icon": "♿"},
        {"id": "wheelchair_no",  "label": "No, I can walk",        "icon": "🚶"},
        {"id": "call_staff",     "label": "Call staff",            "icon": "🙋"},
    ],
    "te": [
        {"id": "wheelchair_yes", "label": "అవును, వీల్‌చైర్",      "icon": "♿"},
        {"id": "wheelchair_no",  "label": "లేదు, నేను నడవగలను",    "icon": "🚶"},
        {"id": "call_staff",     "label": "సిబ్బందిని పిలవండి",    "icon": "🙋"},
    ],
    "hi": [
        {"id": "wheelchair_yes", "label": "हाँ, व्हीलचेयर",        "icon": "♿"},
        {"id": "wheelchair_no",  "label": "नहीं, मैं चल सकता हूँ", "icon": "🚶"},
        {"id": "call_staff",     "label": "स्टाफ़ बुलाएँ",          "icon": "🙋"},
    ],
    "ta": [
        {"id": "wheelchair_yes", "label": "ஆம், சக்கர நாற்காலி",      "icon": "♿"},
        {"id": "wheelchair_no",  "label": "வேண்டாம், நடக்க முடியும்", "icon": "🚶"},
        {"id": "call_staff",     "label": "ஊழியரை அழை",              "icon": "🙋"},
    ],
}

_GREETING_REPLY = {
    "en": "Hello! How can I help you today? You can speak, or tap any option below.",
    "te": "నమస్కారం! నేను మీకు ఎలా సహాయం చేయగలను? మీరు మాట్లాడవచ్చు లేదా క్రింద ఏదైనా ఎంపికను నొక్కవచ్చు.",
    "hi": "नमस्ते! मैं आपकी कैसे मदद कर सकता हूँ? आप बोल सकते हैं या नीचे कोई विकल्प चुनें।",
    "ta": "வணக்கம்! நான் உங்களுக்கு எப்படி உதவ முடியும்? பேசலாம் அல்லது கீழுள்ள விருப்பங்களை தொடலாம்.",
}

_FALLBACK_REPLY = {
    "en": "I didn't catch that. Try saying a department name, 'find a doctor', 'Emergency', or 'visiting hours'.",
    "te": "అర్థం కాలేదు. విభాగం పేరు, 'డాక్టర్ కనుగొనండి', 'ఎమర్జెన్సీ', లేదా 'సందర్శన సమయాలు' అని ప్రయత్నించండి.",
    "hi": "समझ नहीं पाया। विभाग का नाम, 'डॉक्टर ढूँढें', 'आपातकाल', या 'मिलने का समय' जैसा कहें।",
    "ta": "புரியவில்லை. பிரிவு பெயர், 'மருத்துவர் தேடு', 'அவசரம்' அல்லது 'சந்திப்பு நேரம்' என்று சொல்லுங்கள்.",
}

_GREETINGS = {
    "hello", "hi", "hey",
    "namaste", "नमस्ते", "नमस्कार", "हेलो",
    "నమస్కారం", "హలో",
    "வணக்கம்",
}

_VISITING_KEYS = {
    "visiting hours", "visit", "visiting",
    "मिलने का समय", "मिलने",
    "సందర్శన సమయం", "సందర్శన",
    "சந்திப்பு நேரம்", "சந்திப்பு",
}

_DOCTOR_TRIGGER_KEYS = (
    "doctor", "dr", "see a", "specialist",
    "డాక్టర్", "డా.", "डॉक्टर", "மருத்துவர்",
)

# Appointment queries: list, view, or book appointments
_APPOINTMENT_KEYWORDS = (
    "appointment", "appointments", "booking", "book a slot", "schedule visit",
    "book an appointment", "book appointment",
    "अपॉइंटमेंट", "बुकिंग", "अपॉइन्टमेन्ट", "बुक करें", "बुक करना",
    "అపాయింట్‌మెంట్", "బుకింగ్", "బుక్ చేయాలి", "బుక్ చేయండి", "అపాయింట్మెంట్",
    "சந்திப்பு", "முன்பதிவு", "அப்பாயின்ட்மென்ட்", "புக் செய்",
)

# Nurse queries
_NURSE_KEYWORDS = (
    "nurse", "nurses", "nursing staff", "nursing",
    "day shift", "night shift", "shift nurse",
    "నర్స్", "నర్సులు", "నర్సింగ్",
    "नर्स", "नर्सें", "नर्सिंग",
    "செவிலியர்", "செவிலி",
)

# Patient / appointment search queries
_PATIENT_KEYWORDS = (
    "patient", "patients", "show patient", "find patient", "search patient",
    "patient record", "patient info", "patient details",
    "రోగి", "పేషెంట్",
    "मरीज", "रोगी", "पेशेंट",
    "நோயாளி",
)

# Ward / bed availability queries
_WARD_KEYWORDS = (
    "ward", "wards", "bed", "beds", "icu", "admit", "admission",
    "inpatient", "available beds", "available bed",
    "वार्ड", "बेड", "आईसीयू", "भर्ती",
    "వార్డ్", "బెడ్", "ఐసీయూ", "చేరిక",
    "வார்டு", "படுக்கை", "தீவிர சிகிச்சை", "சேர்க்கை",
)

_CATEGORY_INTRO = {
    "opd": {
        "en": "OPD — Outpatient Department",
        "te": "ఓపీడీ — ఔట్‌పేషెంట్ విభాగం",
        "hi": "ओपीडी — बाह्यरोगी विभाग",
        "ta": "ஓபிடி — வெளிநோயாளர் பிரிவு",
    },
    "pharmacy": {
        "en": "Pharmacy",
        "te": "ఫార్మసీ",
        "hi": "फ़ार्मेसी",
        "ta": "மருந்தகம்",
    },
    "emergency": {
        "en": "Emergency",
        "te": "ఎమర్జెన్సీ",
        "hi": "आपातकाल",
        "ta": "அவசர சிகிச்சை",
    },
    "visiting": {
        "en": "Visiting Hours",
        "te": "సందర్శన సమయాలు",
        "hi": "मिलने का समय",
        "ta": "சந்திப்பு நேரம்",
    },
    "facilities": {
        "en": "Hospital Facilities",
        "te": "హాస్పిటల్ సౌకర్యాలు",
        "hi": "अस्पताल की सुविधाएँ",
        "ta": "மருத்துவமனை வசதிகள்",
    },
    "general": {
        "en": "Hospital Information",
        "te": "హాస్పిటల్ సమాచారం",
        "hi": "अस्पताल की जानकारी",
        "ta": "மருத்துவமனை தகவல்",
    },
}


def _clean_info_key(info_key: str, category: str) -> str:
    """Strip category prefix, title-case; short all-alpha tokens → UPPERCASE (e.g. ATM, ICU)."""
    k = info_key
    prefix = category + "_"
    if k.startswith(prefix):
        k = k[len(prefix):]
    words = k.replace("_", " ").split()
    return " ".join(w.upper() if (len(w) <= 3 and w.isalpha()) else w.title() for w in words)


# keyword → hospital_info category
# Multilingual: covers en / hi / te / ta synonyms for every info_key in the DB.
_INFO_KEYWORDS: dict[str, str] = {
    # --- general ---
    "address": "general", "location of hospital": "general", "where is the hospital": "general",
    "पता": "general", "अस्पताल का पता": "general",
    "చిరునామా": "general", "హాస్పిటల్ చిరునామా": "general",
    "முகவரி": "general", "மருத்துவமனை முகவரி": "general",

    "phone": "general", "phone number": "general", "contact": "general", "contact number": "general",
    "फ़ोन": "general", "फोन नंबर": "general", "संपर्क": "general",
    "ఫోన్": "general", "ఫోన్ నంబర్": "general", "సంప్రదించండి": "general",
    "தொலைபேசி": "general", "தொலைபேசி எண்": "general", "தொடர்பு": "general",

    "hospital name": "general", "name of hospital": "general",
    "अस्पताल का नाम": "general",
    "హాస్పిటల్ పేరు": "general",
    "மருத்துவமனை பெயர்": "general",

    "website": "general", "site": "general",
    "वेबसाइट": "general", "वेबसाईट": "general",
    "వెబ్‌సైట్": "general",
    "இணையதளம்": "general",

    "email": "general", "mail": "general",
    "ईमेल": "general",
    "ఇమెయిల్": "general",
    "மின்னஞ்சல்": "general",

    "established": "general", "founded": "general", "since": "general",
    "accreditation": "general", "certified": "general",
    "tagline": "general", "motto": "general",
    "about": "general", "info": "general", "information": "general",

    # --- opd ---
    "opd": "opd", "outpatient": "opd", "registration": "opd", "opd hours": "opd",
    "ओपीडी": "opd", "बाह्यरोगी": "opd",
    "ఓపీడీ": "opd", "ఔట్‌పేషెంట్": "opd",
    "ஓபிடி": "opd", "வெளிநோயாளர்": "opd",

    # --- emergency / ambulance ---
    "ambulance": "emergency", "emergency phone": "emergency", "emergency contact": "emergency",
    "एम्बुलेंस": "emergency", "आपात फोन": "emergency",
    "అంబులెన్స్": "emergency", "ఎమర్జెన్సీ ఫోన్": "emergency",
    "ஆம்புலன்ஸ்": "emergency", "அவசர தொலைபேசி": "emergency",

    # --- pharmacy ---
    "pharmacy": "pharmacy", "medicine": "pharmacy", "drug": "pharmacy", "medical store": "pharmacy",
    "फार्मेसी": "pharmacy", "दवा": "pharmacy", "दवाई": "pharmacy",
    "ఫార్మసీ": "pharmacy", "మందులు": "pharmacy",
    "மருந்தகம்": "pharmacy", "மருந்து": "pharmacy",

    # --- facilities: parking, atm, cafeteria, blood bank, lab, billing ---
    "parking": "facilities", "park": "facilities",
    "पार्किंग": "facilities",
    "పార్కింగ్": "facilities",
    "வாகனம் நிறுத்துமிடம்": "facilities", "பார்க்கிங்": "facilities",

    "cafeteria": "facilities", "food": "facilities", "eat": "facilities", "canteen": "facilities", "cafe": "facilities", "restaurant": "facilities",
    "कैफ़े": "facilities", "खाना": "facilities", "कैंटीन": "facilities",
    "కేఫ్": "facilities", "ఆహారం": "facilities", "క్యాంటీన్": "facilities",
    "கஃபே": "facilities", "உணவு": "facilities", "உணவகம்": "facilities",

    "atm": "facilities", "cash": "facilities", "money": "facilities",
    "एटीएम": "facilities", "नकद": "facilities", "पैसे": "facilities",
    "డబ్బు": "facilities",
    "பணம்": "facilities",

    "blood bank": "facilities", "blood": "facilities",
    "रक्त बैंक": "facilities", "खून": "facilities",
    "రక్త నిధి": "facilities", "రక్తం": "facilities",
    "ரத்த வங்கி": "facilities", "ரத்தம்": "facilities",

    "laboratory": "facilities", "lab": "facilities", "diagnostics": "facilities", "test": "facilities", "xray": "facilities", "x-ray": "facilities", "scan": "facilities",
    "लैब": "facilities", "जांच": "facilities", "एक्स-रे": "facilities",
    "ల్యాబ్": "facilities", "పరీక్ష": "facilities",
    "ஆய்வகம்": "facilities", "பரிசோதனை": "facilities",

    "billing": "facilities", "insurance": "facilities", "payment": "facilities", "bill": "facilities", "cashier": "facilities",
    "बिलिंग": "facilities", "बीमा": "facilities", "भुगतान": "facilities",
    "బిల్లింగ్": "facilities", "బీమా": "facilities", "చెల్లింపు": "facilities",
    "கட்டணம்": "facilities", "காப்பீடு": "facilities", "பணம் செலுத்துதல்": "facilities",
}


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

def _normalise(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text or "")
    return " ".join(nfkc.lower().split())


def _contains_keyword(haystack: str, needle: str) -> bool:
    n = _normalise(needle)
    if not n:
        return False
    if _ASCII_RE.fullmatch(n):
        return re.search(r"\b" + re.escape(n) + r"\b", haystack) is not None
    return n in haystack


# ---------------------------------------------------------------------------
# Response builders — all data fetched from PostgreSQL
# ---------------------------------------------------------------------------

def _fallback_response(lang: str) -> dict[str, Any]:
    return {
        "reply": _FALLBACK_REPLY.get(lang, _FALLBACK_REPLY["en"]),
        "intent": "fallback",
        "options": [],
        "map_target": None,
        "alert": False,
        "data": None,
    }


def _greeting_response(lang: str) -> dict[str, Any]:
    return {
        "reply": _GREETING_REPLY.get(lang, _GREETING_REPLY["en"]),
        "intent": "greeting",
        "options": [],
        "map_target": None,
        "alert": False,
        "data": None,
    }


def _emergency_response(lang: str) -> dict[str, Any]:
    location = ""
    phone = ""
    try:
        rows = repository.get_hospital_info("emergency")
        info = {r["info_key"]: r["info_value"] for r in rows}
        location = info.get("emergency_location", "")
        phone = info.get("emergency_phone", "")
    except Exception:
        pass
    loc_part = f" at {location}" if location else ""
    phone_suffix = f" Phone: {phone}." if phone else ""
    msgs = {
        "en": f"I've alerted staff. Emergency department{loc_part}. Do you need a wheelchair?{phone_suffix}",
        "te": f"నేను సిబ్బందికి తెలియజేశాను. ఎమర్జెన్సీ విభాగం{(' ' + location) if location else ''}లో ఉంది. మీకు వీల్‌చైర్ అవసరమా?",
        "hi": f"मैंने स्टाफ़ को सूचित कर दिया है। आपातकालीन विभाग{(' ' + location) if location else ''} में है। क्या आपको व्हीलचेयर चाहिए?",
        "ta": f"ஊழியர்களுக்கு தெரிவித்துள்ளேன். அவசர சிகிச்சை பிரிவு{(' ' + location) if location else ''} இல் உள்ளது. சக்கர நாற்காலி தேவையா?",
    }
    return {
        "reply": msgs.get(lang, msgs["en"]),
        "intent": "emergency",
        "options": _EMERGENCY_OPTIONS.get(lang, _EMERGENCY_OPTIONS["en"]),
        "map_target": "emergency",
        "alert": True,
        "data": None,
    }


def _visiting_hours_response(lang: str) -> dict[str, Any]:
    reply = _FALLBACK_REPLY.get(lang, _FALLBACK_REPLY["en"])
    try:
        rows = repository.get_hospital_info("visiting")
        info = {r["info_key"]: r["info_value"] for r in rows}
        # Match by key content — resilient to exact naming differences in DB
        gen = next((v for k, v in info.items() if "icu" not in k), "")
        icu = next((v for k, v in info.items() if "icu" in k), "")
        parts = [f"Visiting hours: {gen}" if gen else "", f"ICU: {icu}" if icu else ""]
        en_reply = ". ".join(p for p in parts if p) + "."
        msgs = {
            "en": en_reply,
            "te": f"సందర్శన సమయాలు: {gen}. ICU: {icu}.",
            "hi": f"मिलने का समय: {gen}. ICU: {icu}।",
            "ta": f"சந்திப்பு நேரம்: {gen}. ICU: {icu}.",
        }
        reply = msgs.get(lang, msgs["en"])
    except Exception:
        pass
    return {
        "reply": reply,
        "intent": "visiting_hours",
        "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
        "map_target": "wards",
        "alert": False,
        "data": None,
    }


def _department_response(dept: dict, lang: str) -> dict[str, Any]:
    floor_str = "Ground" if dept["floor"] == 0 else str(dept["floor"])
    msgs = {
        "en": f"{dept['name']} — Floor {floor_str}, Room {dept['room_no']}. Extension: {dept['phone_ext']}.",
        "te": f"{dept['name']} — {floor_str}వ అంతస్తు, రూమ్ {dept['room_no']}.",
        "hi": f"{dept['name']} — {floor_str}वीं मंजिल, कमरा {dept['room_no']}।",
        "ta": f"{dept['name']} — {floor_str}வது தளம், அறை {dept['room_no']}.",
    }
    map_target = dept["name"].lower().replace(" ", "_")
    return {
        "reply": msgs.get(lang, msgs["en"]),
        "intent": f"navigate.{map_target}",
        "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
        "map_target": map_target,
        "alert": False,
        "data": {"department_id": dept["department_id"], "floor": dept["floor"], "room_no": dept["room_no"]},
    }


def _doctor_response(doctors: list[dict], lang: str) -> dict[str, Any]:
    if not doctors:
        msgs = {
            "en": "No available doctors found for that specialty today. Please visit the OPD counter.",
            "te": "ఈ రోజు ఆ స్పెషాలిటీలో వైద్యులు అందుబాటులో లేరు. OPD కౌంటర్‌ని సందర్శించండి.",
            "hi": "आज उस विशेषज्ञता में डॉक्टर नहीं मिले। OPD काउंटर पर जाएँ।",
            "ta": "இன்று அந்த நிபுணத்துவத்தில் மருத்துவர் இல்லை. OPD கவுண்டரை தொடர்பு கொள்ளவும்.",
        }
        return {"reply": msgs.get(lang, msgs["en"]), "intent": "find_doctor", "options": [], "map_target": "opd", "alert": False, "data": None}

    options = [
        {"id": str(d["doctor_id"]), "label": f"{d['name']} — {d['availability']}", "icon": "👨‍⚕️", "kind": "doctor"}
        for d in doctors[:4]
    ]

    if len(doctors) == 1:
        d = doctors[0]
        time_info = f", available {d['available_days']} {d['available_time']}" if d.get("available_days") else ""
        msgs = {
            "en": f"{d['name']} ({d['specialization']}) is in Room {d['room_no']}, Floor {d['floor']}{time_info}.",
            "te": f"{d['name']} ({d['specialization']}) {d['floor']}వ అంతస్తులో రూమ్ {d['room_no']}లో ఉన్నారు.",
            "hi": f"{d['name']} ({d['specialization']}) {d['floor']}वीं मंजिल के कमरा {d['room_no']} में हैं।",
            "ta": f"{d['name']} ({d['specialization']}) {d['floor']}வது தளத்தில் அறை {d['room_no']} இல் உள்ளார்.",
        }
        return {
            "reply": msgs.get(lang, msgs["en"]),
            "intent": "find_doctor",
            "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
            "map_target": "opd",
            "alert": False,
            "data": {"doctor_id": d["doctor_id"]},
        }

    msgs = {
        "en": "Here are the available doctors. Please select one.",
        "te": "ఇక్కడ అందుబాటులో ఉన్న వైద్యులు ఉన్నారు. దయచేసి ఒకరిని ఎంచుకోండి.",
        "hi": "यहाँ उपलब్ध डॉक्टर हैं। कृपया एक चुनें।",
        "ta": "கிடைக்கும் மருத்துவர்கள் இங்கே உள்ளனர். ஒருவரை தேர்ந்தெடுக்கவும்.",
    }
    return {
        "reply": msgs.get(lang, msgs["en"]),
        "intent": "find_doctor",
        "options": options,
        "map_target": "opd",
        "alert": False,
        "data": {"doctors": [{"doctor_id": d["doctor_id"], "name": d["name"], "specialization": d["specialization"], "room_no": d["room_no"]} for d in doctors]},
    }


def _hospital_info_card(category: str, map_target: str | None, intent: str, lang: str) -> dict[str, Any]:
    try:
        rows = repository.get_hospital_info(category)
        if rows:
            data_map = {r["info_key"]: r["info_value"] for r in rows}
            intro = _CATEGORY_INTRO.get(category, {}).get(lang, "")
            parts = [
                f"{_clean_info_key(r['info_key'], category)}: {r['info_value']}"
                for r in rows
            ]
            body = ". ".join(parts)
            summary = f"{intro} — {body}" if intro else body
            return {
                "reply": summary,
                "intent": intent,
                "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
                "map_target": map_target,
                "alert": False,
                "data": data_map,
            }
    except Exception:
        pass
    return _fallback_response(lang)


def _wards_card_response(lang: str) -> dict[str, Any]:
    try:
        wards = repository.get_wards()
        if wards:
            total_avail = sum(w["available_beds"] for w in wards)
            parts = [f"{w['name']}: {w['available_beds']}/{w['total_beds']}" for w in wards]
            msgs = {
                "en": f"Bed availability — {', '.join(parts)}. Total available: {total_avail}.",
                "te": f"బెడ్ అందుబాటు — {', '.join(parts)}. మొత్తం: {total_avail}.",
                "hi": f"बेड उपलब्धता — {', '.join(parts)}. कुल उपलब्ध: {total_avail}।",
                "ta": f"படுக்கை கிடைக்கும் தன்மை — {', '.join(parts)}. மொத்தம்: {total_avail}.",
            }
            return {
                "reply": msgs.get(lang, msgs["en"]),
                "intent": "ward_info",
                "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
                "map_target": "wards",
                "alert": False,
                "data": {"wards": wards, "total_available": total_avail},
            }
    except Exception:
        pass
    return _fallback_response(lang)


def _appointments_response(lang: str) -> dict[str, Any]:
    """List today's & upcoming appointments from DB. If none, explain how to book."""
    try:
        rows = repository.get_appointments()
    except Exception:
        rows = []

    if not rows:
        msgs = {
            "en": "There are no scheduled appointments right now. To book one, tap 'Find a doctor', choose a specialist, and we'll set up a time.",
            "te": "ప్రస్తుతం షెడ్యూల్ చేసిన అపాయింట్‌మెంట్‌లు లేవు. బుక్ చేయడానికి 'డాక్టర్‌ను కనుగొనండి' నొక్కండి.",
            "hi": "अभी कोई अपॉइंटमेंट निर्धारित नहीं है। बुक करने के लिए 'डॉक्टर ढूँढें' दबाएँ।",
            "ta": "தற்போது திட்டமிடப்பட்ட சந்திப்புகள் இல்லை. முன்பதிவு செய்ய 'மருத்துவரை தேடு' என்பதை அழுத்தவும்.",
        }
        return {
            "reply": msgs.get(lang, msgs["en"]),
            "intent": "appointments",
            "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
            "map_target": "opd",
            "alert": False,
            "data": {"appointments": []},
        }

    # Show up to 5 most recent / upcoming
    preview = rows[:5]
    parts = [
        f"{a['patient_name']} with {a['doctor_name']} on {a['appointment_date']} at {a['appointment_time']} ({a['status']})"
        for a in preview
    ]
    body = "; ".join(parts)
    more = f" (+{len(rows) - len(preview)} more)" if len(rows) > len(preview) else ""
    msgs = {
        "en": f"Here are the appointments: {body}{more}.",
        "te": f"అపాయింట్‌మెంట్‌లు: {body}{more}.",
        "hi": f"अपॉइंटमेंट: {body}{more}।",
        "ta": f"சந்திப்புகள்: {body}{more}.",
    }
    return {
        "reply": msgs.get(lang, msgs["en"]),
        "intent": "appointments",
        "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
        "map_target": "opd",
        "alert": False,
        "data": {"appointments": rows},
    }


def _nurse_response(text: str, lang: str) -> dict[str, Any]:
    """Return nurse list filtered by name/shift extracted from the query."""
    norm = _normalise(text)

    # Detect shift filter
    shift: str | None = None
    if "day" in norm or "day shift" in norm:
        shift = "Day"
    elif "night" in norm or "night shift" in norm:
        shift = "Night"

    # Extract a possible nurse name (words that aren't stop words or trigger words)
    stop_words = {
        "show", "me", "the", "find", "search", "nurse", "nurses", "nursing",
        "staff", "shift", "day", "night", "in", "hospital", "ward", "of",
        "నర్స్", "నర్సులు", "నర్సింగ్",
        "नर्स", "नर्सें", "नर्सिंग",
        "செவிலியர்", "செவிலி",
    }
    tokens = [t for t in norm.split() if t not in stop_words and len(t) > 2]
    name_query = " ".join(tokens).strip() or None

    try:
        nurses = repository.get_nurses(nurse_name=name_query, shift=shift)
    except Exception:
        nurses = []

    if not nurses:
        if name_query:
            msgs = {
                "en": f"No nurse found matching '{name_query}'. Please check the name or visit the ward counter.",
                "te": f"'{name_query}' పేరుతో నర్స్ కనుగొనబడలేదు. వార్డ్ కౌంటర్‌ని సందర్శించండి.",
                "hi": f"'{name_query}' नाम की नर्स नहीं मिली। वार्ड काउंटर पर जाएँ।",
                "ta": f"'{name_query}' பெயரில் செவிலியர் இல்லை. வார்டு கவுண்டரை தொடர்பு கொள்ளவும்.",
            }
        else:
            msgs = {
                "en": "No nursing staff records found in the database.",
                "te": "డేటాబేస్‌లో నర్సింగ్ స్టాఫ్ రికార్డులు కనుగొనబడలేదు.",
                "hi": "डेटाबेस में नर्सिंग स्टाफ के रिकॉर्ड नहीं मिले।",
                "ta": "தரவுத்தளத்தில் செவிலியர் பதிவுகள் இல்லை.",
            }
        return {
            "reply": msgs.get(lang, msgs["en"]),
            "intent": "nurse_search",
            "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
            "map_target": "wards",
            "alert": False,
            "data": {"nurses": []},
        }

    parts = []
    for n in nurses[:6]:
        line = f"{n['name']} ({n['qualification']}) — {n['ward_name']}, {n['department_name']}, {n['shift']} shift"
        if n.get("phone_ext"):
            line += f", Ext {n['phone_ext']}"
        parts.append(line)
    more = f" (+{len(nurses) - len(parts)} more)" if len(nurses) > len(parts) else ""

    shift_label = f" ({shift} shift)" if shift else ""
    msgs = {
        "en": f"Nursing staff{shift_label}: {'; '.join(parts)}{more}.",
        "te": f"నర్సింగ్ సిబ్బంది{shift_label}: {'; '.join(parts)}{more}.",
        "hi": f"नर्सिंग स्टाफ{shift_label}: {'; '.join(parts)}{more}।",
        "ta": f"செவிலியர் பணியாளர்கள்{shift_label}: {'; '.join(parts)}{more}.",
    }
    return {
        "reply": msgs.get(lang, msgs["en"]),
        "intent": "nurse_search",
        "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
        "map_target": "wards",
        "alert": False,
        "data": {"nurses": nurses},
    }


def _patient_response(text: str, lang: str) -> dict[str, Any]:
    """Search appointments by patient name extracted from the query."""
    norm = _normalise(text)

    # Extract the patient name: words that follow "patient", "show", "find", etc.
    # Strip known trigger words to isolate the name.
    stop_words = {
        "show", "me", "the", "find", "search", "patient", "patients", "record",
        "records", "info", "information", "details", "in", "hospital", "of",
        "रोगी", "मरीज", "पेशेंट", "రోగి", "పేషెంట్", "நோயாளி",
    }
    tokens = [t for t in norm.split() if t not in stop_words and len(t) > 1]
    name_query = " ".join(tokens).strip() if tokens else ""

    try:
        rows = repository.get_appointments(patient_name=name_query if name_query else None)
    except Exception:
        rows = []

    if not rows:
        if name_query:
            msgs = {
                "en": f"No appointment records found for patient '{name_query}'. Please check the name and try again, or visit the OPD counter.",
                "te": f"'{name_query}' పేషెంట్ కోసం అపాయింట్‌మెంట్ రికార్డులు కేవలం కనుగొనబడలేదు. OPD కౌంటర్‌ని సందర్శించండి.",
                "hi": f"'{name_query}' मरीज के लिए कोई रिकॉर्ड नहीं मिला। OPD काउंटर पर जाएँ।",
                "ta": f"'{name_query}' நோயாளிக்கான பதிவுகள் இல்லை. OPD கவுண்டரை தொடர்பு கொள்ளவும்.",
            }
        else:
            msgs = {
                "en": "No appointment records found in the database.",
                "te": "డేటాబేస్‌లో అపాయింట్‌మెంట్ రికార్డులు కనుగొనబడలేదు.",
                "hi": "डेटाबेस में कोई अपॉइंटमेंट रिकॉर्ड नहीं मिला।",
                "ta": "தரவுத்தளத்தில் சந்திப்பு பதிவுகள் இல்லை.",
            }
        return {
            "reply": msgs.get(lang, msgs["en"]),
            "intent": "patient_search",
            "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
            "map_target": "opd",
            "alert": False,
            "data": {"appointments": [], "query": name_query},
        }

    # Build per-language reply with full patient + appointment details
    parts = []
    for a in rows[:5]:
        parts.append(
            f"{a['patient_name']} — {a['doctor_name']} ({a['doctor_specialization']})"
            f" on {a['appointment_date']} at {a['appointment_time']} [{a['status']}]"
        )
        if a.get("patient_phone"):
            parts[-1] += f", Phone: {a['patient_phone']}"
        if a.get("notes"):
            parts[-1] += f", Note: {a['notes']}"
    more = f" (+{len(rows) - len(parts)} more)" if len(rows) > len(parts) else ""

    msgs = {
        "en": f"Patient appointment records: {'; '.join(parts)}{more}.",
        "te": f"పేషెంట్ అపాయింట్‌మెంట్ వివరాలు: {'; '.join(parts)}{more}.",
        "hi": f"मरीज के अपॉइंटमेंट: {'; '.join(parts)}{more}।",
        "ta": f"நோயாளி சந்திப்பு விவரங்கள்: {'; '.join(parts)}{more}.",
    }
    return {
        "reply": msgs.get(lang, msgs["en"]),
        "intent": "patient_search",
        "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
        "map_target": "opd",
        "alert": False,
        "data": {"appointments": rows, "query": name_query},
    }


def _smart_info_search(text: str, lang: str) -> dict[str, Any] | None:
    """
    Last-chance fallback: scan EVERY hospital_info row and match by content keyword.
    Returns a response dict if any row matches the user's query, else None.
    """
    norm = _normalise(text)
    if not norm:
        return None
    try:
        all_rows = repository.get_hospital_info(None)
    except Exception:
        return None

    # Score each row by overlap between query tokens and info_key/info_value tokens
    query_tokens = {tok for tok in norm.split() if len(tok) >= 3}
    if not query_tokens:
        return None

    scored: list[tuple[int, dict]] = []
    for r in all_rows:
        key_tokens = set(_normalise(r["info_key"].replace("_", " ")).split())
        val_tokens = set(_normalise(r["info_value"]).split())
        score = len(query_tokens & key_tokens) * 3 + len(query_tokens & val_tokens)
        if score > 0:
            scored.append((score, r))

    if not scored:
        return None

    scored.sort(key=lambda x: -x[0])
    best = scored[:3]
    parts = [
        f"{_clean_info_key(r['info_key'], r['category'])}: {r['info_value']}"
        for _, r in best
    ]
    body = ". ".join(parts)

    msgs = {
        "en": body,
        "te": body,
        "hi": body,
        "ta": body,
    }
    return {
        "reply": msgs.get(lang, msgs["en"]),
        "intent": "hospital_info_search",
        "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
        "map_target": None,
        "alert": False,
        "data": {"matches": [r for _, r in best]},
    }


# ---------------------------------------------------------------------------
# DB-driven matching helpers
# ---------------------------------------------------------------------------

def _match_department(text: str) -> dict | None:
    """Find a department from DB whose name matches words in text."""
    norm = _normalise(text)
    try:
        depts = repository.get_departments()
    except Exception:
        return None
    # Exact full-name match first
    for dept in depts:
        if _normalise(dept["name"]) == norm:
            return dept
    # Word-level match — include 3-letter acronyms like ENT, ICU
    for dept in depts:
        dept_words = [w for w in _normalise(dept["name"]).split() if len(w) >= 3]
        if dept_words and any(_contains_keyword(norm, w) for w in dept_words):
            return dept
    return None


def _match_doctors(text: str) -> list[dict]:
    """Find doctors from DB by last name or specialization words in text."""
    norm = _normalise(text)
    try:
        all_docs = repository.get_doctors()
    except Exception:
        return []

    hits: list[dict] = []
    seen: set[int] = set()
    for d in all_docs:
        doc_id = d["doctor_id"]
        if doc_id in seen:
            continue
        last_name = d["name"].split()[-1].lower()
        if last_name and _contains_keyword(norm, last_name):
            seen.add(doc_id)
            hits.append(d)
            continue
        spec_words = [w for w in _normalise(d["specialization"]).split() if len(w) > 4]
        if any(_contains_keyword(norm, w) for w in spec_words):
            seen.add(doc_id)
            hits.append(d)
    return hits


# ---------------------------------------------------------------------------
# Public routing functions
# ---------------------------------------------------------------------------

_NAV_KEYWORDS = {
    "where is", "where are", "which floor", "which room", "how to get",
    "how to reach", "take me to", "directions to", "location of", "location",
    "room number", "how do i find", "show me the way",
    "कहाँ है", "किस मंज़िल", "कौन सा कमरा",
    "ఎక్కడ ఉంది", "ఏ అంతస్తు", "ఏ రూమ్",
    "எங்கே", "எந்த தளம்", "எந்த அறை",
}


# Non-English keyword → English info_key hint, used to filter the right row(s)
_KEY_HINTS: dict[str, str] = {
    # address
    "पता": "address", "अस्पताल का पता": "address",
    "చిరునామా": "address", "హాస్పిటల్ చిరునామా": "address",
    "முகவரி": "address", "மருத்துவமனை முகவரி": "address",
    "location of hospital": "address", "where is the hospital": "address",
    # phone
    "फ़ोन": "phone", "फोन नंबर": "phone", "संपर्क": "phone",
    "ఫోన్": "phone", "ఫోన్ నంబర్": "phone", "సంప్రదించండి": "phone",
    "தொலைபேசி": "phone", "தொலைபேசி எண்": "phone", "தொடர்பு": "phone",
    "phone number": "phone", "contact number": "phone", "contact": "phone",
    # name
    "अस्पताल का नाम": "name", "హాస్పిటల్ పేరు": "name", "மருத்துவமனை பெயர்": "name",
    "name of hospital": "name", "hospital name": "name",
    # website / email
    "वेबसाइट": "website", "वेबसाईट": "website", "వెబ్‌సైట్": "website", "இணையதளம்": "website",
    "ईमेल": "email", "ఇమెయిల్": "email", "மின்னஞ்சல்": "email",
    # ambulance
    "एम्बुलेंस": "ambulance", "అంబులెన్స్": "ambulance", "ஆம்புலன்ஸ்": "ambulance",
    "emergency phone": "emergency_phone", "emergency contact": "emergency_phone",
    "आपात फोन": "emergency_phone", "ఎమర్జెన్సీ ఫోన్": "emergency_phone", "அவசர தொலைபேசி": "emergency_phone",
    # pharmacy / parking / atm / cafe / blood / lab / billing
    "दवा": "pharmacy", "दवाई": "pharmacy", "మందులు": "pharmacy", "மருந்து": "pharmacy",
    "पार्किंग": "parking", "పార్కింగ్": "parking", "பார்க்கிங்": "parking",
    "एटीएम": "atm", "नकद": "atm", "డబ్బు": "atm", "பணம்": "atm", "cash": "atm",
    "कैफ़े": "cafeteria", "खाना": "cafeteria", "कैंटीन": "cafeteria",
    "కేఫ్": "cafeteria", "ఆహారం": "cafeteria", "క్యాంటీన్": "cafeteria",
    "கஃபே": "cafeteria", "உணவு": "cafeteria", "உணவகம்": "cafeteria",
    "canteen": "cafeteria", "cafe": "cafeteria", "restaurant": "cafeteria", "food": "cafeteria", "eat": "cafeteria",
    "रक्त बैंक": "blood_bank", "खून": "blood_bank",
    "రక్త నిధి": "blood_bank", "రక్తం": "blood_bank",
    "ரத்த வங்கி": "blood_bank", "ரத்தம்": "blood_bank",
    "blood": "blood_bank",
    "लैब": "lab", "जांच": "lab", "एक्स-रे": "lab",
    "ల్యాబ్": "lab", "పరీక్ష": "lab",
    "ஆய்வகம்": "lab", "பரிசோதனை": "lab",
    "laboratory": "lab", "diagnostics": "lab", "test": "lab", "xray": "lab", "x-ray": "lab", "scan": "lab",
    "बिलिंग": "billing", "बीमा": "billing", "भुगतान": "billing",
    "బిల్లింగ్": "billing", "బీమా": "billing", "చెల్లింపు": "billing",
    "கட்டணம்": "billing", "காப்பீடு": "billing", "பணம் செலுத்துதல்": "billing",
    "insurance": "billing", "payment": "billing", "bill": "billing", "cashier": "billing",
}


def _best_info_rows(rows: list[dict], kw: str) -> list[dict]:
    """Return rows that best match keyword kw; fall back to first 3 if none match."""
    hint = _KEY_HINTS.get(kw, kw)
    hint_key = hint.replace(" ", "_").lower()
    matched = [
        r for r in rows
        if hint_key in r["info_key"]
        or r["info_key"] in hint_key
        or hint in r["info_key"]
    ]
    return matched if matched else rows[:3]


def route(text: str, lang: str = "en") -> dict[str, Any]:
    if lang not in SUPPORTED:
        lang = "en"
    norm = _normalise(text)
    if not norm:
        return _fallback_response(lang)

    # 1. Safety-critical: emergency keywords always win
    if any(_contains_keyword(norm, kw) for kw in EMERGENCY_KEYWORDS):
        return _emergency_response(lang)

    # 2. Greetings
    if any(g == norm or norm.startswith(g + " ") for g in _GREETINGS):
        return _greeting_response(lang)

    # 3. Visiting hours
    if any(_contains_keyword(norm, k) for k in _VISITING_KEYS):
        return _visiting_hours_response(lang)

    # 4. Appointments — list / book queries
    if any(_contains_keyword(norm, k) for k in _APPOINTMENT_KEYWORDS):
        return _appointments_response(lang)

    # 4b. Nurse staff queries ("show nurses", "day shift nurses", "find nurse Meena")
    if any(_contains_keyword(norm, k) for k in _NURSE_KEYWORDS):
        return _nurse_response(norm, lang)

    # 4c. Patient record search ("show me patient Rajesh Kumar")
    if any(_contains_keyword(norm, k) for k in _PATIENT_KEYWORDS):
        return _patient_response(norm, lang)

    # 5. Wards / bed availability
    if any(_contains_keyword(norm, k) for k in _WARD_KEYWORDS):
        return _wards_card_response(lang)

    # 6. Navigation queries ("where is X") → departments FIRST before doctors
    is_nav = any(_contains_keyword(norm, kw) for kw in _NAV_KEYWORDS)
    if is_nav:
        dept = _match_department(norm)
        if dept is not None:
            return _department_response(dept, lang)

    # 7. Doctor lookup
    hits = _match_doctors(norm)
    if any(_contains_keyword(norm, k) for k in _DOCTOR_TRIGGER_KEYS) or hits:
        if hits:
            return _doctor_response(hits, lang)
        try:
            return _doctor_response(repository.get_doctors(), lang)
        except Exception:
            return _fallback_response(lang)

    # 8. Non-nav department match (e.g. "cardiology please")
    if not is_nav:
        dept = _match_department(norm)
        if dept is not None:
            return _department_response(dept, lang)

    # 9. Hospital info keywords — show only the rows matching the specific keyword
    #    Iterate longest keywords first so "blood bank" beats "blood".
    for kw in sorted(_INFO_KEYWORDS.keys(), key=len, reverse=True):
        if _contains_keyword(norm, kw):
            category = _INFO_KEYWORDS[kw]
            try:
                rows = repository.get_hospital_info(category)
                if rows:
                    display = _best_info_rows(rows, kw)
                    intro = _CATEGORY_INTRO.get(category, {}).get(lang, "")
                    parts = [
                        f"{_clean_info_key(r['info_key'], category)}: {r['info_value']}"
                        for r in display
                    ]
                    body = ". ".join(parts)
                    summary = f"{intro} — {body}" if intro else body
                    return {
                        "reply": summary,
                        "intent": "hospital_info",
                        "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
                        "map_target": None,
                        "alert": False,
                        "data": {"category": category},
                    }
            except Exception:
                pass
            break

    # 10. Last-chance smart search across ALL hospital_info rows
    smart = _smart_info_search(norm, lang)
    if smart is not None:
        return smart

    return _fallback_response(lang)


def card_action(card_id: str, lang: str) -> dict[str, Any]:
    if lang not in SUPPORTED:
        lang = "en"

    # Home-screen cards — all data from PostgreSQL
    if card_id == "emergency":
        return _emergency_response(lang)
    if card_id in ("visiting_hours", "visiting"):
        return _visiting_hours_response(lang)
    if card_id == "doctor":
        try:
            return _doctor_response(repository.get_doctors(), lang)
        except Exception:
            return _fallback_response(lang)
    if card_id in ("appointment", "appointments", "booking"):
        return _appointments_response(lang)
    if card_id in ("address", "phone", "contact", "name", "hospital_info", "general"):
        return _hospital_info_card("general", None, "hospital_info", lang)
    if card_id == "opd":
        return _hospital_info_card("opd", "opd", "opd_info", lang)
    if card_id in ("pharmacy", "medicine"):
        return _hospital_info_card("pharmacy", "pharmacy", "pharmacy_info", lang)
    if card_id in ("lab", "diagnostics", "laboratory"):
        try:
            rows = repository.get_hospital_info("facilities")
            lab_rows = [r for r in rows if "lab" in r["info_key"]]
            if lab_rows:
                _intros = {"en": "Lab & Diagnostics", "te": "ల్యాబ్ & డయాగ్నస్టిక్స్", "hi": "लैब और जाँच", "ta": "ஆய்வகம் & நோய் கண்டறிதல்"}
                intro = _intros.get(lang, _intros["en"])
                body = ". ".join(r["info_value"] for r in lab_rows)
                return {"reply": f"{intro} — {body}", "intent": "lab_info", "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]), "map_target": "lab", "alert": False, "data": {r["info_key"]: r["info_value"] for r in lab_rows}}
        except Exception:
            pass
        return _hospital_info_card("facilities", "lab", "lab_info", lang)
    if card_id == "wards":
        return _wards_card_response(lang)
    if card_id in ("billing", "insurance", "billing_insurance"):
        try:
            rows = repository.get_hospital_info("facilities")
            billing_rows = [r for r in rows if "billing" in r["info_key"]]
            if billing_rows:
                _intros = {"en": "Billing & Insurance", "te": "బిల్లింగ్ & బీమా", "hi": "बिलिंग और बीमा", "ta": "கட்டணம் & காப்பீடு"}
                intro = _intros.get(lang, _intros["en"])
                body = ". ".join(r["info_value"] for r in billing_rows)
                return {"reply": f"{intro} — {body}", "intent": "billing_info", "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]), "map_target": "billing", "alert": False, "data": {r["info_key"]: r["info_value"] for r in billing_rows}}
        except Exception:
            pass
        return _hospital_info_card("facilities", "billing", "billing_info", lang)
    if card_id in ("amenities", "facilities"):
        try:
            rows = repository.get_hospital_info("facilities")
            # Billing and lab have their own cards; amenities = everything else
            amenity_rows = [r for r in rows if r["info_key"] not in ("billing", "lab")]
            if amenity_rows:
                _intros = {"en": "Hospital Facilities", "te": "హాస్పిటల్ సౌకర్యాలు", "hi": "अस्पताल की सुविधाएँ", "ta": "மருத்துவமனை வசதிகள்"}
                intro = _intros.get(lang, _intros["en"])
                parts = [f"{_clean_info_key(r['info_key'], 'facilities')}: {r['info_value']}" for r in amenity_rows]
                body = ". ".join(parts)
                return {"reply": f"{intro} — {body}", "intent": "amenities_info", "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]), "map_target": "amenities", "alert": False, "data": {r["info_key"]: r["info_value"] for r in amenity_rows}}
        except Exception:
            pass
        return _hospital_info_card("facilities", "amenities", "amenities_info", lang)
    if card_id in ("staff", "talk_to_staff"):
        msgs = {
            "en": "Connecting you to a staff member. Please wait a moment.",
            "te": "మీకు సిబ్బందిని కనెక్ట్ చేస్తున్నాం. దయచేసి ఒక్క నిమిషం వేచి ఉండండి.",
            "hi": "स्टाफ़ से जोड़ा जा रहा है। कृपया एक क्षण प्रतीक्षा करें।",
            "ta": "ஊழியரை இணைக்கிறோம். சிறிது நேரம் காத்திருங்கள்.",
        }
        return {"reply": msgs.get(lang, msgs["en"]), "intent": "staff_handoff", "options": [], "map_target": None, "alert": True, "data": None}

    # Dynamic doctor card — card_id is the string form of doctor_id
    try:
        doc_id = int(card_id)
        doc = repository.get_doctor_by_id(doc_id)
        if doc:
            avail = doc["availability"]
            time_info = f", {doc['available_days']} {doc['available_time']}" if doc.get("available_days") else ""
            fee = f" Consultation fee: ₹{int(doc['consultation_fee'])}." if doc.get("consultation_fee") else ""
            msgs = {
                "en": f"{doc['name']} ({doc['specialization']}) — Floor {doc['floor']}, Room {doc['room_no']}. Status: {avail}{time_info}.{fee}",
                "te": f"{doc['name']} ({doc['specialization']}) — {doc['floor']}వ అంతస్తు, రూమ్ {doc['room_no']}. స్థితి: {avail}.",
                "hi": f"{doc['name']} ({doc['specialization']}) — {doc['floor']}वीं मंजिल, कमरा {doc['room_no']}। स्थिति: {avail}।",
                "ta": f"{doc['name']} ({doc['specialization']}) — {doc['floor']}வது தளம், அறை {doc['room_no']}. நிலை: {avail}.",
            }
            return {
                "reply": msgs.get(lang, msgs["en"]),
                "intent": f"doctor.{doc_id}",
                "options": _FOLLOW_UP.get(lang, _FOLLOW_UP["en"]),
                "map_target": "opd",
                "alert": False,
                "data": {"doctor_id": doc_id, "room_no": doc["room_no"]},
            }
    except (ValueError, TypeError):
        pass

    # Department card — query DB by name
    try:
        dept = repository.get_department_by_name(card_id)
        if dept:
            return _department_response(dept, lang)
    except Exception:
        pass

    # Follow-up utility cards
    if card_id in {"wheelchair_yes", "call_staff"}:
        msgs = {
            "en": "Staff have been alerted. Please wait here — someone will be with you shortly.",
            "te": "సిబ్బందికి తెలియజేశాం. దయచేసి ఇక్కడ వేచి ఉండండి — త్వరలో ఎవరైనా వస్తారు.",
            "hi": "स्टाफ़ को सूचित कर दिया गया है। कृपया यहीं प्रतीक्षा करें।",
            "ta": "ஊழியர்களுக்கு தெரிவிக்கப்பட்டது. தயவுசெய்து இங்கே காத்திருக்கவும்.",
        }
        return {"reply": msgs.get(lang, msgs["en"]), "intent": "staff_alerted", "options": [], "map_target": "emergency", "alert": True, "data": None}

    if card_id == "wheelchair_no":
        try:
            dept = repository.get_department_by_name("Emergency")
            if dept:
                return _department_response(dept, lang)
        except Exception:
            pass
        return _fallback_response(lang)

    if card_id == "repeat":
        return {"reply": "", "intent": "repeat", "options": [], "map_target": None, "alert": False, "data": None}

    if card_id == "done":
        msgs = {"en": "Thank you. Take care.", "te": "ధన్యవాదాలు. జాగ్రత్త.", "hi": "धन्यवाद। आपका ध्यान रखें।", "ta": "நன்றி. கவனமாக இருங்கள்."}
        return {"reply": msgs.get(lang, msgs["en"]), "intent": "done", "options": [], "map_target": None, "alert": False, "data": None}

    if card_id == "more":
        return _greeting_response(lang)

    return _fallback_response(lang)
