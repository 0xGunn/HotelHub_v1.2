import os
from datetime import date, timedelta
from pathlib import Path
from secrets import token_hex

from dotenv import load_dotenv
from flask import Flask, Response, abort, flash, redirect, render_template, request, send_file, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from pymysql.err import IntegrityError

from auth import auth, create_admin
from bookings import (
    BOOKING_DETAILS, BOOKING_TABLES, STATUSES, available_rooms, booking_filters,
    change_status, create_booking, edit_booking, hotel_today, rooms_today, stay_dates,
)
from db import close_db, execute, fetch_all, fetch_one, get_db
from payments import PAYMENT_METHODS, collected_total, init_payments, payment_bill, record_payment
from reports import build_report, render_chart
from seed import seed_demo


load_dotenv(Path(__file__).with_name(".env"))
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or token_hex(32),
    SESSION_COOKIE_NAME="hotelhub_session",
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    SESSION_REFRESH_EACH_REQUEST=False,
    MAX_CONTENT_LENGTH=16 * 1024,
    TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"],
)
app.register_blueprint(auth)
# Flask-WTF kiểm tra mã CSRF của các biểu mẫu gửi bằng POST.
CSRFProtect(app)
app.teardown_appcontext(close_db)
app.cli.command("seed")(seed_demo)
app.cli.command("create-admin")(create_admin)
app.cli.command("init-payments")(init_payments)

ROOM_IMAGES = {
    "Standard": "rooms/standard.webp",
    "Deluxe": "rooms/deluxe.webp",
    "Suite": "rooms/suite.webp",
}
ROOM_TYPES = tuple(ROOM_IMAGES)
ROOM_STATES = {"free": "Còn trống", "reserved": "Đã giữ", "occupied": "Đang ở"}
app.jinja_env.globals.update(statuses=STATUSES, room_states=ROOM_STATES, payment_methods=PAYMENT_METHODS)


@app.template_filter("vnd")
def vnd(value):
    return f"{int(value):,}".replace(",", ".") + " ₫"


@app.template_filter("day")
def format_day(value):
    return value.strftime("%d/%m/%Y")


@app.template_filter("code")
def booking_code(booking_id):
    return f"HH-{booking_id:04d}"


@app.errorhandler(404)
def missing_page(_error):
    return render_template("error.html", message="Không tìm thấy trang hoặc dữ liệu này."), 404


@app.errorhandler(CSRFError)
def expired_form(_error):
    message = "Phiên biểu mẫu đã hết hạn. Hãy mở lại trang và thử lại."
    if request.endpoint == "auth.login":
        flash(message, "error")
        return render_template("login.html", username=""), 400
    return render_template("error.html", message=message), 400


@app.get("/")
def dashboard():
    today = hotel_today()
    rooms = rooms_today(today)
    arrivals = fetch_one(
        "SELECT COUNT(*) AS total FROM bookings WHERE check_in = %s AND status = 'confirmed'",
        (today,),
    )["total"]
    departures = fetch_one(
        "SELECT COUNT(*) AS total FROM bookings WHERE check_out <= %s AND status = 'checked_in'",
        (today,),
    )["total"]
    upcoming = fetch_all(
        BOOKING_DETAILS + " WHERE b.check_in >= %s AND b.status = 'confirmed' ORDER BY b.check_in, b.id LIMIT 5",
        (today,),
    )
    counts = {state: sum(room["state"] == state for room in rooms) for state in ROOM_STATES}
    return render_template(
        "dashboard.html", today=today, counts=counts, room_count=len(rooms),
        arrivals=arrivals, departures=departures, upcoming=upcoming,
    )


@app.get("/rooms")
def room_list():
    room_groups = {}
    for room in rooms_today(hotel_today()):
        room_groups.setdefault(room["room_type"], []).append(room)
    return render_template("rooms.html", room_groups=room_groups, room_images=ROOM_IMAGES)


@app.route("/rooms/new", methods=["GET", "POST"])
@app.route("/rooms/<int:room_id>/edit", methods=["GET", "POST"])
def room_form(room_id=None):
    room = {}
    if room_id is not None:
        room = fetch_one("SELECT * FROM rooms WHERE id = %s", (room_id,))
        if room is None:
            abort(404)

    if request.method == "POST":
        room = {key: request.form.get(key, "").strip() for key in ("number", "room_type", "nightly_rate")}
        try:
            if not 1 <= len(room["number"]) <= 12 or room["room_type"] not in ROOM_TYPES:
                raise ValueError("Hãy nhập số phòng hợp lệ và chọn loại phòng.")
            try:
                rate = int(room["nightly_rate"])
            except ValueError:
                rate = 0
            if not 1 <= rate <= 100_000_000:
                raise ValueError("Giá mỗi đêm phải từ 1 đến 100.000.000 đồng.")
            values = (room["number"], room["room_type"], rate)
            if room_id is None:
                execute("INSERT INTO rooms (number, room_type, nightly_rate) VALUES (%s, %s, %s)", values)
            else:
                execute("UPDATE rooms SET number = %s, room_type = %s, nightly_rate = %s WHERE id = %s", (*values, room_id))
            get_db().commit()
        except ValueError as error:
            flash(str(error), "error")
        except IntegrityError as error:
            if error.args[0] != 1062:
                raise
            flash("Số phòng này đã tồn tại.", "error")
        else:
            flash("Đã lưu thông tin phòng.", "success")
            return redirect(url_for("room_list"))

    return render_template("room_form.html", room=room, room_id=room_id, room_types=ROOM_TYPES)


@app.get("/guests")
def guest_list():
    search = request.args.get("q", "").strip()[:120]
    guests = fetch_all(
        """SELECT * FROM guests
           WHERE LOCATE(%s, name) > 0 OR LOCATE(%s, phone) > 0
           ORDER BY name, id""",
        (search, search),
    )
    return render_template("guests.html", guests=guests, search=search)


@app.route("/guests/new", methods=["GET", "POST"])
@app.route("/guests/<int:guest_id>/edit", methods=["GET", "POST"])
def guest_form(guest_id=None):
    guest = {}
    if guest_id is not None:
        guest = fetch_one("SELECT * FROM guests WHERE id = %s", (guest_id,))
        if guest is None:
            abort(404)

    if request.method == "POST":
        guest = {key: request.form.get(key, "").strip() for key in ("name", "phone", "email")}
        name, phone, email = guest.values()
        if not 1 <= len(name) <= 100 or not 1 <= len(phone) <= 25:
            flash("Hãy nhập tên và số điện thoại hợp lệ.", "error")
        elif len(email) > 120 or (email and (email.count("@") != 1 or " " in email or email.startswith("@") or email.endswith("@"))):
            flash("Hãy nhập email hợp lệ.", "error")
        else:
            values = (name, phone, email or None)
            if guest_id is None:
                execute("INSERT INTO guests (name, phone, email) VALUES (%s, %s, %s)", values)
            else:
                execute("UPDATE guests SET name = %s, phone = %s, email = %s WHERE id = %s", (*values, guest_id))
            get_db().commit()
            flash("Đã lưu thông tin khách hàng.", "success")
            return redirect(url_for("guest_list"))

    return render_template("guest_form.html", guest=guest, guest_id=guest_id)


def booking_list_args():
    # Giữ từ khóa, trạng thái và số trang khi quay lại danh sách sau khi xử lý đơn.
    status = request.args.get("status")
    return {
        "status": status if status in STATUSES else None,
        "q": request.args.get("q", "").strip()[:100] or None,
        "page": request.args.get("page", type=int),
    }


@app.get("/bookings")
def booking_list():
    args = booking_list_args()
    status, search = args["status"], args["q"]
    where, params = booking_filters(status, search)
    # Đếm và lấy dữ liệu với cùng điều kiện lọc để phân trang đúng kết quả.
    total = fetch_one("SELECT COUNT(*) AS total" + BOOKING_TABLES + where, params)["total"]

    per_page = 10
    page_count = max(1, (total + per_page - 1) // per_page)
    requested_page = args["page"] or 1
    page = min(max(requested_page, 1), page_count)
    offset = (page - 1) * per_page
    bookings = fetch_all(
        BOOKING_DETAILS + where + " ORDER BY b.id DESC LIMIT %s OFFSET %s",
        (*params, per_page, offset),
    )
    return render_template(
        "bookings.html", bookings=bookings, status=status, search=search, today=hotel_today(),
        page=page, page_count=page_count, offset=offset, total=total,
    )


@app.route("/bookings/new", methods=["GET", "POST"])
@app.route("/bookings/<int:booking_id>/edit", methods=["GET", "POST"])
def booking_form(booking_id=None):
    # Tạo và sửa đơn dùng chung biểu mẫu. Có mã đơn thì lấy dữ liệu cũ để điền sẵn.
    booking = None
    list_args = booking_list_args()
    back_url = url_for("booking_list", **list_args)
    if booking_id is not None:
        booking = fetch_one(BOOKING_DETAILS + " WHERE b.id = %s", (booking_id,))
        if booking is None:
            abort(404)
        if booking["status"] != "confirmed":
            flash("Chỉ có thể sửa đơn đang ở trạng thái Đã đặt.", "error")
            return redirect(back_url)

    today = hotel_today()
    is_post = request.method == "POST"
    # POST lấy ngày trực tiếp từ biểu mẫu. GET dùng ngày trên URL khi tìm phòng.
    data = request.form if is_post else request.args
    saved_guest = data.get("guest_id", type=int)
    saved_room = data.get("room_id", type=int)
    if not is_post and saved_room is None and booking:
        saved_room = booking["room_id"]
    dates_requested = is_post or "check_in" in data or "check_out" in data
    if not dates_requested:
        start = booking["check_in"] if booking else today
        end = booking["check_out"] if booking else today + timedelta(days=1)
        data = {"check_in": start.isoformat(), "check_out": end.isoformat()}

    rooms = []
    stay = None
    try:
        stay = stay_dates(data, today)
        if is_post:
            if data.get("intent") == "search":
                # Chuyển sang GET để tải danh sách phòng trống trước bước lưu đơn.
                return redirect(url_for(
                    "booking_form", booking_id=booking_id,
                    check_in=stay[0].isoformat(), check_out=stay[1].isoformat(),
                    room_id=saved_room, guest_id=saved_guest, **list_args,
                ), code=303)
            if booking:
                edit_booking(booking_id, saved_room, *stay)
                flash(f"Đã lưu thay đổi cho đơn {booking_code(booking_id)}.", "success")
            else:
                new_id = create_booking(saved_room, saved_guest, *stay)
                flash(f"Đã tạo đơn {booking_code(new_id)}.", "success")
            return redirect(back_url)
    except LookupError:
        abort(404)
    except ValueError as error:
        if is_post:
            get_db().rollback()
        if dates_requested:
            flash(str(error), "error")

    if stay:
        rooms = available_rooms(*stay, booking_id=booking_id)
    guests = [] if booking else fetch_all("SELECT id, name, phone FROM guests ORDER BY name, id")
    return render_template(
        "booking_form.html", rooms=rooms, guests=guests, data=data, today=today,
        stay=stay, saved_guest=saved_guest, saved_room=saved_room,
        booking=booking, back_url=back_url,
    )


@app.post("/bookings/<int:booking_id>/status")
def booking_status(booking_id):
    status = request.form.get("status", "")
    try:
        change_status(booking_id, status, hotel_today())
    except LookupError:
        abort(404)
    except ValueError as error:
        get_db().rollback()
        flash(str(error), "error")
    else:
        flash(f"Đã cập nhật đơn {booking_code(booking_id)}.", "success")
    return redirect(url_for("booking_list", **booking_list_args()))


@app.route("/bookings/<int:booking_id>/payment", methods=["GET", "POST"])
def booking_payment(booking_id):
    list_args = booking_list_args()
    back_url = url_for("booking_list", **list_args)
    booking = fetch_one(BOOKING_DETAILS + " WHERE b.id = %s", (booking_id,))
    if booking is None:
        abort(404)
    if booking["status"] not in {"checked_in", "checked_out"}:
        flash("Chỉ ghi nhận thanh toán cho khách đang ở hoặc đã trả phòng.", "error")
        return redirect(back_url)

    today = hotel_today()
    if request.method == "POST":
        try:
            record_payment(booking_id, request.form.get("method"), request.form.get("amount", type=int), today)
        except LookupError:
            abort(404)
        except ValueError as error:
            get_db().rollback()
            flash(str(error), "error")
            return redirect(url_for("booking_payment", booking_id=booking_id, **list_args), code=303)
        flash(f"Đã ghi nhận thanh toán cho đơn {booking_code(booking_id)}.", "success")
        return redirect(back_url, code=303)

    end, nights, amount = payment_bill(booking, today)
    return render_template(
        "payment_form.html", booking=booking, end=end, nights=nights, amount=amount,
        back_url=back_url, status_url=url_for("booking_status", booking_id=booking_id, **list_args),
    )


def report_dates():
    today = hotel_today()
    default = (today - timedelta(days=13), today)
    start_text = request.args.get("start", default[0].isoformat())
    end_text = request.args.get("end", default[1].isoformat())
    try:
        start = date.fromisoformat(start_text)
        end = date.fromisoformat(end_text)
        if not 0 <= (end - start).days < 366 or end == date.max:
            raise ValueError
    except ValueError:
        flash("Chọn khoảng báo cáo từ 1 đến 366 ngày. Đang hiển thị 14 ngày gần nhất.", "error")
        return default
    return start, end


@app.get("/reports")
def report_view():
    start, end = report_dates()
    daily, _ = build_report(start, end)
    return render_template(
        "reports.html", start=start, end=end, nights=daily["nights"].sum(),
        occupancy=daily["occupancy"].mean(), value=daily["value"].sum(),
        collected=collected_total(start, end),
    )


@app.get("/reports/<kind>.png")
def report_chart(kind):
    if kind not in {"occupancy", "value"}:
        abort(404)
    daily, by_type = build_report(*report_dates())
    dark = request.args.get("theme") == "dark"
    return send_file(render_chart(kind, daily, by_type, dark=dark), mimetype="image/png", max_age=0)


@app.get("/reports/download.csv")
def report_csv():
    daily, _ = build_report(*report_dates())
    csv = daily.to_csv(float_format="%.2f").encode("utf-8-sig")
    return Response(csv, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=hotelhub-report.csv"})
