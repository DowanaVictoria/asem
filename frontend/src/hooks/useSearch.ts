import { useCallback, useRef } from 'react'
import { useSessionStore } from '../stores/sessionStore'

const API_BASE = 'http://localhost:8000'

/**
 * Calls the real /api/search endpoint on the FastAPI backend.
 * Debounces input by 350ms and cancels in-flight requests on new input.
 */
export function useSearch() {
  const { setSearchResults, setSearchQuery } = useSessionStore()
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const search = useCallback(
    (query: string) => {
      setSearchQuery(query)
      if (timerRef.current) clearTimeout(timerRef.current)
      if (abortRef.current) abortRef.current.abort()

      if (!query.trim()) {
        setSearchResults([])
        return
      }

      timerRef.current = setTimeout(async () => {
        const controller = new AbortController()
        abortRef.current = controller
        try {
          const res = await fetch(`${API_BASE}/api/type-scan`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            signal: controller.signal,
            body: JSON.stringify({ text: query }),
          })
          if (!res.ok) return
          const data = await res.json()
          setSearchResults(data.hits ?? [])
        } catch {
          // aborted or network error — ignore silently
        }
      }, 350)
    },
    [setSearchQuery, setSearchResults],
  )

  return { search }
}
