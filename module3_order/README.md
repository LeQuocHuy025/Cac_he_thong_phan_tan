# Module 3 – Order Orchestrator & Idempotent Payment

Người phụ trách: **Nguyễn Quang Huy**. Python + FastAPI, SQLite riêng (`data/payment.db`). Không có UI, test bằng Postman, log in ra Terminal.

## 1. Chạy

```bash
pip install -r requirements.txt
python run.py --port 6001          # bản sao 1
python run.py --port 6002          # bản sao 2 (tuỳ chọn, dùng chung DB)
```

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--gateway` | `http://127.0.0.1:8000` | Gateway của Module 1. Module 3 gọi Kho cũng qua đây |
| `--advertise-host` | `127.0.0.1` | IP gửi lên Registry. Chạy nhiều máy thì gõ `auto` |
| `--db` | `data/payment.db` | File SQLite. Xoá thư mục `data/` để reset |

- **Demo cả cụm:** bấm đúp `chay_demo.bat`, rồi import `postman_collection.json`.
- **Kiểm tra tự động:** `python scripts/kiem_tra.py` (khoảng 40 giây). Script tự bật cụm trên cổng và DB tạm, tắt đột ngột từng tiến trình, rồi đối soát tiền và kho.

## 2. Luồng xử lý

```
Postman ─> Gateway ─> Module 3  POST /checkout  (header Idempotency-Key: UUID)
                        │ 1. giữ hàng   ─> Gateway ─> Kho  /inventory/reserve  (order_id = UUID)
                        │ 2. trừ tiền   (DB của mình, 1 giao dịch: INSERT mã UUID + UPDATE số dư)
                        │ 3. xác nhận   ─> Gateway ─> Kho  /inventory/reserve/{id}/confirm
                        └ lỗi ở bước 2: huỷ giữ hàng.  Phiếu mất ở bước 3: hoàn tiền.
```

| File | Việc |
|---|---|
| `app/orchestrator.py` | Điều phối các bước, bù trừ, phục hồi đơn dở dang |
| `app/payment_service.py` | Trừ tiền / hoàn tiền đúng một lần, bảng `processed_payments` |
| `app/inventory_client.py` | Gọi Kho, có timeout + try/except |
| `app/background.py` | Báo danh định kỳ với Gateway, job phục hồi |
| `app/main.py`, `app/database.py`, `app/config.py` | API, schema, cấu hình |

## 3. API

Gọi qua Gateway bằng `/checkout...` hoặc `/order/...` (ví dụ `/order/payments`).

| Method | Path | Việc |
|---|---|---|
| POST | `/checkout` | Đặt hàng. Body: `{"sku": "SP001", "quantity": 1, "account_id": "KH001"}` (`account_id` không bắt buộc) |
| GET | `/checkout/{uuid}` | Tra cứu đơn khi client không nhận được trả lời |
| GET | `/order/accounts/{id}` | Số dư. Có sẵn `KH001` (100 triệu), `KH002` (100 nghìn, để demo thiếu tiền) |
| GET | `/order/payments` | 50 dòng `processed_payments` mới nhất |
| GET | `/order/health` | Node còn sống |

| Mã | Khi nào | Đã mất tiền? | Client nên làm |
|---|---|---|---|
| 200 | Thành công (`duplicate: true` nếu là retry) | Có, đúng 1 lần | – |
| 400 / 422 | Thiếu hoặc sai UUID / UUID đã dùng cho đơn khác | Không | Sửa request |
| 404 / 409 | Sai sản phẩm, tài khoản / hết hàng | Không | Đổi đơn |
| 402 | Không đủ tiền | Không | UUID mới |
| 410 | Phiếu giữ hàng hết hạn | Không, hoặc đã hoàn lại | UUID mới |
| 503 | Kho hoặc mạng lỗi | Chưa, hoặc đã trừ và đang được hoàn tất | **Gửi lại cùng UUID** |

Tuỳ chọn trong body để demo lỗi: `fail_payment`, `crash_after_reserve`, `crash_after_charge` (đặt `true`).

## 4. Cần Module 1 (Võ Gia Huy) làm

1. Chuyển `/checkout...` và `/order/...` tới service tên **`order`**, giữ nguyên đường dẫn và header `Idempotency-Key`.
2. Module 3 báo danh lại mỗi 10 giây (để Gateway khởi động lại vẫn tìm thấy node), nên `/register` **không được thêm trùng** node: so theo `url`.
3. Timeout khi chuyển tiếp `/checkout` nên **từ 7 giây**, vì một lần checkout gọi Kho 2 lần, mỗi lần chờ tối đa 3 giây.
4. Gateway phải xử lý được nhiều request cùng lúc, vì Module 3 gọi ngược lại Gateway trong khi Gateway đang chờ nó.

## 5. Điểm học thuật để đối đáp

**Vì sao cần idempotent (Tanenbaum 2.2.1)?** Khi không nhận được trả lời, client không phân biệt được request bị mất hay trả lời bị mất. Trừ tiền vốn không luỹ đẳng, nên gắn UUID để server nhận ra request lặp. Cùng UUID gửi bao nhiêu lần cũng chỉ trừ tiền một lần.

**Vì sao không "SELECT xem có chưa rồi mới trừ"?** Hai request đến cùng lúc sẽ cùng thấy "chưa có" và cùng trừ. Ở đây `INSERT` chạy trước, cột `UNIQUE` để DB quyết định ai là người đầu tiên. `INSERT` và `UPDATE` số dư nằm trong một giao dịch, nên sập giữa chừng thì cả hai cùng bị huỷ.

**Trùng mã có phải luôn trả thành công?** Trả lại *kết quả của lần đầu*. Lần đầu thành công thì trả thành công; lần đầu thiếu tiền thì trả lại 402, nếu báo thành công là sai sự thật.

**Kiến trúc 3 tầng (Hình 2-6).** Module 3 vừa là server của client, vừa là client của Kho.

**Vì sao không dùng 2PC?** 2PC giữ khoá ở cả hai DB và bị chặn khi coordinator chết. Ở đây dùng **Saga kiểu orchestration**: mỗi bước là giao dịch cục bộ, hỏng thì chạy giao dịch bù (huỷ giữ hàng, hoàn tiền). Đổi lại chỉ có nhất quán cuối cùng: có lúc tiền đã trừ mà kho chưa xác nhận.

**Module 3 sập giữa chừng thì sao?**
- Sau khi giữ hàng, trước khi trừ tiền: chưa mất gì, TTL của Kho tự nhả hàng.
- Sau khi trừ tiền, trước khi xác nhận: job nền đọc DB và xác nhận tiếp, kể cả khi client không retry. Nếu phiếu đã hết hạn thì tự hoàn tiền.

**Vì sao phân biệt "Kho từ chối" và "Kho không trả lời"?** Từ chối là câu trả lời chắc chắn, được phép bù trừ. Timeout thì không biết Kho đã làm hay chưa; hoàn tiền lúc này có thể thành giao hàng miễn phí, nên chỉ trả 503 và thử lại.

**Giới hạn cần thừa nhận.** SQLite dùng chung là điểm lỗi đơn và các bản sao phải nằm cùng máy. Ví tiền là giả lập; cổng thanh toán thật nằm ngoài DB nên phải truyền Idempotency-Key sang cho họ. Chưa có xác thực người dùng.
