import { useState, useRef, useCallback, useEffect } from 'react'
import './App.css'

const API = 'http://localhost:8000/api'

function App() {
  // Connection config
  const [port, setPort] = useState('/dev/ttyUSB0')
  const [baudrate, setBaudrate] = useState(9600)
  const [slaveId, setSlaveId] = useState(1)
  const [startAddr, setStartAddr] = useState(0)
  const [regCount, setRegCount] = useState(20)
  const [regType, setRegType] = useState('holding')
  const [displayFormat, setDisplayFormat] = useState('decimal')

  // Ports list
  const [ports, setPorts] = useState([])

  // Polling state
  const [polling, setPolling] = useState(false)
  const [pollInterval, setPollInterval] = useState(1000)
  const pollRef = useRef(null)

  // Register data
  const [registers, setRegisters] = useState([])
  const [prevRegisters, setPrevRegisters] = useState([])
  const [changedAddrs, setChangedAddrs] = useState(new Set())
  const [readCount, setReadCount] = useState(0)
  const [lastRead, setLastRead] = useState(null)
  const [error, setError] = useState(null)

  // Selected register for interpretation
  const [selectedAddr, setSelectedAddr] = useState(null)
  const [interpretation, setInterpretation] = useState(null)

  // Fetch available ports
  useEffect(() => {
    fetch(`${API}/ports`)
      .then(r => r.json())
      .then(data => {
        setPorts(data)
        if (data.length > 0) setPort(data[0].device)
      })
      .catch(() => { })
  }, [])

  // Read registers once
  const readOnce = useCallback(async () => {
    try {
      // We read one register at a time to build the full table
      const results = []
      for (let i = 0; i < regCount; i++) {
        const addr = startAddr + i
        const resp = await fetch(`${API}/read`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            port, baudrate, timeout: 0.3,
            slave_id: slaveId,
            address: addr,
            count: 1,
            type: regType
          })
        })
        const json = await resp.json()
        if (json.success) {
          results.push({ address: addr, value: json.data.registers[0] })
        } else {
          results.push({ address: addr, value: null, error: true })
        }
      }

      // Detect changes
      const changed = new Set()
      results.forEach((r, i) => {
        if (registers[i] && registers[i].value !== r.value) {
          changed.add(r.address)
        }
      })

      setPrevRegisters(registers)
      setRegisters(results)
      setChangedAddrs(changed)
      setReadCount(c => c + 1)
      setLastRead(new Date().toLocaleTimeString())
      setError(null)
    } catch (e) {
      setError(e.message)
    }
  }, [port, baudrate, slaveId, startAddr, regCount, regType, registers])

  // Batch read (more efficient - read all at once)
  const readBatch = useCallback(async () => {
    try {
      const resp = await fetch(`${API}/read`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          port, baudrate, timeout: 0.5,
          slave_id: slaveId,
          address: startAddr,
          count: regCount,
          type: regType
        })
      })
      const json = await resp.json()

      if (json.success) {
        const results = json.data.registers.map((val, i) => ({
          address: startAddr + i,
          value: val
        }))

        // Detect changes
        const changed = new Set()
        results.forEach((r, i) => {
          if (registers[i] && registers[i].value !== r.value) {
            changed.add(r.address)
          }
        })

        setPrevRegisters(registers)
        setRegisters(results)
        setChangedAddrs(changed)
        setReadCount(c => c + 1)
        setLastRead(new Date().toLocaleTimeString())
        setError(null)
      } else {
        setError(json.error || 'Read failed')
      }
    } catch (e) {
      setError(e.message)
    }
  }, [port, baudrate, slaveId, startAddr, regCount, regType, registers])

  // Toggle polling
  const togglePolling = useCallback(() => {
    if (polling) {
      clearInterval(pollRef.current)
      pollRef.current = null
      setPolling(false)
    } else {
      setPolling(true)
      readBatch()
      pollRef.current = setInterval(readBatch, pollInterval)
    }
  }, [polling, readBatch, pollInterval])

  // Cleanup on unmount
  useEffect(() => {
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
  }, [])

  // Interpret a selected register (2 regs for 32-bit)
  const interpretRegister = useCallback(async (addr) => {
    setSelectedAddr(addr)
    try {
      const resp = await fetch(`${API}/read`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          port, baudrate, timeout: 0.5,
          slave_id: slaveId,
          address: addr,
          count: 2,
          type: regType
        })
      })
      const json = await resp.json()
      if (json.success) {
        setInterpretation(json.data)
      }
    } catch (e) {
      setInterpretation(null)
    }
  }, [port, baudrate, slaveId, regType])

  // Format value for display
  const formatValue = (val) => {
    if (val === null || val === undefined) return '---'
    switch (displayFormat) {
      case 'hex': return `0x${val.toString(16).toUpperCase().padStart(4, '0')}`
      case 'binary': return `0b${val.toString(2).padStart(16, '0')}`
      case 'signed': {
        const signed = val > 32767 ? val - 65536 : val
        return signed.toString()
      }
      default: return val.toString()
    }
  }

  return (
    <div className="app">
      {/* Header */}
      <header className="header">
        <div className="header__brand">
          <div className="header__logo">MB</div>
          <div>
            <div className="header__title">Modbus RTU Poll</div>
            <div className="header__subtitle">Industrial Diagnostic Dashboard</div>
          </div>
        </div>
        <div className="header__status">
          <span className={`status-dot ${polling ? 'connected' : ''} ${error ? 'error' : ''}`}></span>
          {polling ? 'Polling...' : error ? 'Error' : 'Idle'}
        </div>
      </header>

      <div className="main-layout">
        {/* Sidebar */}
        <aside className="sidebar">
          <div className="sidebar__section">
            <div className="sidebar__label">Connection</div>
            <div className="form-group">
              <label>Serial Port</label>
              <select value={port} onChange={e => setPort(e.target.value)}>
                {ports.length === 0 && <option value={port}>{port}</option>}
                {ports.map(p => (
                  <option key={p.device} value={p.device}>{p.device} - {p.description}</option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>Baudrate</label>
                <select value={baudrate} onChange={e => setBaudrate(+e.target.value)}>
                  {[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200].map(b => (
                    <option key={b} value={b}>{b}</option>
                  ))}
                </select>
              </div>
              <div className="form-group">
                <label>Slave ID</label>
                <input type="number" min="1" max="247" value={slaveId}
                  onChange={e => setSlaveId(+e.target.value)} />
              </div>
            </div>
          </div>

          <div className="sidebar__section">
            <div className="sidebar__label">Register Config</div>
            <div className="form-row">
              <div className="form-group">
                <label>Start Address</label>
                <input type="number" min="0" value={startAddr}
                  onChange={e => setStartAddr(+e.target.value)} />
              </div>
              <div className="form-group">
                <label>Quantity</label>
                <input type="number" min="1" max="125" value={regCount}
                  onChange={e => setRegCount(+e.target.value)} />
              </div>
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>Function</label>
                <select value={regType} onChange={e => setRegType(e.target.value)}>
                  <option value="holding">03 Holding</option>
                  <option value="input">04 Input</option>
                </select>
              </div>
              <div className="form-group">
                <label>Display</label>
                <select value={displayFormat} onChange={e => setDisplayFormat(e.target.value)}>
                  <option value="decimal">Decimal</option>
                  <option value="hex">Hex</option>
                  <option value="binary">Binary</option>
                  <option value="signed">Signed</option>
                </select>
              </div>
            </div>
            <div className="form-group">
              <label>Poll Interval (ms)</label>
              <input type="number" min="200" max="10000" step="100" value={pollInterval}
                onChange={e => setPollInterval(+e.target.value)} />
            </div>
          </div>

          <div className="sidebar__section">
            <div className="sidebar__label">Actions</div>
            <button className="btn btn--primary" onClick={readBatch} disabled={polling}>
              📖 Read Once
            </button>
            <button className={`btn ${polling ? 'btn--danger' : 'btn--primary'}`} onClick={togglePolling}>
              {polling ? '⏹ Stop Polling' : '▶ Start Polling'}
            </button>
          </div>
        </aside>

        {/* Content */}
        <main className="content">
          {/* Toolbar */}
          <div className="toolbar">
            <span style={{ fontSize: 14, fontWeight: 600 }}>
              {regType === 'holding' ? 'FC03 Holding Registers' : 'FC04 Input Registers'}
            </span>
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Slave {slaveId} | {startAddr}–{startAddr + regCount - 1}
            </span>
            <div className="toolbar__info">
              {readCount > 0 && `Reads: ${readCount} | Last: ${lastRead}`}
            </div>
          </div>

          {/* Register Table */}
          {registers.length === 0 ? (
            <div className="empty-state">
              <div className="empty-state__icon">📡</div>
              <div className="empty-state__text">
                Chưa có dữ liệu. Cấu hình kết nối ở thanh bên trái rồi nhấn <strong>Read Once</strong> hoặc <strong>Start Polling</strong> để bắt đầu.
              </div>
            </div>
          ) : (
            <>
              <div className="register-table-wrap">
                <table className="register-table">
                  <thead>
                    <tr>
                      <th>Address</th>
                      <th>Decimal</th>
                      <th>Hex</th>
                      <th>Binary</th>
                      <th>Signed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {registers.map(r => (
                      <tr key={r.address}
                        onClick={() => interpretRegister(r.address)}
                        style={{ cursor: 'pointer' }}>
                        <td className="cell-addr">{r.address}</td>
                        <td className={`cell-value ${changedAddrs.has(r.address) ? 'cell-changed' : ''}`}>
                          {r.value !== null ? r.value : '---'}
                        </td>
                        <td className="cell-hex">
                          {r.value !== null ? `0x${r.value.toString(16).toUpperCase().padStart(4, '0')}` : '---'}
                        </td>
                        <td className="cell-value" style={{ fontSize: 11 }}>
                          {r.value !== null ? r.value.toString(2).padStart(16, '0') : '---'}
                        </td>
                        <td className="cell-float">
                          {r.value !== null ? (r.value > 32767 ? r.value - 65536 : r.value) : '---'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Interpretation Panel */}
              {interpretation && selectedAddr !== null && (
                <div className="interp-panel">
                  <div className="interp-panel__title">
                    🔍 Interpretation — Register {selectedAddr} & {selectedAddr + 1}
                  </div>
                  <div className="interp-grid">
                    <div className="interp-item">
                      <div className="interp-item__label">UINT16</div>
                      <div className="interp-item__value">{interpretation.uint16}</div>
                    </div>
                    <div className="interp-item">
                      <div className="interp-item__label">INT16</div>
                      <div className="interp-item__value">{interpretation.int16}</div>
                    </div>
                    <div className="interp-item">
                      <div className="interp-item__label">HEX</div>
                      <div className="interp-item__value">{interpretation.hex}</div>
                    </div>
                    {interpretation.uint32_be !== undefined && (
                      <>
                        <div className="interp-item">
                          <div className="interp-item__label">UINT32 (Big Endian)</div>
                          <div className="interp-item__value">{interpretation.uint32_be}</div>
                        </div>
                        <div className="interp-item">
                          <div className="interp-item__label">INT32 (Big Endian)</div>
                          <div className="interp-item__value">{interpretation.int32_be}</div>
                        </div>
                        <div className="interp-item">
                          <div className="interp-item__label">FLOAT32 (AB CD)</div>
                          <div className="interp-item__value">
                            {typeof interpretation.float32_be === 'number'
                              ? interpretation.float32_be.toFixed(4)
                              : interpretation.float32_be}
                          </div>
                        </div>
                        <div className="interp-item">
                          <div className="interp-item__label">FLOAT32 Swapped (CD AB)</div>
                          <div className="interp-item__value">
                            {typeof interpretation.float32_swapped === 'number'
                              ? interpretation.float32_swapped.toFixed(4)
                              : interpretation.float32_swapped}
                          </div>
                        </div>
                      </>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </main>
      </div>

      {/* Error Toast */}
      {error && (
        <div className="toast error">⚠️ {error}</div>
      )}
    </div>
  )
}

export default App
