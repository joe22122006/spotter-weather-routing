import { useEffect, useRef, useState } from 'react'
import { searchPlaces } from '../lib/api'

/** Text box with place suggestions. Value is {label, lat, lon} or null. */
export default function PlaceInput({ label, value, onChange, placeholder }) {
  const [text, setText] = useState(value?.label ?? '')
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const typed = useRef(false)

  useEffect(() => {
    if (!typed.current || text.trim().length < 2) return
    const ctrl = new AbortController()
    const t = setTimeout(() => {
      searchPlaces(text, ctrl.signal)
        .then((r) => { setItems(r); setActive(0); setOpen(true) })
        .catch(() => {})
    }, 250)
    return () => { clearTimeout(t); ctrl.abort() }
  }, [text])

  function pick(item) {
    typed.current = false
    setText(item.label)
    setOpen(false)
    onChange(item)
  }

  function onKeyDown(e) {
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
        onChange={(e) => { typed.current = true; setText(e.target.value); onChange(null) }}
        onKeyDown={onKeyDown}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onFocus={() => items.length && typed.current && setOpen(true)}
        autoComplete="off"
      />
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
