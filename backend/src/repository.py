"""All database query and write functions for nims_hospital_db.

Every function returns plain dicts (not ORM objects) so callers never
have to worry about detached-session errors or lazy-load surprises.
"""

from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

from database import get_session
from models import Appointment, Department, Doctor, HospitalInfo, Nurse, Ward

log = logging.getLogger("hospital-kiosk.repository")


# ---------------------------------------------------------------------------
# hospital_info
# ---------------------------------------------------------------------------

def get_hospital_info(category: str | None = None) -> list[dict[str, Any]]:
    with get_session() as s:
        q = s.query(HospitalInfo)
        if category:
            q = q.filter(HospitalInfo.category == category)
        rows = q.order_by(HospitalInfo.info_key).all()
        return [{"info_key": r.info_key, "info_value": r.info_value, "category": r.category} for r in rows]


# ---------------------------------------------------------------------------
# departments
# ---------------------------------------------------------------------------

def get_departments(active_only: bool = True) -> list[dict[str, Any]]:
    with get_session() as s:
        q = s.query(Department)
        if active_only:
            q = q.filter(Department.is_active == True)
        depts = q.order_by(Department.name).all()
        return [_dept_to_dict(d) for d in depts]


def get_department_by_name(name: str) -> dict[str, Any] | None:
    with get_session() as s:
        dept = (
            s.query(Department)
            .filter(Department.name.ilike(f"%{name}%"), Department.is_active == True)
            .first()
        )
        return _dept_to_dict(dept) if dept else None


def _dept_to_dict(d: Department) -> dict[str, Any]:
    return {
        "department_id": d.department_id,
        "name": d.name,
        "description": d.description,
        "floor": d.floor,
        "room_no": d.room_no,
        "phone_ext": d.phone_ext,
        "is_active": d.is_active,
    }


# ---------------------------------------------------------------------------
# doctors
# ---------------------------------------------------------------------------

def get_doctors(
    department_id: int | None = None,
    specialization: str | None = None,
    available_only: bool = False,
) -> list[dict[str, Any]]:
    with get_session() as s:
        q = s.query(Doctor, Department.name.label("dept_name")).join(Department)
        q = q.filter(Doctor.is_active == True)
        if department_id:
            q = q.filter(Doctor.department_id == department_id)
        if specialization:
            q = q.filter(Doctor.specialization.ilike(f"%{specialization}%"))
        if available_only:
            q = q.filter(Doctor.availability == "Available")
        rows = q.order_by(Doctor.name).all()
        return [_doctor_to_dict(doc, dept_name) for doc, dept_name in rows]


def get_doctor_by_id(doctor_id: int) -> dict[str, Any] | None:
    with get_session() as s:
        row = (
            s.query(Doctor, Department.name.label("dept_name"))
            .join(Department)
            .filter(Doctor.doctor_id == doctor_id, Doctor.is_active == True)
            .first()
        )
        if row is None:
            return None
        doc, dept_name = row
        return _doctor_to_dict(doc, dept_name)


def _doctor_to_dict(d: Doctor, department_name: str = "") -> dict[str, Any]:
    return {
        "doctor_id": d.doctor_id,
        "name": d.name,
        "specialization": d.specialization,
        "qualification": d.qualification,
        "department_id": d.department_id,
        "department_name": department_name,
        "registration_number": d.registration_number,
        "floor": d.floor,
        "room_no": d.room_no,
        "availability": d.availability,
        "available_days": d.available_days,
        "available_time": d.available_time,
        "consultation_fee": float(d.consultation_fee) if d.consultation_fee is not None else None,
        "phone_ext": d.phone_ext,
        "is_active": d.is_active,
    }


# ---------------------------------------------------------------------------
# wards
# ---------------------------------------------------------------------------

def get_wards(
    department_id: int | None = None,
    ward_type: str | None = None,
    active_only: bool = True,
) -> list[dict[str, Any]]:
    with get_session() as s:
        q = s.query(Ward, Department.name.label("dept_name")).join(Department)
        if active_only:
            q = q.filter(Ward.is_active == True)
        if department_id:
            q = q.filter(Ward.department_id == department_id)
        if ward_type:
            q = q.filter(Ward.ward_type == ward_type)
        rows = q.order_by(Ward.name).all()
        return [_ward_to_dict(w, dept_name) for w, dept_name in rows]


def _ward_to_dict(w: Ward, department_name: str = "") -> dict[str, Any]:
    return {
        "ward_id": w.ward_id,
        "name": w.name,
        "ward_type": w.ward_type,
        "department_id": w.department_id,
        "department_name": department_name,
        "floor": w.floor,
        "total_beds": w.total_beds,
        "available_beds": w.available_beds,
        "phone_ext": w.phone_ext,
        "is_active": w.is_active,
    }


# ---------------------------------------------------------------------------
# appointments
# ---------------------------------------------------------------------------

def create_appointment(
    patient_name: str,
    doctor_id: int,
    appointment_date: date,
    appointment_time: str,
    patient_phone: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    with get_session() as s:
        appt = Appointment(
            patient_name=patient_name,
            patient_phone=patient_phone,
            doctor_id=doctor_id,
            appointment_date=appointment_date,
            appointment_time=appointment_time,
            status="Scheduled",
            notes=notes,
        )
        s.add(appt)
        s.flush()
        return {
            "appointment_id": appt.appointment_id,
            "patient_name": appt.patient_name,
            "patient_phone": appt.patient_phone,
            "doctor_id": appt.doctor_id,
            "appointment_date": str(appt.appointment_date),
            "appointment_time": appt.appointment_time,
            "status": appt.status,
            "notes": appt.notes,
        }


def get_appointments(
    doctor_id: int | None = None,
    appointment_date: date | None = None,
    status: str | None = None,
    patient_name: str | None = None,
) -> list[dict[str, Any]]:
    with get_session() as s:
        q = (
            s.query(Appointment, Doctor.name.label("doctor_name"), Doctor.specialization)
            .join(Doctor)
        )
        if doctor_id:
            q = q.filter(Appointment.doctor_id == doctor_id)
        if appointment_date:
            q = q.filter(Appointment.appointment_date == appointment_date)
        if status:
            q = q.filter(Appointment.status == status)
        if patient_name:
            q = q.filter(Appointment.patient_name.ilike(f"%{patient_name}%"))
        rows = q.order_by(Appointment.appointment_date, Appointment.appointment_time).all()
        return [
            {
                "appointment_id": a.appointment_id,
                "patient_name": a.patient_name,
                "patient_phone": a.patient_phone,
                "doctor_id": a.doctor_id,
                "doctor_name": doctor_name,
                "doctor_specialization": specialization,
                "appointment_date": str(a.appointment_date),
                "appointment_time": a.appointment_time,
                "status": a.status,
                "notes": a.notes,
            }
            for a, doctor_name, specialization in rows
        ]


# ---------------------------------------------------------------------------
# nurses
# ---------------------------------------------------------------------------

def get_nurses(
    department_id: int | None = None,
    ward_id: int | None = None,
    nurse_name: str | None = None,
    shift: str | None = None,
) -> list[dict[str, Any]]:
    with get_session() as s:
        # Explicit ON clauses to resolve the ambiguous multi-join
        dept_alias = Department
        ward_alias = Ward
        q = (
            s.query(Nurse, dept_alias.name.label("dept_name"), ward_alias.name.label("ward_name"))
            .select_from(Nurse)
            .join(dept_alias, Nurse.department_id == dept_alias.department_id)
            .join(ward_alias, Nurse.ward_id == ward_alias.ward_id)
            .filter(Nurse.is_active == True)
        )
        if department_id:
            q = q.filter(Nurse.department_id == department_id)
        if ward_id:
            q = q.filter(Nurse.ward_id == ward_id)
        if nurse_name:
            q = q.filter(Nurse.name.ilike(f"%{nurse_name}%"))
        if shift:
            q = q.filter(Nurse.shift == shift)
        rows = q.order_by(Nurse.name).all()
        return [
            {
                "nurse_id": n.nurse_id,
                "name": n.name,
                "qualification": n.qualification,
                "department_id": n.department_id,
                "department_name": dept_name,
                "ward_id": n.ward_id,
                "ward_name": ward_name,
                "shift": n.shift,
                "phone_ext": n.phone_ext,
                "is_active": n.is_active,
            }
            for n, dept_name, ward_name in rows
        ]


# ---------------------------------------------------------------------------
# staff alert logging (no DB table per PRD — logged to stdout only)
# ---------------------------------------------------------------------------

def log_staff_alert(
    kiosk_id: str | None,
    intent: str,
    language: str,
    payload: dict | None,
) -> str:
    alert_id = f"ALERT-{int(time.time() * 1000)}"
    log.warning(
        "STAFF_ALERT id=%s kiosk=%s intent=%s lang=%s payload=%s",
        alert_id, kiosk_id, intent, language, payload,
    )
    return alert_id
