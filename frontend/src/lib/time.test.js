import { describe, expect, it } from 'vitest'
import { formatHours, positionAt } from './time'
import { scoreColor } from './risk'

describe('positionAt', () => {
  const geom = [[0, 0], [0, 10], [0, 10], [0, 20]]
  const times = [0, 100, 200, 300] // waits at the third vertex (rest stop)
  it('interpolates between vertices', () => expect(positionAt(geom, times, 50)).toEqual([0, 5]))
  it('stays put during a stop', () => expect(positionAt(geom, times, 150)).toEqual([0, 10]))
  it('clamps before departure and after arrival', () => {
    expect(positionAt(geom, times, -10)).toEqual([0, 0])
    expect(positionAt(geom, times, 999)).toEqual([0, 20])
  })
})

describe('helpers', () => {
  it('formats hours', () => {
    expect(formatHours(1.5)).toBe('1 h 30 min')
    expect(formatHours(0.25)).toBe('15 min')
  })
  it('maps scores to the level colours', () => {
    expect(scoreColor(0)).toEqual([47, 158, 100])
    expect(scoreColor(4)).toEqual([111, 45, 189])
    expect(scoreColor(9)).toEqual([111, 45, 189])
  })
})
