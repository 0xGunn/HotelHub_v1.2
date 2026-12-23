from pathlib import Path

import click

from bookings import checkout_date, lock_booking, lock_room, set_booking_status
from db import execute, fetch_one, get_db


PAYMENT_METHODS = {
    "cash": "Tiền mặt",
    "transfer": "Chuyển khoản",
    "card": "Thẻ",
}


def init_payments():
    """Add the payment table to an existing HotelHub database."""
    execute(Path(__file__).with_name("payments.sql").read_text(encoding="utf-8"))
    click.echo("Payment table is ready.")


def payment_bill(booking, today):
    # Khách đang ở dùng ngày trả tính tại quầy. Đơn đã trả dùng ngày trả đã lưu.
    end = checkout_date(booking, today) if booking["status"] == "checked_in" else booking["check_out"]
    nights = (end - booking["check_in"]).days
    return end, nights, nights * booking["nightly_rate"]


def record_payment(booking_id, method, expected_amount, today):
    if method not in PAYMENT_METHODS:
        raise ValueError("Hãy chọn phương thức thanh toán.")

    # Hai yêu cầu thu tiền cho cùng đơn phải chờ nhau trước khi kiểm tra khoản thu.
    booking = lock_booking(booking_id)
    if booking["status"] not in {"checked_in", "checked_out"}:
        raise ValueError("Chỉ ghi nhận thanh toán cho khách đang ở hoặc đã trả phòng.")
    if fetch_one("SELECT booking_id FROM booking_payments WHERE booking_id = %s", (booking_id,)):
        raise ValueError("Đơn này đã được ghi nhận thanh toán.")

    # Tính lại tiền phòng và đối chiếu với số tiền lễ tân vừa xem trên màn hình.
    end, _, amount = payment_bill(booking, today)
    if amount != expected_amount:
        raise ValueError("Tiền phòng đã thay đổi. Hãy kiểm tra lại số tiền trước khi ghi nhận.")

    # Lưu khoản thu và cập nhật trả phòng trong cùng một giao dịch.
    if booking["status"] == "checked_in":
        lock_room(booking["room_id"])
        set_booking_status(booking_id, "checked_out", end)
    execute(
        "INSERT INTO booking_payments (booking_id, amount, method, paid_on) VALUES (%s, %s, %s, %s)",
        (booking_id, amount, method, today),
    )
    get_db().commit()


def collected_total(start, end):
    # Thực thu được cộng theo ngày thanh toán. Giá trị đặt phòng được tính theo đêm ở.
    return fetch_one(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM booking_payments WHERE paid_on BETWEEN %s AND %s",
        (start, end),
    )["total"]
