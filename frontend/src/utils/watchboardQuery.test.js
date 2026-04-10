import test from 'node:test'
import assert from 'node:assert/strict'

import {
  DEFAULT_WATCHBOARD_VIEW,
  applyWatchboardRouteQuery,
  buildWatchboardRouteQuery,
  stripWatchboardRouteQuery
} from './watchboardQuery.js'

test('applyWatchboardRouteQuery overrides supported fields from query strings', () => {
  const config = applyWatchboardRouteQuery(DEFAULT_WATCHBOARD_VIEW, {
    priority: 'analyzing_first',
    group: 'status',
    filter: 'risk_only',
    risk: 'stale_frame',
    size: '6',
    rotation: '15',
    room: 'A01'
  })

  assert.deepEqual(config, {
    ...DEFAULT_WATCHBOARD_VIEW,
    watchboard_priority_mode: 'analyzing_first',
    watchboard_group_mode: 'status',
    watchboard_filter_mode: 'risk_only',
    watchboard_risk_type_filter: 'stale_frame',
    watchboard_page_size: 6,
    watchboard_rotation_seconds: 15,
    watchboard_saved_room: 'A01'
  })
})

test('applyWatchboardRouteQuery ignores invalid values and keeps base config', () => {
  const config = applyWatchboardRouteQuery(
    {
      ...DEFAULT_WATCHBOARD_VIEW,
      watchboard_saved_room: 'B02'
    },
    {
      priority: 'invalid',
      size: '5',
      rotation: '999',
      risk: 'bad'
    }
  )

  assert.deepEqual(config, {
    ...DEFAULT_WATCHBOARD_VIEW,
    watchboard_saved_room: 'B02'
  })
})

test('buildWatchboardRouteQuery serializes current watchboard view into shareable query params', () => {
  const query = buildWatchboardRouteQuery({
    ...DEFAULT_WATCHBOARD_VIEW,
    watchboard_priority_mode: 'all',
    watchboard_group_mode: 'room',
    watchboard_filter_mode: 'risk_only',
    watchboard_risk_type_filter: 'offline',
    watchboard_page_size: 2,
    watchboard_rotation_seconds: 3,
    watchboard_saved_room: 'A01'
  })

  assert.deepEqual(query, {
    priority: 'all',
    group: 'room',
    filter: 'risk_only',
    risk: 'offline',
    size: '2',
    rotation: '3',
    room: 'A01'
  })
})

test('stripWatchboardRouteQuery preserves non-watchboard query params', () => {
  assert.deepEqual(
    stripWatchboardRouteQuery({
      priority: 'all',
      room: 'A01',
      redirect: '/login',
      debug: '1'
    }),
    {
      redirect: '/login',
      debug: '1'
    }
  )
})
