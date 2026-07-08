import { useState, useCallback } from 'react'
import { Sparkles } from 'lucide-react'
import { useSessionStore } from '../../stores/sessionStore'
import { useSearch } from '../../hooks/useSearch'
import { SuggestionCard } from '../SuggestionCard/SuggestionCard'

export function ScripturePanel() {
  const { search } = useSearch()
  const { isLive, scriptureHits, searchQuery, searchResults, clearScriptureHits } = useSessionStore()
  const [inputValue, setInputValue] = useState('')

  const handleChange = useCallback(
    (e: React.ChangeEvent<HTMLTextAreaElement>) => {
      const val = e.target.value
      setInputValue(val)
      search(val)
    },
    [search]
  )

  const isSearching = searchQuery.trim().length > 0
  const items = isSearching ? searchResults : [...scriptureHits].reverse()
  const label = isSearching
    ? `Results for "${searchQuery}"`
    : `Live Suggestions (${scriptureHits.length})`

  return (
    <div className="flex flex-col h-full">
      {/* Search bar */}
      <div className="px-4 pt-3 pb-2 shrink-0">
        <textarea
          value={inputValue}
          onChange={handleChange}
          placeholder="Search by context, keyword, or Twi phrase…"
          rows={4}
          className="w-full bg-white/6 border border-white/10 rounded-xl px-3 py-2.5 text-sm text-white placeholder:text-white/30 focus:outline-none focus:border-violet-500/60 focus:bg-white/8 transition-all resize-none leading-relaxed"
        />
      </div>

      {/* Label row */}
      <div className="flex items-center gap-2 px-4 pb-2 shrink-0">
        <div className="flex items-center gap-1.5">
          {!isSearching && isLive && scriptureHits.length > 0 && (
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
          )}
          <span className="text-[11px] text-white/35 font-medium">{label}</span>
        </div>
        <div className="flex-1 h-px bg-white/6" />
        {!isSearching && scriptureHits.length > 0 && (
          <button
            onClick={clearScriptureHits}
            className="text-[10px] text-white/25 hover:text-white/60 transition-colors shrink-0"
          >
            Clear
          </button>
        )}
      </div>

      {/* Suggestions list */}
      <div className="flex-1 overflow-y-auto px-4 pb-4 space-y-2">
        {items.length === 0 && !isSearching && (
          <div className="flex flex-col items-center justify-center h-full gap-3 text-white/20">
            <Sparkles size={28} />
            <p className="text-xs text-center">
              Detected scriptures will appear here<br />as the preacher speaks.<br />
              <span className="text-white/15">Click a card to send it to the screen.</span>
            </p>
          </div>
        )}
        {items.length === 0 && isSearching && (
          <p className="text-xs text-white/30 text-center py-8">No results found</p>
        )}
        {items.map((hit, i) => (
          <SuggestionCard
            key={hit.id}
            hit={hit}
            highlight={!isSearching && i === 0}
          />
        ))}
      </div>
    </div>
  )
}
