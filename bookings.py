from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from db import execute, fetch_all, fetch_one, get_db


STATUSES = {
    "confirmed": "Đã đặt",
    "checked_in": "Đang ở",
    "checked_out": "Đã trả phòng",
    "cancelled": "Đã hủy",
}

TRANSITIONS = {
    "confirmed": {"checked_in", "cancelled"},
    "checked_in": {"checked_out"},
}

BOOKING_DETAILS = """
    SELECT b.*, r.number, g.name AS guest_name,
           DATEDIFF(b.check_out, b.check_in) * b.nightly_rate AS total
    FROM bookings b
    JOIN rooms r ON r.id = b.room_id
    JOIN guests g ON g.id = b.guest_id
"""

# Hai lịch liền nhau được phép dùng cùng phòng trong ngày giao nhau.
OVERLAP = "b.check_in < %s AND b.check_out > %s AND b.status <> 'cancelled'"


def hotel_today():
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def stay_dates(data, today):
    try:
        start = date.fromisoformat(data.get("check_in", ""))
        end = date.fromisoformat(data.get("check_out", ""))
    except ValueError:
        raise ValueError("Hãy nhập đủ ngày nhận và ngày trả phòng.") from None
    if start < today:
        raise ValueError("Ngày nhận phòng phải từ hôm nay trở đi.")
    if not 1 <= (end - start).days <= 365:
        raise ValueError("Kỳ lưu trú phải từ 1 đến 365 đêm.")
    return start, end


def available_rooms(start, end):
    return fetch_all(
        f"""SELECT r.* FROM rooms r
            WHERE NOT EXISTS (
                SELECT 1 FROM bookings b WHERE b.room_id = r.id AND {OVERLAP}
            ) ORDER BY r.number""",
        (end, start),
    )


def create_booking(room_id, guest_id, start, end):
    # Khóa hàng phòng cho đến khi commit để hai yêu cầu cùng phòng chạy lần lượt.
    room = fetch_one("SELECT * FROM rooms WHERE id = %s FOR UPDATE", (room_id,))
    if room is None:
        raise ValueError("Hãy chọn một phòng.")
    if not fetch_one("SELECT id FROM guests WHERE id = %s", (guest_id,)):
        raise ValueError("Hãy chọn một khách hàng.")
    conflict = fetch_one(
        f"SELECT b.id FROM bookings b WHERE b.room_id = %s AND {OVERLAP} LIMIT 1",
        (room_id, end, start),
    )
    if conflict:
        raise ValueError("Phòng này đã có lịch trong khoảng ngày đã chọn.")

    booking_id = execute(
        """INSERT INTO bookings (room_id, guest_id, check_in, check_out, nightly_rate)
           VALUES (%s, %s, %s, %s, %s)""",
        (room_id, guest_id, start, end, room["nightly_rate"]),
    )
    get_db().commit()
    return booking_id


def change_status(booking_id, new_status, today):
    reference = fetch_one("SELECT room_id FROM bookings WHERE id = %s", (booking_id,))
    if reference is None:
        raise LookupError

    room_id = reference["room_id"]
    fetch_one("SELECT id FROM rooms WHERE id = %s FOR UPDATE", (room_id,))
    booking = fetch_one("SELECT * FROM bookings WHERE id = %s", (booking_id,))
    if new_status not in TRANSITIONS.get(booking["status"], ()):
        raise ValueError("Đơn đặt phòng đã thay đổi hoặc thao tác này chưa khả dụng.")

    end = booking["check_out"]
    if new_status == "checked_in":
        if not booking["check_in"] <= today < end:
            raise ValueError("Chỉ có thể nhận phòng trong kỳ lưu trú đã đặt.")
        occupied = fetch_one(
            "SELECT id FROM bookings WHERE room_id = %s AND status = 'checked_in' LIMIT 1",
            (room_id,),
        )
        if occupied:
            raise ValueError("Khách trước vẫn chưa trả phòng này.")
    if new_status == "checked_out" and today < end:
        # Trả sớm sẽ giải phóng những đêm còn lại, kỳ lưu trú tối thiểu một đêm.
        end = max(today, booking["check_in"] + timedelta(days=1))

    execute(
        "UPDATE bookings SET status = %s, check_out = %s WHERE id = %s",
        (new_status, end, booking_id),
    )
    get_db().commit()


def rooms_today(today):
    return fetch_all(
        """SELECT r.*,
               CASE
                 WHEN EXISTS (SELECT 1 FROM bookings b
                              WHERE b.room_id = r.id AND b.status = 'checked_in') THEN 'occupied'
                 WHEN EXISTS (SELECT 1 FROM bookings b WHERE b.room_id = r.id
                              AND b.status <> 'cancelled' AND b.check_in <= %s AND %s < b.check_out)
                      THEN 'reserved'
                 ELSE 'free'
               END AS state
           FROM rooms r ORDER BY r.number""",
        (today, today),
    )
