# Nền tảng quản lý đơn hàng và tồn kho theo kiến trúc hướng dịch vụ

Đồ án môn **Các hệ thống phân tán** (Track E), Học viện Công nghệ Bưu chính Viễn thông.
Giảng viên hướng dẫn: Nguyễn Hà Thanh.

Đồ án là phần backend của một hệ thống bán hàng, tách thành ba dịch vụ độc lập. Khách chỉ gọi một địa chỉ duy nhất là Gateway. Hệ thống không có giao diện, dùng Postman để gửi request.

Các cơ chế phân tán chính:

- Dịch vụ tự báo danh khi khởi động, Gateway chia tải xoay vòng (Round-Robin).
- Một bản sao chết thì Gateway tự chuyển sang bản sao còn lại, khách không thấy lỗi.
- Hàng được giữ có thời hạn, hết hạn tự nhả; nhiều người mua cùng lúc không bán vượt tồn kho.
- Gửi lại cùng một đơn nhiều lần chỉ trừ tiền một lần, kể cả khi hệ thống sập giữa chừng.

## Thành viên

| Thành viên | Phụ trách | Thư mục |
|---|---|---|
| Võ Gia Huy | Module 1: Service Registry & API Gateway | [`module1_gateway`](module1_gateway/README.md) |
| Lê Quốc Huy | Module 2: Kho và giá (Inventory & Pricing) | [`module2_inventory`](module2_inventory/README.md) |
| Nguyễn Quang Huy | Module 3: Đặt hàng và thanh toán (Order & Payment) | [`module3_order`](module3_order/README.md) |

## Kiến trúc

```mermaid
flowchart LR
    C[Postman] --> G["Module 1: Gateway<br/>:8000"]
    G --> O["Module 3: Order<br/>:6001, :6002"]
    G --> I["Module 2: Inventory<br/>:5001, :5002"]
    O -- "giữ hàng, xác nhận" --> G
    O --> P[("payment.db")]
    I --> K[("inventory.db")]
```

Công nghệ: Python, FastAPI, Uvicorn, Requests, SQLite.

## Cài đặt

Cần có [Python](https://www.python.org/downloads/) 3.10 trở lên (khi cài trên Windows nhớ chọn **Add python.exe to PATH**), [Git](https://git-scm.com/downloads) và [Postman](https://www.postman.com/downloads/).

```powershell
git clone https://github.com/LeQuocHuy025/Cac_he_thong_phan_tan
cd Cac_he_thong_phan_tan
pip install -r module1_gateway/requirements.txt
```

Ba module dùng chung bộ thư viện nên chỉ cần cài một lần.

## Chạy cả hệ thống

### Windows

```powershell
.\module1_gateway\chay_demo_toan_he_thong.bat
```

Bấm một phím bất kỳ khi được hỏi. File này mở 5 cửa sổ Terminal: Gateway, hai bản sao Inventory và hai bản sao Order.

### macOS, Linux hoặc chạy tay

Mở 5 Terminal ở thư mục gốc của đồ án, mỗi Terminal chạy một dòng:

```bash
python module1_gateway/run.py --port 8000 --health-interval 5
python module2_inventory/run.py --port 5001 --ttl 60
python module2_inventory/run.py --port 5002 --ttl 60
python module3_order/run.py --port 6001
python module3_order/run.py --port 6002
```

Trên macOS/Linux, nếu không có lệnh `python` thì dùng `python3`.

### Kiểm tra đã chạy đúng

Đợi khoảng 10 giây rồi mở <http://127.0.0.1:8000/registry>. Kết quả đúng có đủ 4 địa chỉ:

```json
{
  "order": ["http://127.0.0.1:6001", "http://127.0.0.1:6002"],
  "inventory": ["http://127.0.0.1:5001", "http://127.0.0.1:5002"]
}
```

Muốn dừng thì đóng các cửa sổ Terminal, hoặc bấm `Ctrl+C` ở từng cửa sổ.

## Dữ liệu mẫu

Dữ liệu được tạo tự động ở lần chạy đầu tiên, không cần cài hay nạp cơ sở dữ liệu.

| Mã sản phẩm | Tên | Tồn kho | Giá (đồng) |
|---|---|---|---|
| SP001 | Bàn phím cơ | 10 | 500.000 |
| SP002 | Chuột không dây | 20 | 250.000 |
| SP003 | Tai nghe | 5 | 800.000 |
| SP004 | iPhone (hàng hiếm) | 1 | 20.000.000 |

| Tài khoản | Số dư (đồng) | Dùng để |
|---|---|---|
| KH001 | 100.000.000 | Mua hàng bình thường |
| KH002 | 100.000 | Thử trường hợp không đủ tiền |

Muốn đưa dữ liệu về ban đầu: dừng hệ thống, xoá hai thư mục `module2_inventory/data` và `module3_order/data`, rồi chạy lại.

## Test bằng Postman

Trong Postman chọn **Import**, mở file [`module1_gateway/postman_collection.json`](module1_gateway/postman_collection.json), rồi gửi các request sau:

| Request | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1.3 | Gửi một lần | Danh sách 4 bản sao đang chạy |
| 2.1 | Gửi nhiều lần | Header `X-Gateway-Target` luân phiên giữa 5001 và 5002 |
| 3.2 | Gửi 2 lần liên tiếp | Lần đầu `"duplicate": false`, lần sau `"duplicate": true` |
| 3.1 | Gửi sau bước trên | Số dư KH001 chỉ giảm 500.000 đồng |
| 2.1 | Đóng cửa sổ Inventory 5001 rồi gửi | Vẫn nhận 200, do 5002 trả lời |
| 4.2 | Đóng nốt Inventory 5002 rồi gửi | Nhận 503 kèm thông báo lỗi, Gateway vẫn chạy |

Request 3.2 dùng mã đơn cố định trong biến `checkout_uuid` của collection. Muốn đặt đơn mới thì đổi biến này sang một UUID khác.

Module 2 và Module 3 có collection riêng trong thư mục của từng module, với nhiều tình huống chi tiết hơn.

## Kiểm thử tự động

Các script này tự bật server trên cổng tạm và dùng dữ liệu tạm, nên không cần chạy hệ thống trước:

```bash
python module1_gateway/scripts/test_gateway.py       # riêng Module 1
python module1_gateway/scripts/test_integration.py   # ghép cả ba module
python module3_order/scripts/kiem_tra.py             # Module 3 với kho thật, có thử sập giữa chừng
```

Riêng Module 2 trên Windows: chạy `module2_inventory\chay_kiem_tra.bat`. File này xoá dữ liệu kho cũ và dùng cổng 5001, 5002, nên hãy dừng hệ thống trước.

## Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| `python` hoặc `pip` không được nhận ra | Cài lại Python, chọn **Add python.exe to PATH**, rồi mở lại Terminal |
| `No module named 'fastapi'` | Chạy `python -m pip install -r module1_gateway/requirements.txt` |
| Báo cổng đã được sử dụng (`address already in use`, `WinError 10048`) | Đóng các cửa sổ server cũ rồi chạy lại |
| Nhận 503 ngay sau khi khởi động | Đợi khoảng 10 giây để các dịch vụ báo danh với Gateway |
| Đặt hàng báo hết hàng (409) | Đưa dữ liệu về ban đầu theo mục [Dữ liệu mẫu](#dữ-liệu-mẫu) |
