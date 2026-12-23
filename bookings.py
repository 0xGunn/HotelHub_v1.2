import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from db import execute, fetch_all, fetch_one, get_db


STATUSES = {
    "confirmed": "Đã đặt",
    "checked_in": "Đang ở",
    "checked_out": "Đã trả phòng",
    "cancelled": "Đã hủy",
}

# Mỗi trạng thái chỉ cho phép các thao tác được liệt kê trong bảng này.
TRANSITIONS = {
    "confirmed": {"checked_in", "cancelled"},
    "checked_in": {"checked_out"},
}

BOOKING_TABLES = """
    FROM bookings b
    JOIN rooms r ON r.id = b.room_id
    JOIN guests g ON g.id = b.guest_id
    LEFT JOIN booking_payments p ON p.booking_id = b.id
"""

BOOKING_DETAILS = """
    SELECT b.*, r.number, g.name AS guest_name,
           DATEDIFF(b.check_out, b.check_in) * b.nightly_rate AS total,
           p.amount AS paid_amount, p.method AS payment_method, p.paid_on
""" + BOOKING_TABLES

# Ngày trả phòng là mốc kết thúc. Khách cũ trả ngày 22 thì khách mới có thể nhận ngày 22.
OVERLAP = "b.check_in < %s AND b.check_out > %s AND b.status <> 'cancelled'"


def hotel_today():
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def booking_filters(status, search):
    filters = []
    params = []
    if status:
        filters.append("b.status = %s")
        params.append(status)
    if search:
        # Đổi mã hiển thị như HH-0027 về ID số trước khi tìm trong MySQL.
        code = re.fullmatch(r"(?:hh-)?([0-9]{1,10})", search, re.IGNORECASE)
        booking_id = int(code[1]) if code else None
        # Giữ nguyên ký tự đặc biệt trong tên và bỏ dấu phân cách khi so số điện thoại.
        name_pattern = "%" + search.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        digits = re.sub(r"[+().\s-]", "", search)
        phone = digits if re.fullmatch(r"[0-9]+", digits) else None
        filters.append("""(b.id = %s OR g.name LIKE %s ESCAPE '!' OR LOCATE(%s, g.phone) > 0
                           OR LOCATE(%s, REGEXP_REPLACE(g.phone, '[^0-9]', '')) > 0)""")
        params.extend((booking_id, name_pattern, search, phone))
    where = " WHERE " + " AND ".join(filters) if filters else ""
    return where, params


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


def overlap_filter(start, end, booking_id=None):
    if booking_id is None:
        return OVERLAP, (end, start)
    # Khi sửa đơn, bỏ qua lịch của chính đơn đó để có thể giữ nguyên phòng.
    return OVERLAP + " AND b.id <> %s", (end, start, booking_id)


def available_rooms(start, end, booking_id=None):
    overlap, params = overlap_filter(start, end, booking_id)
    return fetch_all(
        f"""SELECT r.* FROM rooms r
            WHERE NOT EXISTS (
                SELECT 1 FROM bookings b WHERE b.room_id = r.id AND {overlap}
            ) ORDER BY r.number""",
        params,
    )


def lock_room(room_id):
    room = fetch_one("SELECT * FROM rooms WHERE id = %s FOR UPDATE", (room_id,))
    if room is None:
        raise ValueError("Hãy chọn một phòng.")
    return room


def lock_booking(booking_id):
    booking = fetch_one("SELECT * FROM bookings WHERE id = %s FOR UPDATE", (booking_id,))
    if booking is None:
        raise LookupError
    return booking


def require_room_available(room_id, start, end, booking_id=None):
    overlap, params = overlap_filter(start, end, booking_id)
    conflict = fetch_one(
        f"SELECT b.id FROM bookings b WHERE b.room_id = %s AND {overlap} LIMIT 1",
        (room_id, *params),
    )
    if conflict:
        raise ValueError("Phòng này đã có lịch trong khoảng ngày đã chọn.")


def create_booking(room_id, guest_id, start, end):
    # Khóa phòng trước khi kiểm tra trùng lịch và giữ khóa đến khi lưu xong.
    room = lock_room(room_id)
    if not fetch_one("SELECT id FROM guests WHERE id = %s", (guest_id,)):
        raise ValueError("Hãy chọn một khách hàng.")
    require_room_available(room_id, start, end)

    # Chép giá hiện tại vào đơn để bảng giá thay đổi sau này vẫn giữ được giá đã chốt.
    booking_id = execute(
        """INSERT INTO bookings (room_id, guest_id, check_in, check_out, nightly_rate)
           VALUES (%s, %s, %s, %s, %s)""",
        (room_id, guest_id, start, end, room["nightly_rate"]),
    )
    get_db().commit()
    return booking_id


def edit_booking(booking_id, room_id, start, end):
    booking = lock_booking(booking_id)
    if booking["status"] != "confirmed":
        raise ValueError("Chỉ có thể sửa đơn đang ở trạng thái Đã đặt.")
    if room_id is None:
        raise ValueError("Hãy chọn một phòng.")

    # Khóa phòng cũ và phòng mới theo ID tăng dần để hai giao dịch dùng cùng thứ tự khóa.
    old_room_id = booking["room_id"]
    rooms = {locked_id: lock_room(locked_id) for locked_id in sorted({old_room_id, room_id})}
    require_room_available(room_id, start, end, booking_id)
    # Giữ giá đã chốt nếu ở cùng phòng. Đổi phòng thì lấy giá của phòng mới.
    rate = booking["nightly_rate"] if room_id == old_room_id else rooms[room_id]["nightly_rate"]
    execute(
        """UPDATE bookings SET room_id = %s, check_in = %s, check_out = %s, nightly_rate = %s
           WHERE id = %s""",
        (room_id, start, end, rate, booking_id),
    )
    get_db().commit()


def checkout_date(booking, today):
    # Trả sớm sẽ giải phóng những đêm còn lại, kỳ lưu trú tối thiểu một đêm.
    return min(booking["check_out"], max(today, booking["check_in"] + timedelta(days=1)))


def set_booking_status(booking_id, status, end):
    execute(
        "UPDATE bookings SET status = %s, check_out = %s WHERE id = %s",
        (status, end, booking_id),
    )


def change_status(booking_id, new_status, today):
    booking = lock_booking(booking_id)
    if new_status not in TRANSITIONS.get(booking["status"], ()):
        raise ValueError("Đơn đặt phòng đã thay đổi hoặc thao tác này chưa khả dụng.")
    room_id = booking["room_id"]
    lock_room(room_id)

    end = booking["check_out"]
    if new_status == "checked_in":
        if not booking["check_in"] <= today < end:
            raise ValueError("Chỉ có thể nhận phòng trong kỳ lưu trú đã đặt.")
        # Kiểm tra cả khách đang ở quá hạn để tránh nhận hai khách vào cùng phòng.
        occupied = fetch_one(
            "SELECT id FROM bookings WHERE room_id = %s AND status = 'checked_in' LIMIT 1",
            (room_id,),
        )
        if occupied:
            raise ValueError("Khách trước vẫn chưa trả phòng này.")
    if new_status == "checked_out":
        end = checkout_date(booking, today)

    set_booking_status(booking_id, new_status, end)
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
