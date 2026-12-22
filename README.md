# HotelHub v1.2

Website quản lý đặt phòng khách sạn dành cho lễ tân, chạy trên máy cá nhân để demo đồ án. Flask xử lý yêu cầu, Jinja2 render HTML và MySQL 8.4 lưu dữ liệu trong Docker.

- **Đăng nhập** dùng tài khoản lễ tân để truy cập các trang quản lý.
- **Tổng quan** hiển thị tình trạng phòng, lượt nhận và lượt trả trong ngày.
- **Phòng và khách hàng** cho phép thêm, sửa phòng và hồ sơ khách. Có thể tìm khách bằng tên hoặc số điện thoại.
- **Đặt phòng** tìm nhanh đơn theo mã, tên khách hoặc số điện thoại. Lễ tân có thể tìm phòng trống, tạo hoặc sửa đơn, nhận phòng, trả phòng và hủy đơn.
- **Thanh toán tại quầy** ghi nhận đủ tiền phòng bằng tiền mặt, chuyển khoản hoặc thẻ. Có thể ghi nhận lúc trả phòng hoặc sau đó.
- **Báo cáo** thống kê theo khoảng ngày, hiển thị tiền thực thu, hai biểu đồ Matplotlib và xuất CSV.

## Chạy trên Windows

Cần Python 3.12 và Docker Desktop đang chạy. Mở PowerShell tại thư mục dự án.

```powershell
Copy-Item .env.example .env
docker compose up -d --wait
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app seed
.\.venv\Scripts\python.exe -m flask --app app create-admin admin
.\.venv\Scripts\python.exe -m flask --app app run
```

Lệnh `create-admin admin` hỏi mật khẩu riêng từ 12 đến 128 ký tự. Mở `http://127.0.0.1:5000` và đăng nhập bằng tên `admin` và mật khẩu vừa nhập. Trên macOS hoặc Linux, dùng `cp .env.example .env`, `python3 -m venv .venv` và `.venv/bin/python` cho các lệnh tương ứng.

Nút hình mặt trăng hoặc mặt trời đổi giao diện sáng/tối. Trình duyệt ghi nhớ lựa chọn và dùng chế độ của thiết bị khi bạn chưa chọn.

Lệnh `seed` là tùy chọn cho lần chạy đầu và thêm 8 phòng, 8 khách, 20 đơn theo ngày hiện tại. Lần sau, chạy lại `docker compose up -d --wait` và lệnh Flask `run`.

Nếu đã có dữ liệu v1.2, chạy `create-admin admin` một lần để thêm bảng tài khoản vào MySQL hiện tại và tạo tài khoản lễ tân. Có thể chọn tên khác thay cho `admin`. Hãy khởi động lại Flask nếu ứng dụng đang chạy từ bản cũ.

Khi cập nhật từ bản chưa có thanh toán, chạy lệnh dưới đây với MySQL đang hoạt động để thêm bảng ghi nhận tiền thu vào volume hiện có.

```powershell
.\.venv\Scripts\python.exe -m flask --app app init-payments
```

MySQL nghe tại `127.0.0.1:3307` và dùng volume `hotelhub-v12_mysql-data`. Docker chạy `schema.sql`, `auth.sql` và `payments.sql` khi khởi tạo volume lần đầu. Lệnh `docker compose down` dừng MySQL và giữ dữ liệu trong volume. v1.2 dùng cơ sở dữ liệu riêng với HotelHub gốc. Tài khoản MySQL trong `.env.example` dành cho demo cục bộ.

## Dùng để thi vấn đáp

| Tệp | Phần cần giải thích |
| --- | --- |
| `app.py` | Flask nhận GET để mở trang, POST để lưu biểu mẫu, đọc MySQL và gửi dữ liệu vào Jinja2. |
| `db.py`, `schema.sql` | Kết nối MySQL và mô hình nghiệp vụ gồm `rooms`, `guests`, `bookings`. |
| `auth.py`, `auth.sql` | Tạo tài khoản, lưu mã băm mật khẩu và dùng session Flask để xác nhận đăng nhập. |
| `bookings.py` | Tính ngày bằng Python, kiểm tra trùng lịch, khóa phòng và cập nhật trạng thái đơn. |
| `payments.py`, `payments.sql` | Tính tiền phòng lúc trả, lưu một khoản thu cho mỗi đơn và cộng thực thu theo ngày thanh toán. |
| `reports.py` | Pandas gom các đêm phòng theo ngày và loại phòng. NumPy tính tỷ lệ đặt phòng, kể cả khi có 0 phòng. Matplotlib tạo biểu đồ PNG phía máy chủ. |
| `templates/`, `static/` | Jinja2 tái sử dụng bố cục, biểu tượng và trạng thái. CSS điều chỉnh bố cục theo màn hình. |

### Quy tắc đặt phòng

- Đơn mới có trạng thái **Đã đặt** và giữ phòng ngay. Luồng thông thường là **Đã đặt → Đang ở → Đã trả phòng**. Đơn **Đã đặt** cũng có thể chuyển sang **Đã hủy** để giải phóng lịch.
- Đơn **Đã đặt** có thể đổi ngày hoặc đổi phòng. Mã đơn và khách hàng giữ nguyên. Giữ cùng phòng thì giữ giá đã chốt, đổi phòng thì dùng giá hiện tại của phòng mới.
- Ngày trả phòng là mốc kết thúc kỳ lưu trú. Một đơn trả ngày 22 và một đơn nhận ngày 22 có thể dùng cùng phòng. Hai kỳ trùng nhau nếu `ngay_nhan_cu < ngay_tra_moi` và `ngay_tra_cu > ngay_nhan_moi`.
- Khi tạo hoặc sửa đơn, MySQL khóa các phòng liên quan bằng `FOR UPDATE`. Yêu cầu tiếp theo cho cùng phòng đợi giao dịch trước hoàn tất rồi kiểm tra lại lịch. Khi sửa, phép kiểm tra trùng lịch bỏ qua chính đơn đang sửa.
- Nhận phòng trong kỳ lưu trú đã đặt. Trả sớm cập nhật ngày trả và giải phóng các đêm còn lại, với tối thiểu một đêm.

### Cách đọc báo cáo

Mỗi đơn đóng góp một dòng cho mỗi đêm nằm trong khoảng báo cáo. Đơn đã hủy được bỏ qua. Tỷ lệ mỗi ngày bằng số đêm phòng đã đặt chia cho số phòng hiện có. Giá trị đặt phòng cộng giá từng đêm theo đơn và có thể bao gồm lịch đặt tương lai. Thực thu tại quầy cộng các khoản đã ghi nhận theo ngày thanh toán. File CSV chứa ngày, số đêm, giá trị đặt phòng tính bằng VNĐ và tỷ lệ tính theo phần trăm.

### Kịch bản demo

1. Đăng nhập, mở Tổng quan và xem khách sắp đến.
2. Tạo đơn từ hôm nay đến ngày mai cho một phòng còn trống. Tìm lại cùng khoảng ngày để thấy phòng vừa đặt đã rời danh sách phòng trống.
3. Nhận phòng cho đơn mới. Dùng đơn mẫu phòng 101 để demo trả phòng đến hạn.
4. Mở Báo cáo, đổi khoảng ngày và tải CSV. Mở `reports.py` để chỉ ra các bước xử lý Pandas, NumPy và Matplotlib.
