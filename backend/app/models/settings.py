import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Numeric, DateTime, Integer, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from app.core.database import Base


class HatcherySettingsModel(Base):
    __tablename__ = "hatchery_settings"

    setting_id = Column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    singleton_key = Column(Integer, nullable=False, unique=True, default=1)
    facility_name = Column(String(128), nullable=False, default="Foundation University Automated Hatchery")
    institution = Column(String(128), nullable=False, default="Foundation University - Dumaguete City")
    
    # Economic Parameters (Philippine Peso)
    penoy_unit_price_php = Column(Numeric(6, 2), nullable=False, default=14.00)
    duckling_unit_price_php = Column(Numeric(6, 2), nullable=False, default=40.00)
    electricity_kwh_rate_php = Column(Numeric(6, 2), nullable=False, default=12.50)
    kwh_saved_per_culled_egg = Column(Numeric(6, 4), nullable=False, default=0.2000)
    
    # AI & Sorter Parameters
    confidence_threshold = Column(Numeric(4, 3), nullable=False, default=0.850)
    conveyor_speed_cm_s = Column(Numeric(5, 2), nullable=False, default=10.00)
    conveyor_distance_cm = Column(Numeric(5, 2), nullable=False, default=25.00)

    # Status & Operational Alert Thresholds
    device_offline_timeout_seconds = Column(Integer, nullable=False, default=90)
    low_fertility_alert_threshold = Column(Numeric(5, 2), nullable=False, default=60.00)
    high_review_rate_alert_threshold = Column(Numeric(5, 2), nullable=False, default=20.00)
    overdue_grace_days = Column(Integer, nullable=False, default=1)
    
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint("singleton_key = 1", name="ck_settings_singleton"),
        CheckConstraint(
            "penoy_unit_price_php >= 0 AND duckling_unit_price_php >= 0 "
            "AND electricity_kwh_rate_php >= 0 AND kwh_saved_per_culled_egg >= 0",
            name="ck_settings_economic_nonnegative",
        ),
        CheckConstraint("confidence_threshold >= 0 AND confidence_threshold <= 1", name="ck_settings_conf_range"),
        CheckConstraint("conveyor_speed_cm_s > 0 AND conveyor_distance_cm > 0", name="ck_settings_conveyor_positive"),
        CheckConstraint("device_offline_timeout_seconds >= 15 AND device_offline_timeout_seconds <= 3600", name="ck_settings_offline_timeout_range"),
        CheckConstraint("low_fertility_alert_threshold >= 0 AND low_fertility_alert_threshold <= 100", name="ck_settings_low_fertility_range"),
        CheckConstraint("high_review_rate_alert_threshold >= 1 AND high_review_rate_alert_threshold <= 100", name="ck_settings_high_review_range"),
        CheckConstraint("overdue_grace_days >= 0 AND overdue_grace_days <= 14", name="ck_settings_grace_days_range"),
    )
