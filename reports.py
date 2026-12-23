from datetime import timedelta
from io import BytesIO

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, PercentFormatter, StrMethodFormatter

from db import fetch_all, fetch_one


def build_report(start, end):
    room_count = fetch_one("SELECT COUNT(*) AS total FROM rooms")["total"]
    # Cộng một ngày để kỳ báo cáo tính cả ngày kết thúc mà người dùng chọn.
    end_exclusive = end + timedelta(days=1)
    stays = fetch_all(
        """SELECT b.check_in, b.check_out, b.nightly_rate, r.room_type
           FROM bookings b JOIN rooms r ON r.id = b.room_id
           WHERE b.status <> 'cancelled' AND b.check_in < %s AND b.check_out > %s""",
        (end_exclusive, start),
    )

    # Mỗi dòng trong bảng phân tích là một đêm phòng nằm trong kỳ báo cáo.
    nights = []
    for stay in stays:
        day = max(start, stay["check_in"])
        last_day = min(end_exclusive, stay["check_out"])
        while day < last_day:
            nights.append((pd.Timestamp(day), stay["room_type"], stay["nightly_rate"]))
            day += timedelta(days=1)

    frame = pd.DataFrame(nights, columns=["date", "room_type", "value"])
    calendar = pd.date_range(start, end, name="date")
    # Pandas nhóm số đêm và tiền theo ngày, rồi thêm các ngày không có đơn với giá trị 0.
    daily = frame.groupby("date").agg(nights=("value", "size"), value=("value", "sum"))
    daily = daily.reindex(calendar, fill_value=0).astype("int64")
    # Tổng giá trị theo loại phòng dùng cho biểu đồ cột.
    by_type = frame.groupby("room_type")["value"].sum().sort_values()

    # Tỷ lệ mỗi ngày bằng số đêm đã đặt chia tổng số phòng rồi nhân 100.
    # NumPy giữ giá trị 0 khi khách sạn chưa có phòng để tránh chia cho 0.
    booked = daily["nights"].to_numpy()
    daily["occupancy"] = np.divide(
        booked * 100.0, room_count, out=np.zeros(len(daily)), where=room_count > 0
    )
    return daily, by_type


def render_chart(kind, daily, by_type, *, dark=False):
    label_color = "#b5c9bd" if dark else "#526058"
    grid_color = "#354b3d" if dark else "#e9eee8"
    line_color = "#8fd8ae" if dark else "#23704f"
    area_color = "#2a4b3a" if dark else "#deefe5"
    bar_color = "#6bbb91" if dark else "#398563"

    figure = Figure(figsize=(6.6, 3.1), layout="constrained", facecolor="none")
    axis = figure.subplots()
    axis.set_facecolor("none")
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.spines["bottom"].set_color(grid_color)
    axis.tick_params(colors=label_color, length=0, pad=8)
    axis.set_axisbelow(True)

    if kind == "occupancy":
        days = daily.index
        positions = np.unique(np.linspace(0, len(days) - 1, min(5, len(days)), dtype=int))
        axis.plot(days, daily["occupancy"], color=line_color, linewidth=2.7, marker="o" if len(days) == 1 else None)
        axis.fill_between(days, daily["occupancy"], color=area_color)
        axis.set_xticks(days[positions], days[positions].strftime("%d/%m"))
        axis.set_ylim(0, 105)
        axis.set_yticks([0, 25, 50, 75, 100])
        axis.yaxis.set_major_formatter(PercentFormatter(xmax=100))
        axis.grid(axis="y", color=grid_color)
    elif by_type.empty:
        axis.set_axis_off()
        axis.text(0.5, 0.5, "Chưa có dữ liệu", ha="center", va="center", color=label_color)
    else:
        axis.barh(by_type.index, by_type.to_numpy(dtype=float) / 1_000_000, color=bar_color, height=0.55)
        axis.xaxis.set_major_locator(MaxNLocator(nbins=4))
        axis.xaxis.set_major_formatter(StrMethodFormatter("{x:g}"))
        axis.set_xlabel("Triệu đồng", color=label_color)
        axis.grid(axis="x", color=grid_color)

    # Matplotlib vẽ PNG trong bộ nhớ để Flask trả ảnh trực tiếp cho trình duyệt.
    image = BytesIO()
    FigureCanvasAgg(figure).print_png(image)
    image.seek(0)
    return image
