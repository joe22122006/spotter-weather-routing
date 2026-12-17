import { afterEach, describe, expect, it, vi } from 'vitest'
import { planTrip, resolvePlace, searchPlaces } from './api'

const reply = (status, body) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) })

afterEach(() => vi.unstubAllGlobals())

describe('place lookups', () => {
  it('caches suggestions per query', async () => {
    const fetch = vi.fn(() => reply(200, { results: [{ label: 'Chicago', lat: 41.9, lon: -87.6 }] }))
    vi.stubGlobal('fetch', fetch)
    await searchPlaces('Chicago')
    const again = await searchPlaces(' chicago ')
    expect(again[0].label).toBe('Chicago')
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('pauses suggestions after the lookup is down', async () => {
    const fetch = vi.fn(() => reply(503, { detail: 'Place search is unavailable right now.' }))
    vi.stubGlobal('fetch', fetch)
    await expect(searchPlaces('Houston')).rejects.toMatchObject({ status: 503 })
    expect(await searchPlaces('Houston, TX')).toEqual([])
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('reports a place that does not exist as 404', async () => {
    vi.stubGlobal('fetch', vi.fn(() => reply(404, { detail: "Couldn't find 'Qwzxv'." })))
    await expect(resolvePlace('Qwzxv')).rejects.toMatchObject({ status: 404 })
  })
})

describe('planning when the server hits the weather limit', () => {
  it('fetches the weather in the browser and plans again', async () => {
    const hourly = { time: [0], wind_speed_10m: [5] }
    const limited = { detail: 'limit', weather_requests: [{ url: 'https://wx.test/v1', keys: [[1, 2], [3, 4]], params: { latitude: '1,3' } }] }
    const fetch = vi.fn()
      .mockReturnValueOnce(reply(503, limited))
      .mockReturnValueOnce(reply(200, [{ hourly }, { hourly }]))
      .mockReturnValueOnce(reply(200, { routes: [] }))
    vi.stubGlobal('fetch', fetch)
    expect(await planTrip({ load_lb: 1 })).toEqual({ routes: [] })
    expect(fetch.mock.calls[1][0]).toBe('https://wx.test/v1?latitude=1%2C3')
    const sent = JSON.parse(fetch.mock.calls[2][1].body)
    expect(sent.weather).toEqual([{ key: [1, 2], data: { hourly } }, { key: [3, 4], data: { hourly } }])
  })

  it('shows the server message if the browser is refused too', async () => {
    const limited = { detail: 'limit', weather_requests: [{ url: 'https://wx.test/v1', keys: [[1, 2]], params: {} }] }
    vi.stubGlobal('fetch', vi.fn().mockReturnValueOnce(reply(503, limited)).mockReturnValueOnce(reply(429, {})))
    await expect(planTrip({})).rejects.toThrow('limit')
  })
})
