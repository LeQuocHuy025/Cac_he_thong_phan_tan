"""
Background job dọn soft-state: định kỳ chuyển reservation HELD quá hạn -> EXPIRED.

Lưu ý: tính đúng đắn KHÔNG phụ thuộc job này, vì mọi truy vấn tồn kho đã tự bỏ
qua reservation hết hạn (lazy expiry). Job chỉ để dữ liệu trong DB "sạch" và dễ
quan sát khi demo. Chạy ở cả 2 bản sao cũng an toàn (UPDATE idempotent).
"""
import asyncio
import logging

from app.config import settings
from app.services import inventory_service

log = logging.getLogger("ttl-cleanup")


async def cleanup_loop(stop_event: asyncio.Event) -> None:
    log.info("TTL cleanup chạy mỗi %ss (TTL=%ss)", settings.CLEANUP_INTERVAL_SECONDS,
             settings.RESERVATION_TTL_SECONDS)
    while not stop_event.is_set():
        try:
            released = await asyncio.to_thread(inventory_service.release_expired)
            if released:
                log.info("Đã nhả %d reservation hết hạn TTL", released)
        except Exception as exc:  # không để job chết làm sập service
            log.warning("Lỗi khi dọn reservation: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.CLEANUP_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            pass
