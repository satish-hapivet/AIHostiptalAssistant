"""GPT-4o conversational engine with function calling against nims_hospital_db.

Falls back to the rule-based router when no API key is configured, when the
request fails, or when GPT-4o produces an empty reply. The response shape is
identical to intents.route so the frontend never knows which engine ran.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import Any

import intents
import repository
from intents import EMERGENCY_KEYWORDS

log = logging.getLogger("hospital-kiosk.ai")

try:
    from openai import OpenAI  # type: ignore
except Exception:
    OpenAI = None  # type: ignore

_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()

# Reject Anthropic keys (sk-ant-*) silently loaded as OpenAI keys —
# they will always produce 401 and add latency on every request.
_is_valid_openai_key = (
    bool(_API_KEY)
    and _API_KEY.startswith("sk-")
    and not _API_KEY.startswith("sk-ant-")
)

if _API_KEY and not _is_valid_openai_key:
    log.warning(
        "OPENAI_API_KEY looks like an Anthropic key (sk-ant-*) or invalid format. "
        "GPT-4o disabled — falling back to rule-based router. "
        "Set a valid OpenAI key (sk-proj-... or sk-...) to enable AI mode."
    )

_client = OpenAI(api_key=_API_KEY) if (OpenAI and _is_valid_openai_key) else None


def is_enabled() -> bool:
    return _client is not None


# ---------------------------------------------------------------------------
# Tool schemas exposed to GPT-4o
# ---------------------------------------------------------------------------

TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "get_department_info",
            "description": "Look up a hospital department — floor, room, phone extension, and walking directions. Call this whenever the user asks where something is or how to reach a department.",
            "parameters": {
                "type": "object",
                "properties": {
                    "department_name": {
                        "type": "string",
                        "description": "Department name, e.g. 'Cardiology', 'Emergency', 'ENT', 'Pediatrics'.",
                    },
                },
                "required": ["department_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_doctors",
            "description": "Search for doctors by specialization or name. Returns doctor details including availability, room, and consultation fee.",
            "parameters": {
                "type": "object",
                "properties": {
                    "specialization": {
                        "type": "string",
                        "description": "Specialization keyword, e.g. 'Cardiologist', 'Neurologist', 'Pediatrician'. Empty string for any.",
                    },
                    "doctor_name": {
                        "type": "string",
                        "description": "Doctor surname or full name if mentioned. Empty string otherwise.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_hospital_info",
            "description": "Retrieve hospital metadata such as visiting hours, OPD timings, pharmacy hours, parking, emergency contact, facilities, etc.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": ["general", "opd", "emergency", "pharmacy", "visiting", "facilities"],
                        "description": "The information category to retrieve.",
                    },
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_bed_availability",
            "description": "Check current bed availability in hospital wards. Optionally filter by department or ward type.",
            "parameters": {
                "type": "object",
                "properties": {
                    "department_name": {
                        "type": "string",
                        "description": "Department name to filter by, e.g. 'Cardiology'. Empty string for all departments.",
                    },
                    "ward_type": {
                        "type": "string",
                        "enum": ["ICU", "General", ""],
                        "description": "Ward type filter: 'ICU', 'General', or empty for both.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_nurses",
            "description": "Search for nurses by name, department, ward, or shift (Day/Night). Returns nurse details including qualification, ward assignment, and shift.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nurse_name": {
                        "type": "string",
                        "description": "Nurse name or partial name. Empty string for all nurses.",
                    },
                    "shift": {
                        "type": "string",
                        "enum": ["Day", "Night", ""],
                        "description": "Filter by shift: 'Day', 'Night', or empty for both.",
                    },
                    "department_name": {
                        "type": "string",
                        "description": "Department name to filter by. Empty string for all departments.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_patient_appointments",
            "description": "Search appointment records by patient name, status, or date. Returns full patient info joined with doctor and appointment details from the database.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_name": {
                        "type": "string",
                        "description": "Patient name or partial name to search for. Empty string returns all appointments.",
                    },
                    "status": {
                        "type": "string",
                        "enum": ["Scheduled", "Completed", "Cancelled", ""],
                        "description": "Filter by appointment status. Empty string for all.",
                    },
                    "appointment_date": {
                        "type": "string",
                        "description": "Filter by date in YYYY-MM-DD format. Empty string for all dates.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": "Book a patient appointment with a doctor. Only call this after confirming the patient's name, preferred doctor, date, and time slot.",
            "parameters": {
                "type": "object",
                "properties": {
                    "doctor_id": {
                        "type": "integer",
                        "description": "The doctor's ID from a previous find_doctors call.",
                    },
                    "patient_name": {
                        "type": "string",
                        "description": "Patient's full name.",
                    },
                    "patient_phone": {
                        "type": "string",
                        "description": "Patient's contact phone number (optional).",
                    },
                    "appointment_date": {
                        "type": "string",
                        "description": "Date in YYYY-MM-DD format.",
                    },
                    "appointment_time": {
                        "type": "string",
                        "description": "Time slot in 12-hour format, e.g. '10:00 AM' or '03:30 PM'.",
                    },
                    "notes": {
                        "type": "string",
                        "description": "Reason for visit or any additional notes (optional).",
                    },
                },
                "required": ["doctor_id", "patient_name", "appointment_date", "appointment_time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trigger_emergency_alert",
            "description": "Page hospital staff immediately. Call this for ANY medical emergency keywords — chest pain, bleeding, unconscious, stroke, seizure, etc. Do not wait for confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "description": "Short emergency type, e.g. 'chest_pain', 'fall', 'bleeding', 'unconscious'.",
                    },
                },
                "required": ["type"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def _tool_get_department(args: dict, lang: str) -> dict:
    name = args.get("department_name", "").strip()
    if not name:
        return {"ok": False, "error": "department_name is required"}
    dept = repository.get_department_by_name(name)
    if not dept:
        return {"ok": False, "error": f"No active department matching '{name}'"}
    floor_str = "Ground" if dept["floor"] == 0 else str(dept["floor"])
    directions = f"Floor {floor_str}, Room {dept['room_no']}. Phone extension: {dept['phone_ext']}."
    map_target = dept["name"].lower().replace(" ", "_")
    return {
        "ok": True,
        "department_id": dept["department_id"],
        "name": dept["name"],
        "floor": dept["floor"],
        "room_no": dept["room_no"],
        "phone_ext": dept["phone_ext"],
        "directions": directions,
        "map_target": map_target,
    }


def _tool_find_doctors(args: dict, lang: str) -> dict:
    spec = (args.get("specialization") or "").strip()
    name_q = (args.get("doctor_name") or "").lower().strip()
    docs = repository.get_doctors(specialization=spec if spec else None)
    if name_q:
        docs = [d for d in docs if name_q in d["name"].lower()]
    return {
        "ok": True,
        "doctors": [
            {
                "doctor_id": d["doctor_id"],
                "name": d["name"],
                "specialization": d["specialization"],
                "department": d["department_name"],
                "floor": d["floor"],
                "room_no": d["room_no"],
                "availability": d["availability"],
                "available_days": d["available_days"],
                "available_time": d["available_time"],
                "consultation_fee": d["consultation_fee"],
            }
            for d in docs
        ],
    }


def _tool_find_nurses(args: dict, lang: str) -> dict:
    nurse_name = (args.get("nurse_name") or "").strip() or None
    shift = (args.get("shift") or "").strip() or None
    dept_name = (args.get("department_name") or "").strip()

    nurses = repository.get_nurses(nurse_name=nurse_name, shift=shift)
    if dept_name:
        nurses = [n for n in nurses if dept_name.lower() in n["department_name"].lower()]

    return {
        "ok": True,
        "total": len(nurses),
        "nurses": [
            {
                "nurse_id": n["nurse_id"],
                "name": n["name"],
                "qualification": n["qualification"],
                "department_name": n["department_name"],
                "ward_name": n["ward_name"],
                "shift": n["shift"],
                "phone_ext": n["phone_ext"],
            }
            for n in nurses
        ],
    }


def _tool_search_patients(args: dict, lang: str) -> dict:
    patient_name = (args.get("patient_name") or "").strip() or None
    status = (args.get("status") or "").strip() or None
    date_str = (args.get("appointment_date") or "").strip()
    appt_date = None
    if date_str:
        try:
            from datetime import date as _date
            appt_date = _date.fromisoformat(date_str)
        except ValueError:
            pass
    rows = repository.get_appointments(
        patient_name=patient_name,
        status=status,
        appointment_date=appt_date,
    )
    return {
        "ok": True,
        "total": len(rows),
        "appointments": [
            {
                "appointment_id": r["appointment_id"],
                "patient_name": r["patient_name"],
                "patient_phone": r["patient_phone"],
                "doctor_name": r["doctor_name"],
                "doctor_specialization": r["doctor_specialization"],
                "appointment_date": r["appointment_date"],
                "appointment_time": r["appointment_time"],
                "status": r["status"],
                "notes": r["notes"],
            }
            for r in rows
        ],
    }


def _tool_get_hospital_info(args: dict, lang: str) -> dict:
    category = args.get("category", "")
    rows = repository.get_hospital_info(category if category else None)
    return {
        "ok": True,
        "category": category,
        "info": {r["info_key"]: r["info_value"] for r in rows},
    }


def _tool_check_beds(args: dict, lang: str) -> dict:
    dept_name = (args.get("department_name") or "").strip()
    ward_type = (args.get("ward_type") or "").strip()

    wards = repository.get_wards(
        ward_type=ward_type if ward_type else None,
    )
    if dept_name:
        wards = [w for w in wards if dept_name.lower() in w["department_name"].lower()]

    return {
        "ok": True,
        "wards": [
            {
                "name": w["name"],
                "ward_type": w["ward_type"],
                "department": w["department_name"],
                "available_beds": w["available_beds"],
                "total_beds": w["total_beds"],
            }
            for w in wards
        ],
        "total_available": sum(w["available_beds"] for w in wards),
    }


def _tool_book_appointment(args: dict, lang: str) -> dict:
    try:
        appt_date = datetime.strptime(args["appointment_date"], "%Y-%m-%d").date()
    except (ValueError, KeyError):
        return {"ok": False, "error": "appointment_date must be in YYYY-MM-DD format"}

    doc = repository.get_doctor_by_id(args.get("doctor_id", 0))
    if not doc:
        return {"ok": False, "error": "Doctor not found"}
    if doc["availability"] != "Available":
        return {"ok": False, "error": f"Doctor is currently {doc['availability']}"}

    appt = repository.create_appointment(
        patient_name=args["patient_name"],
        doctor_id=doc["doctor_id"],
        appointment_date=appt_date,
        appointment_time=args["appointment_time"],
        patient_phone=args.get("patient_phone"),
        notes=args.get("notes"),
    )
    return {
        "ok": True,
        "appointment_id": appt["appointment_id"],
        "doctor": doc["name"],
        "date": appt["appointment_date"],
        "time": appt["appointment_time"],
        "status": appt["status"],
    }


def _tool_emergency_alert(args: dict, lang: str, *, kiosk_id: str | None) -> dict:
    repository.log_staff_alert(kiosk_id, "emergency", lang, args)
    return {"ok": True, "alerted": True, "type": args.get("type", "unspecified")}


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

_LANG_NAME = {"en": "English", "te": "Telugu (తెలుగు)", "hi": "Hindi (हिन्दी)", "ta": "Tamil (தமிழ்)"}


def _build_db_context() -> str:
    """Pull ALL tables from PostgreSQL into a formatted context string. No hardcoding."""
    lines: list[str] = []

    try:
        # ── Hospital info (all categories) ──────────────────────────────────
        all_info = repository.get_hospital_info(None)
        if all_info:
            lines.append("## Hospital Info")
            by_cat: dict[str, list] = {}
            for r in all_info:
                by_cat.setdefault(r["category"], []).append(r)
            for cat, rows in sorted(by_cat.items()):
                lines.append(f"  [{cat}]")
                for r in rows:
                    key = r["info_key"].replace("_", " ").title()
                    lines.append(f"    {key}: {r['info_value']}")
    except Exception as e:
        log.warning("_build_db_context hospital_info failed: %s", e)

    try:
        # ── Departments ─────────────────────────────────────────────────────
        depts = repository.get_departments()
        if depts:
            lines.append("\n## Departments")
            for d in depts:
                floor_str = "Ground Floor" if d["floor"] == 0 else f"Floor {d['floor']}"
                lines.append(
                    f"  - {d['name']}: {floor_str}, Room {d['room_no']}, Ext {d['phone_ext']}"
                )
    except Exception as e:
        log.warning("_build_db_context departments failed: %s", e)

    try:
        # ── Doctors ─────────────────────────────────────────────────────────
        doctors = repository.get_doctors()
        if doctors:
            lines.append("\n## Doctors")
            for d in doctors:
                floor_str = "Ground" if d["floor"] == 0 else str(d["floor"])
                avail = d["availability"]
                days = f", {d['available_days']}" if d.get("available_days") else ""
                time_ = f" {d['available_time']}" if d.get("available_time") else ""
                fee = f", Fee ₹{int(d['consultation_fee'])}" if d.get("consultation_fee") else ""
                lines.append(
                    f"  - {d['name']} ({d['specialization']}): Floor {floor_str},"
                    f" Room {d['room_no']}, Status {avail}{days}{time_}{fee}"
                )
    except Exception as e:
        log.warning("_build_db_context doctors failed: %s", e)

    try:
        # ── Nurses ──────────────────────────────────────────────────────────
        nurses = repository.get_nurses()
        if nurses:
            lines.append("\n## Nursing Staff")
            for n in nurses:
                lines.append(
                    f"  - {n['name']} ({n['qualification']}): {n['ward_name']},"
                    f" {n['department_name']}, {n['shift']} shift"
                )
    except Exception as e:
        log.warning("_build_db_context nurses failed: %s", e)

    try:
        # ── Wards / bed availability ─────────────────────────────────────────
        wards = repository.get_wards()
        if wards:
            lines.append("\n## Wards (Bed Availability)")
            for w in wards:
                lines.append(
                    f"  - {w['name']} ({w['ward_type']}, {w['department_name']}):"
                    f" {w['available_beds']}/{w['total_beds']} beds available, Floor {w['floor']}"
                )
    except Exception as e:
        log.warning("_build_db_context wards failed: %s", e)

    return "\n".join(lines)


def _load_prompt_file() -> str:
    """Load the schema/rules prompt file if it exists. Returns empty string on failure."""
    prompt_path = os.path.join(os.path.dirname(__file__), "prompt")
    try:
        with open(prompt_path, encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _system_prompt(lang: str) -> str:
    """
    Fully dynamic system prompt built from:
      1. The schema/rules in backend/src/prompt (editable without code changes)
      2. Live DB snapshot — all tables pulled fresh from PostgreSQL
    """
    lname = _LANG_NAME.get(lang, "English")
    schema_rules = _load_prompt_file()
    db_context = _build_db_context()

    return f"""{schema_rules}

════════════════════════════════════════
RESPOND IN: {lname}
════════════════════════════════════════
Telugu → తెలుగు, Hindi → देवनागरी, Tamil → தமிழ், English → Latin.
Voice style: warm, ≤2 sentences. No emoji in spoken text.

════════════════════════════════════════
LIVE DATABASE SNAPSHOT (PostgreSQL):
════════════════════════════════════════
{db_context}

════════════════════════════════════════
TOOL USAGE RULES:
════════════════════════════════════════
- Emergency keywords → trigger_emergency_alert FIRST, then get_department_info("Emergency")
- "Where is X" / navigation → get_department_info(X)
- Doctor / specialist → find_doctors
- Patient records / appointments → search_patient_appointments
- Bed / ward / ICU → check_bed_availability
- Visiting, OPD, pharmacy, parking, ATM, lab, billing → get_hospital_info(category)
- Book appointment → collect name + date + time, then book_appointment
- NEVER fabricate. NEVER give diagnosis or prescriptions."""


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def chat(text: str, lang: str = "en", kiosk_id: str | None = None) -> dict[str, Any]:
    """Run the conversational pipeline. Returns the same shape as intents.route."""
    if not is_enabled():
        return intents.route(text, lang)

    # Belt-and-suspenders: rule-based emergency check runs regardless of LLM
    norm = intents._normalise(text)
    is_em = any(intents._contains_keyword(norm, kw) for kw in EMERGENCY_KEYWORDS)

    try:
        return _run_gpt(text, lang, kiosk_id, is_em)
    except Exception as e:
        log.warning("GPT-4o failure, falling back to rule-based router: %s", e)
        return intents.route(text, lang)


def _run_gpt(text: str, lang: str, kiosk_id: str | None, is_emergency_hint: bool) -> dict[str, Any]:
    messages: list[dict] = [
        {"role": "system", "content": _system_prompt(lang)},
        {"role": "user", "content": text},
    ]

    map_target: str | None = None
    alert: bool = is_emergency_hint
    intent: str = "ai"
    extra_options: list[dict] = []
    extra_data: dict[str, Any] | None = None

    for _ in range(3):  # cap at 3 tool-call loops to control cost
        resp = _client.chat.completions.create(  # type: ignore[union-attr]
            model=_MODEL,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
            temperature=0.4,
            max_tokens=300,
        )
        msg = resp.choices[0].message

        if not msg.tool_calls:
            reply = (msg.content or "").strip()
            if not reply:
                return intents.route(text, lang)
            options = extra_options or intents._FOLLOW_UP.get(lang, intents._FOLLOW_UP["en"])
            return {
                "reply": reply,
                "intent": intent,
                "options": options,
                "map_target": map_target,
                "alert": alert,
                "data": extra_data,
            }

        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
        })

        for tc in msg.tool_calls:
            fn_name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except Exception:
                args = {}

            if fn_name == "trigger_emergency_alert":
                result = _tool_emergency_alert(args, lang, kiosk_id=kiosk_id)
                alert = True
                map_target = "emergency"
                intent = "emergency"

            elif fn_name == "get_department_info":
                result = _tool_get_department(args, lang)
                if result.get("ok"):
                    map_target = result.get("map_target") or map_target
                    intent = f"navigate.{result['name'].lower().replace(' ', '_')}"

            elif fn_name == "find_doctors":
                result = _tool_find_doctors(args, lang)
                intent = "find_doctor"
                map_target = map_target or "opd"
                if result.get("ok") and result["doctors"]:
                    extra_options = [
                        {
                            "id": str(d["doctor_id"]),
                            "label": f"{d['name']} — {d['availability']}",
                            "icon": "👨‍⚕️",
                            "kind": "doctor",
                        }
                        for d in result["doctors"][:4]
                    ]
                    extra_data = {"doctors": result["doctors"]}

            elif fn_name == "find_nurses":
                result = _tool_find_nurses(args, lang)
                intent = "nurse_search"
                map_target = map_target or "wards"

            elif fn_name == "search_patient_appointments":
                result = _tool_search_patients(args, lang)
                intent = "patient_search"
                map_target = map_target or "opd"

            elif fn_name == "get_hospital_info":
                result = _tool_get_hospital_info(args, lang)
                intent = "hospital_info"

            elif fn_name == "check_bed_availability":
                result = _tool_check_beds(args, lang)
                intent = "bed_availability"

            elif fn_name == "book_appointment":
                result = _tool_book_appointment(args, lang)
                if result.get("ok"):
                    intent = "appointment_booked"
                    extra_data = {"appointment": result}

            else:
                result = {"ok": False, "error": f"unknown tool {fn_name}"}

            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(result, ensure_ascii=False),
            })

    return intents.route(text, lang)  # hit loop cap without a final reply
