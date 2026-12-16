import { useEffect, useRef, useState } from 'react'
import { resolvePlace, searchPlaces } from '../lib/api'

/**
 * Text box with place suggestions.
 * value: null (empty), {label} (typed, not checked yet), {label, lat, lon} (found),
 * or {label, invalid: true} (no such place). Picking a suggestion is optional:
 * a typed place is checked when the box loses focus, and again by the server on submit.
 */
export default function PlaceInput({ label, value, onChange, placeholder }) {
  const [text, setText] = useState(value?.label ?? '')
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [status, setStatus] = useState({ state: 'idle', msg: '' })
  const typed = useRef(false)
  const check = useRef(null)
  const latest = useRef({ text, value })
  latest.current = { text, value }

  useEffect(() => {
    if (!typed.current || text.trim().length < 3) { setItems([]); return }
    const ctrl = new AbortController()
    const t = setTimeout(() => {
      searchPlaces(text, ctrl.signal)
        .then((r) => { setItems(r); setActive(0); setOpen(r.length > 0) })
        .catch(() => setItems([]))
    }, 350)
    return () => { clearTimeout(t); ctrl.abort() }
  }, [text])

  function pick(item) {
    typed.current = false
    check.current?.abort()
    setText(item.label)
    setOpen(false)
    setStatus({ state: 'ok', msg: '' })
    onChange(item)
  }

  function verify() {
    const q = latest.current.text.trim()
    const v = latest.current.value
    if (!q || v?.lat != null || v?.invalid) return
    check.current?.abort()
    const ctrl = new AbortController()
    check.current = ctrl
    setStatus({ state: 'checking', msg: 'Checking…' })
    resolvePlace(q, ctrl.signal)
      .then((place) => {
        setStatus({ state: 'ok', msg: place.label })
        onChange({ ...place, label: q })
      })
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 404) {
          setStatus({ state: 'error', msg: "Couldn't find this place. Try 'City, ST'." })
          onChange({ label: q, invalid: true })
        } else {
          // Lookup is down: keep the typed text; the server tries again when you plan.
          setStatus({ state: 'idle', msg: "Couldn't check it now. I'll try again when you plan." })
        }
      })
  }

  function onKeyDown(e) {
    if (e.key === 'Enter' && !(open && items.length)) { verify(); return }
    if (!open || !items.length) return
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => (a + 1) % items.length) }
    if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => (a - 1 + items.length) % items.length) }
    if (e.key === 'Enter') { e.preventDefault(); pick(items[active]) }
    if (e.key === 'Escape') setOpen(false)
  }

  return (
    <label className="field place">
      <span>{label}</span>
      <input
        value={text}
        placeholder={placeholder}
        onChange={(e) => {
          typed.current = true
          check.current?.abort()
          setText(e.target.value)
          setStatus({ state: 'idle', msg: '' })
          onChange(e.target.value.trim() ? { label: e.target.value.trim() } : null)
        }}
        onKeyDown={onKeyDown}
        onBlur={() => setTimeout(() => { setOpen(false); verify() }, 150)}
        onFocus={() => items.length && typed.current && setOpen(true)}
        aria-invalid={status.state === 'error'}
        autoComplete="off"
      />
      {status.msg && <small className={`place-status ${status.state}`}>{status.state === 'ok' ? `✓ ${status.msg}` : status.msg}</small>}
      {open && items.length > 0 && (
        <ul className="suggestions" role="listbox">
          {items.map((item, i) => (
            <li
              key={`${item.lat},${item.lon},${i}`}
              className={i === active ? 'active' : ''}
              onMouseDown={() => pick(item)}
            >
              {item.label}
            </li>
          ))}
        </ul>
      )}
    </label>
  )
}
