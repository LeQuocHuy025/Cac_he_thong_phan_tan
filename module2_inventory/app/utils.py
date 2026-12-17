"""Tiện ích thời gian: lưu UTC dạng ISO để so sánh chuỗi = so sánh thời gian."""
from datetime import datetime, timedelta, timezone

FMT = "%Y-%m-%dT%H:%M:%SZ"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_str(dt: datetime) -> str:
    return dt.strftime(FMT)


def now_str() -> str:
    return to_str(now_utc())


def after_seconds(seconds: int) -> str:
    return to_str(now_utc() + timedelta(seconds=seconds))
