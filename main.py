import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import struct
from pymodbus.client import ModbusSerialClient
import serial.tools.list_ports

app = FastAPI(title="Modbus Web Diagnostic API")

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Models ---
class ConnectionConfig(BaseModel):
    port: str
    baudrate: int = 9600
    timeout: float = 0.5
    parity: str = 'N' # N, E, O
    stopbits: int = 1
    bytesize: int = 8

class ReadRequest(BaseModel):
    slave_id: int
    address: int
    count: int = 2
    type: str = "holding" # holding or input

class PortInfo(BaseModel):
    device: str
    description: str

# --- Modbus Helper (Reuse & Adapt) ---
class ModbusInterpreter:
    @staticmethod
    def to_int16(registers):
        return struct.unpack('>h', struct.pack('>H', registers[0]))[0]

    @staticmethod
    def to_uint32(registers):
        return (registers[0] << 16) + registers[1]

    @staticmethod
    def to_int32(registers):
        val = (registers[0] << 16) + registers[1]
        return struct.unpack('>i', struct.pack('>I', val))[0]

    @staticmethod
    def to_float32(registers, swap=False):
        if swap:
            payload = struct.pack('>HH', registers[1], registers[0])
        else:
            payload = struct.pack('>HH', registers[0], registers[1])
        return struct.unpack('>f', payload)[0]

    @staticmethod
    def decode_10_digits(regs):
        """Decode 10 digits from 3 16-bit registers (Reg1 << 32) + (Reg2 << 16) + Reg3"""
        if len(regs) < 3: return 0
        return (regs[0] << 32) + (regs[1] << 16) + regs[2]

    @staticmethod
    def decode_mx39_errors(val):
        """Decode MX39-34CR Bitmask error info"""
        errors = []
        mapping = {
            0: "Modbus Power Error",
            1: "Memory Error",
            2: "Low Transmitter Voltage",
            3: "Backflow Warning",
            4: "Dry Warning",
            5: "Low Flowmeter Voltage",
            6: "Internal Communication Error"
        }
        for bit, msg in mapping.items():
            if (val >> bit) & 1:
                errors.append(msg)
        return ", ".join(errors) if errors else "Normal"

# --- Endpoints ---

@app.get("/api/ports", response_model=List[PortInfo])
async def list_ports():
    ports = serial.tools.list_ports.comports()
    return [{"device": p.device, "description": p.description} for p in ports]

@app.post("/api/read")
async def read_modbus(config: ConnectionConfig, req: ReadRequest):
    client = ModbusSerialClient(
        port=config.port,
        baudrate=config.baudrate,
        timeout=config.timeout,
        method='rtu'
    )
    
    if not client.connect():
        raise HTTPException(status_code=500, detail=f"Failed to connect to {config.port}")
    
    try:
        if req.type == "holding":
            res = client.read_holding_registers(req.address, req.count, slave=req.slave_id)
        else:
            res = client.read_input_registers(req.address, req.count, slave=req.slave_id)
            
        if res.isError():
            return {"error": str(res), "success": False}
        
        regs = res.registers
        
        # Build interpretations
        data = {
            "registers": regs,
            "uint16": regs[0],
            "int16": ModbusInterpreter.to_int16(regs),
            "hex": f"0x{regs[0]:04X}"
        }
        
        if len(regs) >= 2:
            data.update({
                "uint32_be": ModbusInterpreter.to_uint32(regs),
                "int32_be": ModbusInterpreter.to_int32(regs),
                "float32_be": ModbusInterpreter.to_float32(regs, False),
                "float32_swapped": ModbusInterpreter.to_float32(regs, True),
            })
            
        return {"success": True, "data": data}
        
    finally:
        client.close()

@app.post("/api/read/mx39-34cr")
async def read_mx39(config: ConnectionConfig, slave_id: int):
    # MX39-34CR defaults: 9600, E, 8, 1
    client = ModbusSerialClient(
        port=config.port,
        baudrate=config.baudrate,
        parity=config.parity if config.parity != 'N' else 'E', # Default to E if not specified for MX39
        stopbits=config.stopbits,
        bytesize=config.bytesize,
        timeout=config.timeout,
        method='rtu'
    )
    
    if not client.connect():
        raise HTTPException(status_code=500, detail=f"Failed to connect to {config.port}")
    
    try:
        # 1. Read Flow (0110H - 0113H)
        res_flow = client.read_holding_registers(0x0110, 4, slave=slave_id)
        # 2. Read Total (0114H - 0116H)
        res_total = client.read_holding_registers(0x0114, 3, slave=slave_id)
        # 3. Read Error (011FH)
        res_err = client.read_holding_registers(0x011F, 1, slave=slave_id)

        if res_flow.isError() or res_total.isError() or res_err.isError():
            return {
                "success": False, 
                "error": "Device communication error",
                "details": {
                    "flow": str(res_flow) if res_flow.isError() else "OK",
                    "total": str(res_total) if res_total.isError() else "OK",
                    "error_reg": str(res_err) if res_err.isError() else "OK"
                }
            }

        flow_regs = res_flow.registers
        total_regs = res_total.registers
        err_val = res_err.registers[0]

        # Instantaneous Flow
        sign = -1 if flow_regs[0] == 1 else 1
        instant_flow = sign * flow_regs[1]

        # Total Flow
        total_flow = ModbusInterpreter.decode_10_digits(total_regs)

        # Errors
        err_msg = ModbusInterpreter.decode_mx39_errors(err_val)

        return {
            "success": True,
            "data": {
                "instant_flow": instant_flow,
                "total_flow": total_flow,
                "error_status": err_msg,
                "raw": {
                    "flow_regs": flow_regs,
                    "total_regs": total_regs,
                    "error_reg": err_val
                }
            }
        }
    finally:
        client.close()

@app.post("/api/scan-slaves")
async def scan_slaves(config: ConnectionConfig):
    client = ModbusSerialClient(
        port=config.port,
        baudrate=config.baudrate,
        timeout=0.1, # Short timeout for scanning
        method='rtu'
    )
    client.connect()
    found = []
    # Scan a subset for demo speed, or full 1-247
    for slave_id in range(1, 32): # Just scan 1-31 for now to be fast
        res = client.read_holding_registers(0, 1, slave=slave_id)
        if not res.isError():
            found.append(slave_id)
    client.close()
    return {"slaves": found}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
