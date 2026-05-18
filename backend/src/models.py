"""SQLAlchemy ORM models matching nims_hospital_db schema exactly as defined in the PRD."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Column, Date, ForeignKey, Integer, Numeric, Text
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import relationship

from database import Base


class HospitalInfo(Base):
    __tablename__ = "hospital_info"

    info_key = Column(Text, primary_key=True)
    info_value = Column(Text, nullable=False)
    category = Column(Text, nullable=False)
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, default=datetime.utcnow)


class Department(Base):
    __tablename__ = "departments"

    department_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(Text, nullable=False, unique=True)
    description = Column(Text, nullable=True)
    floor = Column(Integer, nullable=False)
    room_no = Column(Text, nullable=False)
    phone_ext = Column(Text, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=datetime.utcnow)

    doctors = relationship("Doctor", back_populates="department")
    nurses = relationship("Nurse", back_populates="department")
    wards = relationship("Ward", back_populates="department")


class Doctor(Base):
    __tablename__ = "doctors"

    doctor_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(Text, nullable=False)
    specialization = Column(Text, nullable=False)
    qualification = Column(Text, nullable=False)
    department_id = Column(Integer, ForeignKey("departments.department_id"), nullable=False)
    registration_number = Column(Text, nullable=False, unique=True)
    floor = Column(Integer, nullable=False)
    room_no = Column(Text, nullable=False)
    # Allowed values: Available, On Leave, In Surgery, Unavailable
    availability = Column(Text, nullable=False, default="Available")
    available_days = Column(Text, nullable=True)
    available_time = Column(Text, nullable=True)
    consultation_fee = Column(Numeric(10, 2), nullable=True)
    phone_ext = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=datetime.utcnow)

    department = relationship("Department", back_populates="doctors")
    appointments = relationship("Appointment", back_populates="doctor")


class Nurse(Base):
    __tablename__ = "nurses"

    nurse_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(Text, nullable=False)
    qualification = Column(Text, nullable=False)
    department_id = Column(Integer, ForeignKey("departments.department_id"), nullable=False)
    ward_id = Column(Integer, ForeignKey("wards.ward_id"), nullable=False)
    # Allowed values: Day, Night
    shift = Column(Text, nullable=False)
    phone_ext = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=datetime.utcnow)

    department = relationship("Department", back_populates="nurses")
    ward = relationship("Ward", back_populates="nurses")


class Ward(Base):
    __tablename__ = "wards"

    ward_id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(Text, nullable=False, unique=True)
    # Allowed values: ICU, General
    ward_type = Column(Text, nullable=False)
    department_id = Column(Integer, ForeignKey("departments.department_id"), nullable=False)
    floor = Column(Integer, nullable=False)
    total_beds = Column(Integer, nullable=False)
    available_beds = Column(Integer, nullable=False)
    phone_ext = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=datetime.utcnow)

    department = relationship("Department", back_populates="wards")
    nurses = relationship("Nurse", back_populates="ward")


class Appointment(Base):
    __tablename__ = "appointments"

    appointment_id = Column(Integer, primary_key=True, autoincrement=True)
    patient_name = Column(Text, nullable=False)
    patient_phone = Column(Text, nullable=True)
    doctor_id = Column(Integer, ForeignKey("doctors.doctor_id"), nullable=False)
    appointment_date = Column(Date, nullable=False)
    appointment_time = Column(Text, nullable=False)
    # Allowed values: Scheduled, Confirmed, Cancelled, Completed
    status = Column(Text, nullable=False, default="Scheduled")
    notes = Column(Text, nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, default=datetime.utcnow)

    doctor = relationship("Doctor", back_populates="appointments")
