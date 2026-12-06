import assert from 'node:assert/strict'
import test from 'node:test'

import { createIntervalRefreshController } from './useIntervalRefresh.js'

test('createIntervalRefreshController starts one interval and ignores duplicate starts', () => {
  const intervals = []
  const refreshes = []
  const controller = createIntervalRefreshController({
    refresh: () => refreshes.push('tick'),
    setIntervalFn: (callback, delay) => {
      intervals.push({ callback, delay })
      return `timer-${intervals.length}`
    },
    clearIntervalFn: () => {}
  })

  controller.start(15000)
  controller.start(30000)

  intervals[0].callback()

  assert.equal(intervals.length, 1)
  assert.equal(intervals[0].delay, 15000)
  assert.deepEqual(refreshes, ['tick'])
})

test('createIntervalRefreshController stops the active timer', () => {
  const cleared = []
  const controller = createIntervalRefreshController({
    refresh: () => {},
    setIntervalFn: () => 'timer-1',
    clearIntervalFn: (timer) => cleared.push(timer)
  })

  controller.start(15000)
  controller.stop()
  controller.stop()

  assert.deepEqual(cleared, ['timer-1'])
})
