import { useCallback, useRef, useState } from 'react'
import { useSessionStore } from '../stores/sessionStore'

const API_BASE = 'http://localhost:8000'
const FIRST_TRIGGER = 1      // minimum words before first scan
const WORD_DELTA_TRIGGER = 2 // new words since last scan → fire immediately (no debounce)
const DEBOUNCE_MS = 400      // fallback: fire after pause if at least 1 new word
const TYPING_SESSION_ID = 'typing-session-001'

function wordCount(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length
}

/** Keep a 30-word sliding window: if text exceeds 30 words, return the last 20 */
function windowText(text: string): string {
  const words = text.trim().split(/\s+/).filter(Boolean)
  if (words.length > 30) {
    return words.slice(words.length - 20).join(' ')
  }
  return text
}

export function useTypingScanner() {
  const { addTypingHits, clearTypingHits } = useSessionStore()
  const [isScanning, setIsScanning] = useState(false)

  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const lastSentTextRef = useRef('')

  const flush = useCallback(
    async (fullText: string) => {
      const windowed = windowText(fullText)
      if (!windowed.trim()) return
      lastSentTextRef.current = fullText
      setIsScanning(true)
      try {
        const res = await fetch(
          `${API_BASE}/api/search?q=${encodeURIComponent(windowed)}&limit=3`,
        )
        if (res.ok) {
          const data = await res.json()
          if (data?.length) addTypingHits(data)
        }
      } catch {
        // network error — silently ignore
      } finally {
        setIsScanning(false)
      }
    },
    [addTypingHits],
  )

  const handleChange = useCallback(
    (e: React.ChangeEvent<HTMLTextAreaElement>) => {
      const fullText = e.target.value
      const count = wordCount(fullText)

      if (count < FIRST_TRIGGER) return

      if (timerRef.current) clearTimeout(timerRef.current)

      const prevCount = wordCount(lastSentTextRef.current)
      const delta = count - prevCount

      if (delta >= WORD_DELTA_TRIGGER) {
        // Two or more new words added — fire immediately
        flush(fullText)
      } else {
        // Typing pause debounce — fires on both additions AND deletions
        timerRef.current = setTimeout(() => {
          if (fullText !== lastSentTextRef.current) {
            flush(fullText)
          }
        }, DEBOUNCE_MS)
      }
    },
    [flush],
  )

  const handleClear = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current)
    lastSentTextRef.current = ''
    clearTypingHits()
  }, [clearTypingHits])

  return { handleChange, handleClear, isScanning }
}
