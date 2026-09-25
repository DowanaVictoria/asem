import { useCallback, useState } from 'react'
import { usePresentationStore } from '../stores/presentationStore'
import type { ScriptureHit, PresentationItem } from '../types'

const API_BASE = 'http://localhost:8000'

async function fetchAdjacentVerse(
  book: string,
  chapter: number,
  verse: number,
  direction: 'next' | 'prev',
): Promise<ScriptureHit | null> {
  const params = new URLSearchParams({
    book,
    chapter: String(chapter),
    verse: String(verse),
    direction,
  })
  const res = await fetch(`${API_BASE}/api/verse/adjacent?${params}`)
  if (!res.ok) return null // 404 = start/end of Bible, or a network hiccup — no-op either way
  return res.json()
}

/**
 * Manually step the verse showing on a screen forward/back by one, once a
 * scripture is already live. For a verse RANGE (verse_end set), "next" steps
 * past the whole range (from verse_end); "prev" steps back from the range's
 * start verse.
 */
export function useVerseNav() {
  const { presentToScreen } = usePresentationStore()
  const [loadingScreenId, setLoadingScreenId] = useState<string | null>(null)

  const step = useCallback(
    async (screenId: string, current: ScriptureHit, direction: 'next' | 'prev') => {
      const anchorVerse = direction === 'next' ? (current.verse_end ?? current.verse) : current.verse
      setLoadingScreenId(screenId)
      try {
        const hit = await fetchAdjacentVerse(current.book, current.chapter, anchorVerse, direction)
        if (!hit) return
        const item: PresentationItem = {
          id: `verse-nav-${Date.now()}`,
          type: 'scripture',
          scripture: hit,
        }
        presentToScreen(screenId, item)
      } finally {
        setLoadingScreenId(null)
      }
    },
    [presentToScreen],
  )

  return { step, loadingScreenId }
}
