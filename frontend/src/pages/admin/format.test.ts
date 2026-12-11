import { expect, test } from 'vitest'
import { formatBytes, formatDuration, parseDuration } from './format'

test.each([
  ['', null],
  ['  ', null],
  ['45', 45],
  ['12:34', 754],
  ['1:02:34', 3754],
  ['0:05', 5],
  ['12:60', undefined],
  ['1:2:3:4', undefined],
  ['12 minutes', undefined],
  ['-5', undefined],
])('parseDuration(%j) is %j', (text, expected) => {
  expect(parseDuration(text)).toBe(expected)
})

test.each([
  [null, ''],
  [5, '0:05'],
  [754, '12:34'],
  [3754, '1:02:34'],
])('formatDuration(%j) is %j', (seconds, expected) => {
  expect(formatDuration(seconds)).toBe(expected)
})

test('a formatted duration reads back the same', () => {
  for (const seconds of [0, 59, 60, 3599, 3600, 86_399]) {
    expect(parseDuration(formatDuration(seconds))).toBe(seconds)
  }
})

test.each([
  [500, '500 bytes'],
  [2048, '2 KB'],
  [2_500_000, '2.4 MB'],
  [500 * 1024 * 1024, '500 MB'],
])('formatBytes(%j) is %j', (bytes, expected) => {
  expect(formatBytes(bytes)).toBe(expected)
})
