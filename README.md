# Modbus RTU Diagnostic Toolkit

Bộ công cụ chuyên dụng để quét và chuẩn đoán thiết bị Modbus RTU qua cổng Serial/RS485.

## Cài đặt

Sử dụng môi trường ảo Python 3:

```bash
# Tạo và kích hoạt môi trường ảo (nếu chưa có)
python3 -m venv venv
source venv/bin/activate

# Cài đặt thư viện (nếu chưa có)
pip install pymodbus pyserial
```

## Hướng dẫn sử dụng

### 1. Quét tìm Slave ID (Scan Slaves)
Nếu bạn không biết địa chỉ của thiết bị trên bus, hãy dùng lệnh này để quét từ ID 1 đến 247.

```bash
./venv/bin/python modbus_diag.py --port /dev/ttyUSB0 --baud 9600 scan-slaves
```

### 2. Quét vùng thanh ghi (Scan Registers)
Tìm xem thanh ghi nào có dữ liệu trong một khoảng nhất định.

```bash
./venv/bin/python modbus_diag.py --port /dev/ttyUSB0 scan-regs --id 1 --start 0 --count 100 --type holding
```

- `--id`: Địa chỉ Slave ID đã tìm thấy.
- `--start`: Địa chỉ bắt đầu quét (mặc định 0).
- `--count`: Số lượng thanh ghi cần quét (mặc định 100).
- `--type`: `holding` (default) hoặc `input`.

### 3. Giải mã giá trị (Decode / Interpret)
Đọc 1 hoặc 2 thanh ghi và tự động dịch ra các kiểu dữ liệu phổ biến để đoán kiểu dữ liệu đúng (Float, Int32, v.v.).

```bash
./venv/bin/python modbus_diag.py --port /dev/ttyUSB0 decode --id 1 --addr 10 --len 2
```

**Kết quả sẽ hiển thị:**
- `uint16`: Nguyên không dấu 16-bit.
- `int16`: Nguyên có dấu 16-bit.
- `uint32_be`: Nguyên không dấu 32-bit (Big Endian).
- `float32_be`: Số thực 32-bit (Big Endian - AB CD).
- `float32_swapped`: Số thực 32-bit (Byte Swap - CD AB, thường dùng trong đồng hồ điện).

## Modbus Web Dashboard (Giao diện giống Modbus Poll)

Tôi đã xây dựng một giao diện Web hiện đại giúp bạn theo diện thời gian thực.

### Cách khởi chạy

1. **Chạy Backend (Cổng 8000)**:
```bash
source venv/bin/activate
python main.py
```

2. **Chạy Frontend (Cổng 5173)**:
Mở một terminal mới:
```bash
cd frontend
npm run dev
```

3. **Truy cập**: Mở trình duyệt và vào địa chỉ `http://localhost:5173`.

### Tính năng Web UI
- Chọn cổng Serial và cấu hình Baudrate trực tiếp trên giao diện.
- Bảng dữ liệu tự động cập nhật với hiệu ứng highlight khi giá trị thay đổi.
- Nhấn vào một hàng bất kỳ để xem bảng giải mã chi tiết (Float, Int32, v.v.).
- Tùy chỉnh khoảng thời gian Polling (Auto-refresh).

### 4. API Chuyên Dụng Cho Thiết Bị (Meter-Specific APIs)

Ngoài việc đọc thanh ghi thô, hệ thống hỗ trợ các API đã được giải mã sẵn cho các dòng thiết bị cụ thể.

#### Đồng hồ nước MX39-34CR
Endpoint này tự động kết nối (mặc định Even Parity), đọc lưu lượng tức thời, tổng lưu lượng và giải mã trạng thái lỗi.

**Yêu cầu (POST):**
- URL: `http://localhost:8000/api/read/mx39-34cr`
- Body:
```json
{
  "config": {
    "port": "/dev/ttyUSB0",
    "baudrate": 9600
  },
  "slave_id": 1
}
```

**Phản hồi:**
```json
{
  "success": true,
  "data": {
    "instant_flow": 1234,
    "total_flow": 567890,
    "error_status": "Normal"
  }
}
```

---

## Lưu ý quan trọng
- Đảm bảo người dùng có quyền truy cập cổng serial (thường phải nằm trong nhóm `dialout` trên Linux).
- Tắt các chương trình khác đang chiếm cổng serial trước khi chạy script.
