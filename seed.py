from datetime import timedelta

import click

from bookings import hotel_today
from db import execute, fetch_one, get_db


def seed_demo():
    """Thêm phòng, khách và đơn minh họa vào cơ sở dữ liệu trống."""
    existing = fetch_one("SELECT EXISTS(SELECT 1 FROM rooms) OR EXISTS(SELECT 1 FROM guests) AS found")
    if existing["found"]:
        raise click.ClickException("Demo data requires empty room and guest lists.")

    room_data = [
        ("101", "Standard", 650_000), ("102", "Standard", 650_000),
        ("103", "Standard", 700_000), ("201", "Deluxe", 950_000),
        ("202", "Deluxe", 950_000), ("203", "Deluxe", 1_050_000),
        ("301", "Suite", 1_450_000), ("302", "Suite", 1_650_000),
    ]
    guest_data = [
        "Nguyễn Minh Anh", "Trần Hoàng Nam", "Lê Thu Hà", "Phạm Quốc Huy",
        "Võ Khánh Linh", "Đặng Bảo Ngọc", "Hồ Đức Anh", "Bùi Ngọc Mai",
    ]
    room_ids = [
        execute("INSERT INTO rooms (number, room_type, nightly_rate) VALUES (%s, %s, %s)", room)
        for room in room_data
    ]
    guest_ids = [
        execute("INSERT INTO guests (name, phone, email) VALUES (%s, %s, %s)",
                (name, f"09000000{i:02d}", f"guest{i}@example.test"))
        for i, name in enumerate(guest_data, start=1)
    ]

    # Các ngày là độ lệch so với hôm nay để demo luôn có lượt nhận và trả phòng.
    sample_stays = [
        (0, -13, -10, "checked_out"), (2, -12, -8, "checked_out"),
        (3, -11, -8, "checked_out"), (5, -11, -9, "checked_out"),
        (7, -10, -7, "checked_out"), (1, -9, -6, "checked_out"),
        (4, -8, -6, "checked_out"), (6, -7, -4, "checked_out"),
        (2, -6, -2, "checked_out"), (5, -5, -3, "checked_out"),
        (7, -4, -1, "checked_out"), (0, -2, 0, "checked_in"),
        (1, -1, 2, "checked_in"), (3, -2, 2, "checked_in"),
        (2, 0, 2, "confirmed"), (4, 0, 3, "confirmed"),
        (6, 1, 3, "confirmed"), (5, 2, 4, "confirmed"),
        (7, 3, 5, "confirmed"), (6, 0, 2, "cancelled"),
    ]
    today = hotel_today()
    for index, (room, start, end, status) in enumerate(sample_stays):
        execute(
            """INSERT INTO bookings (room_id, guest_id, check_in, check_out, nightly_rate, status)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (room_ids[room], guest_ids[index % len(guest_ids)], today + timedelta(days=start),
             today + timedelta(days=end), room_data[room][2], status),
        )
    get_db().commit()
    click.echo("Created 8 rooms, 8 guests and 20 demo bookings.")
