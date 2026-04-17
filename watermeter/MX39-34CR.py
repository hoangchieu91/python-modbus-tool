import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
from pymodbus.client import ModbusSerialClient
from pymodbus.exceptions import ModbusException

class AmitechModbusApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Amitech - MX39-34CR Modbus RTU Reader")
        self.root.geometry("850x600")
        
        self.client = None
        self.is_reading = False

        # --- UI Layout ---
        self.setup_ui()

    def setup_ui(self):
        # Frame cấu hình kết nối
        config_frame = tk.LabelFrame(self.root, text=" Cấu hình kết nối RS-485 ", padx=10, pady=10)
        config_frame.pack(fill="x", padx=10, pady=5)

        # Cổng COM
        tk.Label(config_frame, text="Cổng COM:").grid(row=0, column=0, sticky="w")
        self.port_var = tk.StringVar(value="COM3")
        tk.Entry(config_frame, textvariable=self.port_var, width=10).grid(row=0, column=1, padx=5)

        # Baudrate (Mặc định 9600 theo tài liệu)
        tk.Label(config_frame, text="Baudrate:").grid(row=0, column=2, sticky="w", padx=10)
        self.baud_var = tk.IntVar(value=9600)
        ttk.Combobox(config_frame, textvariable=self.baud_var, values=[4800, 9600], width=8).grid(row=0, column=3)

        # RTU Address
        tk.Label(config_frame, text="Địa chỉ RTU:").grid(row=0, column=4, sticky="w", padx=10)
        self.addr_var = tk.IntVar(value=1)
        tk.Entry(config_frame, textvariable=self.addr_var, width=5).grid(row=0, column=5)

        # Buttons
        self.btn_connect = tk.Button(config_frame, text="Kết nối & Đọc", command=self.toggle_reading, bg="#2ecc71", fg="white", width=15)
        self.btn_connect.grid(row=0, column=6, padx=20)

        # --- Bảng hiển thị dữ liệu ---
        table_frame = tk.Frame(self.root)
        table_frame.pack(fill="both", expand=True, padx=10, pady=10)

        columns = ("addr", "name", "raw", "value", "unit")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        
        self.tree.heading("addr", text="Địa chỉ (Hex)")
        self.tree.heading("name", text="Thông số")
        self.tree.heading("raw", text="Dữ liệu thô")
        self.tree.heading("value", text="Giá trị quy đổi")
        self.tree.heading("unit", text="Đơn vị")

        self.tree.column("addr", width=100, anchor="center")
        self.tree.column("name", width=250)
        self.tree.column("raw", width=150)
        self.tree.column("value", width=150, anchor="e")
        self.tree.column("unit", width=100, anchor="center")
        
        self.tree.pack(side="left", fill="both", expand=True)

        # Scrollbar
        scroller = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scroller.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroller.set)

        # Status Bar
        self.status_var = tk.StringVar(value="Sẵn sàng")
        status_bar = tk.Label(self.root, textvariable=self.status_var, bd=1, relief=tk.SUNKEN, anchor="w")
        status_bar.pack(side="bottom", fill="x")

    def toggle_reading(self):
        if not self.is_reading:
            self.start_connection()
        else:
            self.stop_connection()

    def start_connection(self):
        port = self.port_var.get()
        baud = self.baud_var.get()
        
        # Khởi tạo client theo tài liệu mục 3.1
        self.client = ModbusSerialClient(
            port=port,
            baudrate=baud,
            parity='E',    # Even parity (mặc định)
            stopbits=1,    # 1 stop bit (mặc định)
            bytesize=8,
            timeout=1
        )

        if self.client.connect():
            self.is_reading = True
            self.btn_connect.config(text="Dừng đọc", bg="#e74c3c")
            self.status_var.set(f"Đang kết nối cổng {port}...")
            # Chạy việc đọc trong luồng riêng để không treo GUI
            threading.Thread(target=self.polling_loop, daemon=True).start()
        else:
            messagebox.showerror("Lỗi", f"Không thể mở cổng {port}")

    def stop_connection(self):
        self.is_reading = False
        if self.client:
            self.client.close()
        self.btn_connect.config(text="Kết nối & Đọc", bg="#2ecc71")
        self.status_var.set("Đã dừng.")

    def decode_10_digits(self, regs):
        """Giải mã số 10 chữ số từ 3 thanh ghi 16-bit (mục 7.2.3)"""
        # Công thức: (Reg1 << 32) + (Reg2 << 16) + Reg3
        if len(regs) < 3: return 0
        val = (regs[0] << 32) + (regs[1] << 16) + regs[2]
        return val

    def decode_error_info(self, val):
        """Giải mã Bitmask lỗi (mục 7.2.3 - thanh ghi 011FH)"""
        errors = []
        mapping = {
            0: "Lỗi nguồn Modbus",
            1: "Lỗi bộ nhớ (Memory error)",
            2: "Điện áp transmitter thấp",
            3: "Cảnh báo ngược dòng",
            4: "Cảnh báo khô (Drying warning)",
            5: "Điện áp flowmeter thấp",
            6: "Lỗi truyền thông nội bộ"
        }
        for bit, msg in mapping.items():
            if (val >> bit) & 1:
                errors.append(msg)
        return ", ".join(errors) if errors else "Bình thường"

    def polling_loop(self):
        slave_id = self.addr_var.get()
        
        while self.is_reading:
            try:
                # 1. Đọc Lưu lượng tức thời (0111H) và các thông số đơn vị
                # Đọc từ 0110H đến 0113H (4 thanh ghi)
                res_flow = self.client.read_holding_registers(0x0110, 4, slave=slave_id)
                
                # 2. Đọc Tổng lưu lượng (0114H - 0116H)
                res_total = self.client.read_holding_registers(0x0114, 3, slave=slave_id)
                
                # 3. Đọc Lỗi (011FH)
                res_err = self.client.read_holding_registers(0x011F, 1, slave=slave_id)

                if not (res_flow.isError() or res_total.isError() or res_err.isError()):
                    self.update_table(res_flow.registers, res_total.registers, res_err.registers[0])
                    self.status_var.set(f"Cập nhật lúc: {time.strftime('%H:%M:%S')}")
                else:
                    self.status_var.set("Lỗi phản hồi từ thiết bị (Timeout/Wrong ID)")

            except Exception as e:
                self.status_var.set(f"Lỗi: {str(e)}")
            
            # Theo mục 3.2: Đợi ít nhất 31ms, ở đây ta đợi 1s cho ổn định giao diện
            time.sleep(1)

    def update_table(self, flow_regs, total_regs, error_val):
        # Xóa dữ liệu cũ
        for item in self.tree.get_children():
            self.tree.delete(item)

        # Xử lý Lưu lượng tức thời (0111H)
        # 0110H: Sign, 0111H: Value
        sign = "-" if flow_regs[0] == 1 else ""
        raw_flow = flow_regs[1]
        self.tree.insert("", "end", values=("0111H", "Lưu lượng tức thời", flow_regs[1], f"{sign}{raw_flow}", "m3/h"))

        # Xử lý Tổng lưu lượng tích lũy (0114H-0116H)
        total_val = self.decode_10_digits(total_regs)
        self.tree.insert("", "end", values=("0114H-16H", "Tổng lưu lượng", f"{total_regs}", total_val, "m3"))

        # Xử lý Thông tin lỗi (011FH)
        err_msg = self.decode_error_info(error_val)
        self.tree.insert("", "end", values=("011FH", "Trạng thái lỗi", hex(error_val), err_msg, "-"))

if __name__ == "__main__":
    root = tk.Tk()
    app = AmitechModbusApp(root)
    root.mainloop()