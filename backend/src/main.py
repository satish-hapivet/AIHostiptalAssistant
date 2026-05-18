"""FastAPI entry point for the NIMS Hospital Guidance Kiosk API."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# load_dotenv must run before any module that reads env vars on import
load_dotenv()

import ai          # noqa: E402
import intents     # noqa: E402
import repository  # noqa: E402
import tts         # noqa: E402
from database import test_connection  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("hospital-kiosk")

app = FastAPI(title="NIMS Hospital Guidance Kiosk API", version="4.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

Lang = Literal["en", "te", "hi", "ta"]


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class IntentRequest(BaseModel):
    text: str = Field(..., description="Raw transcript or typed text from the kiosk.")
    language: Lang = "en"
    kiosk_id: str | None = None


class CardRequest(BaseModel):
    card_id: str
    language: Lang = "en"
    kiosk_id: str | None = None


class TTSRequest(BaseModel):
    text: str
    language: Lang = "en"


class AppointmentRequest(BaseModel):
    patient_name: str
    patient_phone: str | None = None
    doctor_id: int
    appointment_date: date
    appointment_time: str = Field(..., description="Time slot e.g. '10:00 AM'")
    notes: str | None = None


class IntentResponse(BaseModel):
    reply: str
    intent: str
    options: list[dict[str, Any]] = []
    map_target: str | None = None
    alert: bool = False
    data: dict[str, Any] | None = None
    engine: str = "rules"


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "time": datetime.utcnow().isoformat() + "Z",
        "db_connected": test_connection(),
        "ai_enabled": ai.is_enabled(),
        "tts_enabled": tts.is_enabled(),
        "languages": list(intents.SUPPORTED),
    }


# ---------------------------------------------------------------------------
# Hospital info
# ---------------------------------------------------------------------------

@app.get("/api/hospital-info")
def get_hospital_info(category: str | None = None) -> list[dict[str, Any]]:
    return repository.get_hospital_info(category)


# ---------------------------------------------------------------------------
# Departments
# ---------------------------------------------------------------------------

@app.get("/api/departments")
def list_departments() -> list[dict[str, Any]]:
    return repository.get_departments()


# ---------------------------------------------------------------------------
# Doctors
# ---------------------------------------------------------------------------

@app.get("/api/doctors")
def list_doctors(
    department_id: int | None = None,
    specialization: str | None = None,
    available_only: bool = False,
) -> list[dict[str, Any]]:
    return repository.get_doctors(
        department_id=department_id,
        specialization=specialization,
        available_only=available_only,
    )


@app.get("/api/doctors/{doctor_id}")
def get_doctor(doctor_id: int) -> dict[str, Any]:
    doc = repository.get_doctor_by_id(doctor_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")
    return doc


# ---------------------------------------------------------------------------
# Wards (bed availability)
# ---------------------------------------------------------------------------

@app.get("/api/wards")
def list_wards(
    department_id: int | None = None,
    ward_type: str | None = None,
) -> list[dict[str, Any]]:
    return repository.get_wards(department_id=department_id, ward_type=ward_type)


# ---------------------------------------------------------------------------
# Nurses
# ---------------------------------------------------------------------------

@app.get("/api/nurses")
def list_nurses(
    department_id: int | None = None,
    ward_id: int | None = None,
) -> list[dict[str, Any]]:
    return repository.get_nurses(department_id=department_id, ward_id=ward_id)


# ---------------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------------

@app.post("/api/appointments", status_code=201)
def create_appointment(req: AppointmentRequest) -> dict[str, Any]:
    doc = repository.get_doctor_by_id(req.doctor_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found")
    if doc["availability"] != "Available":
        raise HTTPException(
            status_code=409,
            detail=f"Doctor is currently {doc['availability']} and cannot accept appointments.",
        )
    return repository.create_appointment(
        patient_name=req.patient_name,
        doctor_id=req.doctor_id,
        appointment_date=req.appointment_date,
        appointment_time=req.appointment_time,
        patient_phone=req.patient_phone,
        notes=req.notes,
    )


@app.get("/api/appointments")
def list_appointments(
    doctor_id: int | None = None,
    appointment_date: date | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    return repository.get_appointments(
        doctor_id=doctor_id,
        appointment_date=appointment_date,
        status=status,
    )


# ---------------------------------------------------------------------------
# Intent routing (main kiosk interaction endpoint)
# ---------------------------------------------------------------------------

@app.post("/api/intent", response_model=IntentResponse)
def handle_intent(req: IntentRequest) -> IntentResponse:
    log.info("intent kiosk=%s lang=%s text=%r ai=%s", req.kiosk_id, req.language, req.text, ai.is_enabled())
    if ai.is_enabled():
        result = ai.chat(req.text, req.language, req.kiosk_id)
        engine = "gpt-4o"
    else:
        result = intents.route(req.text, req.language)
        engine = "rules"
    if result.get("alert"):
        log.warning("EMERGENCY ALERT kiosk=%s text=%r", req.kiosk_id, req.text)
        repository.log_staff_alert(req.kiosk_id, result.get("intent", "emergency"), req.language, {"text": req.text})
    return IntentResponse(**result, engine=engine)


@app.post("/api/card", response_model=IntentResponse)
def handle_card(req: CardRequest) -> IntentResponse:
    log.info("card kiosk=%s lang=%s id=%s", req.kiosk_id, req.language, req.card_id)
    result = intents.card_action(req.card_id, req.language)
    if result.get("alert"):
        log.warning("EMERGENCY ALERT (card) kiosk=%s card=%s", req.kiosk_id, req.card_id)
        repository.log_staff_alert(req.kiosk_id, result.get("intent", "emergency"), req.language, {"card_id": req.card_id})
    return IntentResponse(**result, engine="rules")


# ---------------------------------------------------------------------------
# TTS
# ---------------------------------------------------------------------------

@app.post("/api/tts")
def synthesize(req: TTSRequest) -> Response:
    """Return MP3 audio for the given text. 204 if TTS not configured."""
    if not tts.is_enabled():
        return Response(status_code=204)
    audio = tts.synthesize(req.text, req.language)
    if audio is None:
        return Response(status_code=204)
    return Response(content=audio, media_type="audio/mpeg")


# ---------------------------------------------------------------------------
# Staff alert (manual trigger from kiosk UI)
# ---------------------------------------------------------------------------

@app.post("/api/staff-alert")
def staff_alert(payload: dict[str, Any]) -> dict[str, Any]:
    ticket = repository.log_staff_alert(
        payload.get("kiosk_id"), "manual", payload.get("language", "en"), payload
    )
    log.warning("STAFF ALERT %s", payload)
    return {"acknowledged": True, "ticket": ticket}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)
