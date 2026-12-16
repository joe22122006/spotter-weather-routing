import { afterEach, describe, expect, it, vi } from 'vitest'
import { resolvePlace, searchPlaces } from './api'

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
