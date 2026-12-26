/**
 * Backend stores timestamps in UTC but serializes them as timezone-less strings
 * (e.g. "2026-12-26T06:00:00" or "2026-12-26 06:00:00.123456").
 * `new Date(value)` would interpret such a string as the browser's local time,
 * showing Beijing time minus 8 hours. Parse timezone-less values as UTC, then
 * always format in Beijing time (Asia/Shanghai).
 */

const BEIJING_TIME_ZONE = 'Asia/Shanghai'
const HAS_TIME_ZONE = /(?:[zZ]|[+-]\d{2}:?\d{2})$/

export const parseServerDate = (value: string): Date => {
  const raw = value.trim()
  if (!raw) return new Date(NaN)
  if (HAS_TIME_ZONE.test(raw)) return new Date(raw)

  const normalized = raw.includes(' ') && !raw.includes('T') ? raw.replace(' ', 'T') : raw
  const match = normalized.match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?$/)
  if (match) {
    const fraction = match[2] ? `.${match[2].slice(0, 3).padEnd(3, '0')}` : ''
    return new Date(`${match[1]}${fraction}Z`)
  }
  return new Date(`${normalized}Z`)
}

export const formatBeijingTime = (value: string | null | undefined, fallback = '-'): string => {
  if (!value) return fallback
  const date = parseServerDate(value)
  if (Number.isNaN(date.getTime())) return fallback
  return date.toLocaleString('zh-CN', {
    timeZone: BEIJING_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false
  })
}
