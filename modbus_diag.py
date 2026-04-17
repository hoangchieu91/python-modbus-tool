#!/usr/bin/env python3
import argparse
import struct
import time
import logging
from pymodbus.client import ModbusSerialClient
from pymodbus.exceptions import ModbusException
from pymodbus.pdu import ExceptionResponse

# Configure logging
logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("modbus_diag")

class ModbusInterpreter:
    """Helper to interpret Modbus registers into various data types."""
    
    @staticmethod
    def to_int16(registers):
        return struct.unpack('>h', struct.pack('>H', registers[0]))[0]

    @staticmethod
    def to_uint32(registers):
        # Big Endian (ABCD)
        return (registers[0] << 16) + registers[1]

    @staticmethod
    def to_int32(registers):
        # Big Endian (ABCD)
        val = (registers[0] << 16) + registers[1]
        return struct.unpack('>i', struct.pack('>I', val))[0]

    @staticmethod
    def to_float32(registers, swap=False):
        """
        Convert two 16-bit registers to Float32.
        swap=True: CD AB (Byte swap / Mid-Little Endian)
        swap=False: AB CD (Big Endian)
        """
        if swap:
            # CD AB
            payload = struct.pack('>HH', registers[1], registers[0])
        else:
            # AB CD
            payload = struct.pack('>HH', registers[0], registers[1])
        return struct.unpack('>f', payload)[0]

    @classmethod
    def guess_type(cls, registers):
        """Analyze registers and guess the most likely data type."""
        results = {}
        # 16-bit
        results['uint16'] = registers[0]
        results['int16'] = cls.to_int16(registers)
        
        if len(registers) >= 2:
            # 32-bit Big Endian
            results['uint32_be'] = cls.to_uint32(registers)
            results['int32_be'] = cls.to_int32(registers)
            results['float32_be'] = cls.to_float32(registers, swap=False)
            
            # 32-bit Swapped (CD AB)
            results['float32_swapped'] = cls.to_float32(registers, swap=True)
            
        return results

def scan_slaves(port, baudrate, timeout=0.1):
    """Scan Slave IDs from 1 to 247."""
    print(f"[*] Scanning Slaves on {port} ({baudrate}bps)...")
    client = ModbusSerialClient(port=port, baudrate=baudrate, timeout=timeout, method='rtu')
    if not client.connect():
        print(f"[!] Could not connect to {port}")
        return

    found = []
    for slave_id in range(1, 248):
        try:
            # Try to read Holding Register 0
            res = client.read_holding_registers(0, 1, slave=slave_id)
            if not res.isError():
                print(f"[+] Found Slave ID: {slave_id}")
                found.append(slave_id)
            else:
                # If error is not a timeout (e.g. Illegal Address), the slave might still exist
                if not isinstance(res, ExceptionResponse):
                     # Likely timeout or connection error
                     pass
                else:
                    print(f"[+] Found Slave ID (with Exception): {slave_id} - {res}")
                    found.append(slave_id)
        except ModbusException:
            pass
        
        if slave_id % 50 == 0: print(f"    ...checked up to {slave_id}")

    client.close()
    return found

def scan_registers(port, baudrate, slave_id, start=0, count=100, mode='holding'):
    """Scan a range of registers to see which ones are active."""
    print(f"[*] Scanning {mode} registers for Slave {slave_id} (Range: {start}-{start+count})...")
    client = ModbusSerialClient(port=port, baudrate=baudrate, timeout=0.5, method='rtu')
    client.connect()
    
    active = []
    for addr in range(start, start + count):
        try:
            if mode == 'holding':
                res = client.read_holding_registers(addr, 1, slave=slave_id)
            elif mode == 'input':
                res = client.read_input_registers(addr, 1, slave=slave_id)
            else:
                break
                
            if not res.isError():
                val = res.registers[0]
                print(f"[+] Register {addr:5}: {val:6} (0x{val:04X})")
                active.append((addr, val))
        except Exception:
            pass
            
    client.close()
    return active

def interpret_value(port, baudrate, slave_id, address, count=2, mode='holding'):
    """Read registers and show all possible interpretations."""
    client = ModbusSerialClient(port=port, baudrate=baudrate, timeout=0.5, method='rtu')
    client.connect()
    
    try:
        if mode == 'holding':
            res = client.read_holding_registers(address, count, slave=slave_id)
        else:
            res = client.read_input_registers(address, count, slave=slave_id)
            
        if res.isError():
            print(f"[!] Error reading registers: {res}")
            return

        regs = res.registers
        print(f"\n--- Interpretation for Slave {slave_id}, Address {address} ---")
        print(f"Raw Registers: {regs}")
        
        interpretations = ModbusInterpreter.guess_type(regs)
        for fmt, val in interpretations.items():
            if isinstance(val, float):
                print(f"  {fmt:16}: {val:.6f}")
            else:
                print(f"  {fmt:16}: {val}")
                
    finally:
        client.close()

def main():
    parser = argparse.ArgumentParser(description="Modbus RTU Diagnostic Toolkit")
    parser.add_argument("--port", default="/dev/ttyUSB0", help="Serial port (default /dev/ttyUSB0)")
    parser.add_argument("--baud", type=int, default=9600, help="Baud rate (default 9600)")
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # Scan Slaves
    subparsers.add_parser("scan-slaves", help="Scan for online Slave IDs")
    
    # Scan Registers
    reg_parser = subparsers.add_parser("scan-regs", help="Scan for active registers")
    reg_parser.add_argument("--id", type=int, required=True, help="Slave ID")
    reg_parser.add_argument("--start", type=int, default=0, help="Start address")
    reg_parser.add_argument("--count", type=int, default=100, help="Number of registers to scan")
    reg_parser.add_argument("--type", choices=['holding', 'input'], default='holding', help="Register type")
    
    # Decode
    decode_parser = subparsers.add_parser("decode", help="Read and interpret register values")
    decode_parser.add_argument("--id", type=int, required=True, help="Slave ID")
    decode_parser.add_argument("--addr", type=int, required=True, help="Register address")
    decode_parser.add_argument("--len", type=int, default=2, help="Number of registers (1 or 2)")
    decode_parser.add_argument("--type", choices=['holding', 'input'], default='holding', help="Register type")

    args = parser.parse_args()

    if args.command == "scan-slaves":
        scan_slaves(args.port, args.baud)
    elif args.command == "scan-regs":
        scan_registers(args.port, args.baud, args.id, args.start, args.count, args.type)
    elif args.command == "decode":
        interpret_value(args.port, args.baud, args.id, args.addr, args.len, args.type)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
