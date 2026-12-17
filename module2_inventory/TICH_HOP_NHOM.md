# Hợp đồng ghép Module 2 (Inventory & Pricing) với Module 1 và Module 3

Gửi Võ Gia Huy (Module 1) và Nguyễn Quang Huy (Module 3). Đây là những gì Module 2 gửi đi và nhận vào.

## 1. Gửi Võ Gia Huy (Gateway + Registry)

### Module 2 báo danh như thế nào
Mỗi bản sao (5001, 5002) khi khởi động tự gọi:

```
POST http://<IP Gateway>:8000/register
Content-Type: application/json

{
  "service_name": "inventory",
  "name": "inventory",
  "ip": "127.0.0.1",
  "host": "127.0.0.1",
  "port": 5001,
  "address": "127.0.0.1:5001",
  "url": "http://127.0.0.1:5001",
  "instance_id": "LAPTOP:5001-ab12"
}
```

- Gửi nhiều kiểu tên trường, Registry đọc trường nào cũng được (`service_name` + `ip` + `port` là đủ).
- Nếu Gateway chưa bật, Module 2 **thử lại mỗi 5 giây cho tới khi được**, nên bật bên nào trước cũng được.
- Gateway không ở `127.0.0.1:8000` thì Module 2 chạy thêm `--gateway http://IP:PORT`.

### Cần Gateway làm
1. **Định tuyến theo đoạn đầu đường dẫn:** request bắt đầu bằng `/inventory` thì chuyển cho service `inventory`. Mọi API của Module 2 đều có dạng `/inventory/...` (bảng ở mục 3).
2. **Chuyển nguyên đường dẫn** xuống node, ví dụ `GET /inventory/SP001` thành `GET http://127.0.0.1:5001/inventory/SP001`. (Nếu Gateway cắt bỏ chữ `/inventory`, Module 2 vẫn nhận được `/reserve`, `/price/...`, `/` nhưng không nhận được `/SP001`, nên chuyển nguyên là tốt nhất.)
3. **Chuyển kèm header**, nhất là `Idempotency-Key` cho `/checkout` của Module 3.
4. **Không thêm trùng node** khi một node báo danh lại (so theo `url`).
5. **Node chết thì gỡ khỏi danh sách và thử node kế tiếp**, hết node mới trả 503. Như vậy tắt 1 bản sao Inventory thì client không thấy lỗi. Node bật lại sẽ tự báo danh lại.
6. **Xử lý được nhiều request cùng lúc.** Khi Postman gọi `/checkout`, Gateway đang chờ Module 3, mà Module 3 lại gọi ngược qua Gateway sang Module 2. Nếu Gateway chỉ xử lý 1 request một lúc sẽ bị treo.
   - Flask: mặc định `threaded=True` là được.
   - FastAPI: nếu dùng `async def` thì không gọi `requests` trực tiếp (bị chặn). Dùng `def` thường, hoặc `httpx.AsyncClient`.

## 2. Gửi Nguyễn Quang Huy (Order Orchestrator + Payment)

Module 3 gọi Module 2 **qua Gateway** (không gọi thẳng 5001/5002), ví dụ `http://127.0.0.1:8000/inventory/reserve`.

### Luồng /checkout
1. **Giữ hàng**
   ```
   POST /inventory/reserve
   {"sku": "SP001", "quantity": 2, "order_id": "<chính mã Idempotency-Key UUID>"}
   ```
   - `201`: giữ thành công. Lấy `reservation_id` và `total_price` (số tiền cần trừ, đã tính chiết khấu).
   - `200`: cùng `order_id` đã giữ từ trước (client retry), trả lại đúng phiếu cũ, không giữ thêm.
   - `409`: không đủ hàng. `404`: mã sản phẩm sai.
2. **Trừ tiền** (phần của Module 3, bảng `processed_payments`).
3. **Trừ tiền thành công:** `POST /inventory/reserve/{reservation_id}/confirm`
   - `200`: phiếu thành `PAID`, kho gốc bị trừ. Gọi lại nhiều lần vẫn 200, không trừ kho lần 2.
   - `410`: phiếu đã hết hạn TTL (Module 3 xử lý quá lâu), hàng đã nhả. Module 3 nên hoàn tiền / báo lỗi.
4. **Trừ tiền thất bại:** `POST /inventory/reserve/{reservation_id}/cancel` để nhả hàng ngay. Không gọi cũng được, sau TTL hàng tự nhả.

### Chịu lỗi
Mọi lời gọi sang Module 2 cần `try/except` + `timeout`. Gateway hoặc Kho không phản hồi thì trả `503`.

Gợi ý: dùng **chính Idempotency-Key làm `order_id`** khi giữ hàng. Client retry thì cả 2 phía cùng luỹ đẳng: Module 3 không trừ tiền lần 2, Module 2 không giữ hàng lần 2.

## 3. Danh sách API của Module 2

| Method | Qua Gateway | Việc |
|---|---|---|
| GET | `/inventory` | Danh sách kho: stock, reserved, available |
| GET | `/inventory/{sku}` | 1 sản phẩm |
| GET | `/inventory/price/{sku}?quantity=5` | Báo giá có chiết khấu |
| POST | `/inventory/reserve` | Giữ hàng (TTL mặc định 3 phút) |
| GET | `/inventory/reserve/{id}` | Xem phiếu: HELD / PAID / EXPIRED / CANCELLED |
| POST | `/inventory/reserve/{id}/confirm` | Xác nhận đã thanh toán |
| POST | `/inventory/reserve/{id}/cancel` | Huỷ giữ hàng |
| GET | `/inventory/health` | Kiểm tra node còn sống |

Gọi thẳng vào node (không qua Gateway) thì bỏ chữ `/inventory` ở các dòng price/reserve/health, ví dụ `POST http://127.0.0.1:5001/reserve`. Cả hai kiểu đều chạy.

## 4. Chạy chung trên nhiều máy
- 2 bản sao Inventory phải chạy **cùng 1 máy** (dùng chung 1 file database).
- Gateway ở máy khác thì Module 2 chạy: `python run.py --port 5001 --gateway http://<IP Gateway>:8000 --advertise-host auto` (tương tự 5002). `auto` = tự lấy IP LAN của máy để Gateway gọi ngược về được.
- Nhớ cho phép Python qua Windows Firewall trên các máy.

## 5. Thử ghép khi chưa có code của nhau
Trong thư mục `scripts` có **Gateway giả lập** (`mock_gateway.py`) và **Module 3 giả lập** (`mock_order_service.py`) làm theo đúng quy định nhóm. Bấm đúp `chay_ghep_thu.bat` để bật tất cả, rồi chạy folder 10 trong Postman. Khi có code thật, tắt bản giả lập tương ứng và bật code thật cùng port (Gateway 8000).
