import L from 'leaflet'
import { scoreColor } from './risk'

/**
 * Canvas layer that paints soft circles on a lat/lon grid, coloured by risk.
 * Colours map straight from the risk score (no additive blending), so what
 * you see is the forecast value. Only the values change when the slider moves,
 * which makes redraws cheap.
 */
export const RiskHeatLayer = L.Layer.extend({
  initialize(points, cellDeg, opacity = 0.55) {
    this._points = points
    this._cell = cellDeg
    this._values = []
    this._opacity = opacity
  },

  setValues(values) {
    this._values = values
    if (this._map) this._draw()
    return this
  },

  onAdd(map) {
    this._canvas = L.DomUtil.create('canvas', 'risk-heat leaflet-zoom-animated')
    this._canvas.style.pointerEvents = 'none'
    map.getPanes().overlayPane.appendChild(this._canvas)
    map.on('moveend', this._reset, this)
    map.on('zoomanim', this._animateZoom, this)
    this._reset()
  },

  onRemove(map) {
    this._canvas.remove()
    map.off('moveend', this._reset, this)
    map.off('zoomanim', this._animateZoom, this)
  },

  _reset() {
    const map = this._map
    const size = map.getSize()
    const topLeft = map.containerPointToLayerPoint([0, 0])
    L.DomUtil.setPosition(this._canvas, topLeft)
    const ratio = window.devicePixelRatio || 1
    this._canvas.width = size.x * ratio
    this._canvas.height = size.y * ratio
    this._canvas.style.width = `${size.x}px`
    this._canvas.style.height = `${size.y}px`
    this._draw()
  },

  _animateZoom(e) {
    const map = this._map
    const scale = map.getZoomScale(e.zoom)
    const offset = map._latLngBoundsToNewLayerBounds(map.getBounds(), e.zoom, e.center).min
    L.DomUtil.setTransform(this._canvas, offset, scale)
  },

  _draw() {
    const map = this._map
    const ctx = this._canvas.getContext('2d')
    const ratio = window.devicePixelRatio || 1
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
    ctx.clearRect(0, 0, this._canvas.width, this._canvas.height)
    if (!this._values.length) return
    const size = map.getSize()
    // Radius ~ one grid cell in pixels, so neighbouring circles blend.
    const c = this._points[0] || [0, 0]
    const a = map.latLngToContainerPoint([c[0], c[1]])
    const b = map.latLngToContainerPoint([c[0] + this._cell, c[1]])
    const r = Math.max(6, Math.abs(a.y - b.y) * 1.1)
    ctx.globalAlpha = this._opacity
    for (let i = 0; i < this._points.length; i++) {
      const v = this._values[i]
      if (v < 0) continue
      const p = map.latLngToContainerPoint(this._points[i])
      if (p.x < -r || p.y < -r || p.x > size.x + r || p.y > size.y + r) continue
      const [cr, cg, cb] = scoreColor(v / 10)
      const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, r)
      g.addColorStop(0, `rgba(${cr},${cg},${cb},0.9)`)
      g.addColorStop(1, `rgba(${cr},${cg},${cb},0)`)
      ctx.fillStyle = g
      ctx.fillRect(p.x - r, p.y - r, r * 2, r * 2)
    }
  },
})
