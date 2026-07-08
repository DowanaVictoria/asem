import { useEffect, useRef } from 'react'
import { useSessionStore } from '../stores/sessionStore'
import { MOCK_TRANSCRIPT_STREAM } from '../mocks/transcription'
import { MOCK_SCRIPTURE_HITS } from '../mocks/scriptures'

/**
 * Simulates a live Whisper ASR stream feeding into the session store.
 * Replace this hook's internals with a real WebSocket connection in Phase 3.
 */
export function useMockTranscription() {
  const { isLive, addChunk, addScriptureHits } = useSessionStore()
  const indexRef = useRef(0)
  const startRef = useRef<number>(Date.now())

  useEffect(() => {
    if (!isLive) {
      indexRef.current = 0
      startRef.current = Date.now()
      return
    }

    const interval = setInterval(() => {
      const i = indexRef.current
      if (i >= MOCK_TRANSCRIPT_STREAM.length) {
        clearInterval(interval)
        return
      }

      addChunk({
        id: `chunk-${i}`,
        text: MOCK_TRANSCRIPT_STREAM[i],
        timestamp: Date.now() - startRef.current,
        is_final: i === MOCK_TRANSCRIPT_STREAM.length - 1,
      })

      // Simulate scripture hits appearing after a short delay
      if (i === 3) addScriptureHits(MOCK_SCRIPTURE_HITS.slice(0, 2))
      if (i === 5) addScriptureHits(MOCK_SCRIPTURE_HITS.slice(0, 4))
      if (i === 7) addScriptureHits(MOCK_SCRIPTURE_HITS)

      indexRef.current += 1
    }, 2200)

    return () => clearInterval(interval)
  }, [isLive, addChunk, addScriptureHits])
}
