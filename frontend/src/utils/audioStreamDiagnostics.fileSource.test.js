import assert from 'node:assert/strict'
import test from 'node:test'

import { getAudioStreamResolutionText } from './audioStreamDiagnostics.js'

test('getAudioStreamResolutionText avoids RTSP wording for file-backed audio sources', () => {
  const text = getAudioStreamResolutionText({
    stream_resolution: {
      source: 'audio_source'
    },
    source_kind: 'file'
  })

  assert.doesNotMatch(text, /RTSP/)
})
