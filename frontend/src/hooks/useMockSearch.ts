import { useCallback, useRef } from 'react'
import { useSessionStore } from '../stores/sessionStore'
import { MOCK_SCRIPTURE_HITS, MOCK_SEARCH_RESULTS } from '../mocks/scriptures'

/**
 * Simulates scripture search. Replace with a real API call in Phase 3.
 */
export function useMockSearch() {
  const { setSearchResults, setSearchQuery } = useSessionStore()
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const search = useCallback((query: string) => {
    setSearchQuery(query)
    if (timerRef.current) clearTimeout(timerRef.current)

    if (!query.trim()) {
      setSearchResults([])
      return
    }

    // Simulate 400ms search latency
    timerRef.current = setTimeout(() => {
      const q = query.toLowerCase()
      const combined = [...MOCK_SCRIPTURE_HITS, ...MOCK_SEARCH_RESULTS]
      const results = combined.filter(
        (hit) =>
          hit.reference.toLowerCase().includes(q) ||
          hit.bible_text.toLowerCase().includes(q) ||
          hit.book.toLowerCase().includes(q)
      )
      setSearchResults(results.length > 0 ? results : MOCK_SEARCH_RESULTS)
    }, 400)
  }, [setSearchQuery, setSearchResults])

  return { search }
}
