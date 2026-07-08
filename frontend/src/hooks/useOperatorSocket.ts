import { useEffect, useRef, useCallback } from 'react'
import { useSessionStore } from '../stores/sessionStore'

const WS_URL = 'ws://localhost:8000/ws/operator'
const RECONNECT_DELAY_MS = 3000

/**
 * Manages the WebSocket connection to the FastAPI backend.
 * Replaces useMockTranscription — real data flows from Kafka via backend.
 *
 * Call once at the OperatorView level (not inside individual panels).
 * Panels just read from sessionStore as before.
 */
export function useOperatorSocket() {
  const { addChunk, addScriptureHits, clearScriptureHits, setLive, setModelLoading, setActiveModel } = useSessionStore()
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const sendMessage = useCallback((msg: object) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(msg))
    }
  }, [])

  const connect = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.close()
    }

    const ws = new WebSocket(WS_URL)
    wsRef.current = ws

    ws.onopen = () => {
      console.log('[AsemWS] Connected')
      if (reconnectRef.current) clearTimeout(reconnectRef.current)
    }

    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data)
        switch (msg.type) {
          case 'transcript_chunk':
            addChunk(msg.data)
            break
          case 'scripture_hits':
            addScriptureHits(msg.data)
            break
          case 'session_status':
            setLive(msg.data.is_live)
            break
          case 'model_status':
            setModelLoading(msg.data.loading)
            if (!msg.data.loading && msg.data.model) setActiveModel(msg.data.model)
            break
        }
      } catch {
        console.warn('[AsemWS] Could not parse message:', e.data)
      }
    }

    ws.onclose = () => {
      console.log('[AsemWS] Disconnected — reconnecting in', RECONNECT_DELAY_MS, 'ms')
      setLive(false)
      setModelLoading(false)
      reconnectRef.current = setTimeout(connect, RECONNECT_DELAY_MS)
    }

    ws.onerror = () => {
      ws.close()
    }
  }, [addChunk, addScriptureHits, clearScriptureHits, setLive, setModelLoading, setActiveModel])

  useEffect(() => {
    connect()
    return () => {
      if (reconnectRef.current) clearTimeout(reconnectRef.current)
      wsRef.current?.close()
    }
  }, [connect])

  // Expose controls so TranscriptionPanel's Start/Stop button works
  const startSession = useCallback((sessionId = 'demo-session-001', model = 'mock', apiUrl = '') => {
    sendMessage({ type: 'start_session', session_id: sessionId, model, api_url: apiUrl })
  }, [sendMessage])

  const stopSession = useCallback((sessionId = 'demo-session-001') => {
    sendMessage({ type: 'stop_session', session_id: sessionId })
  }, [sendMessage])

  const preloadModel = useCallback((model: string, apiUrl = '') => {
    sendMessage({ type: 'preload_model', model, api_url: apiUrl })
  }, [sendMessage])

  return { startSession, stopSession, preloadModel }
}
