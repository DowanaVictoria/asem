import { useState, useCallback } from 'react'
import { Search, X } from 'lucide-react'
import { useSessionStore } from '../../stores/sessionStore'
import { useMockSearch } from '../../hooks/useMockSearch'
import { SuggestionCard } from '../SuggestionCard/SuggestionCard'

export function SearchPanel() {
  const { search } = useMockSearch()
  const { searchQuery, searchResults } = useSessionStore()
  const [inputValue, setInputValue] = useState('')

  const handleChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const val = e.target.value
      setInputValue(val)
      search(val)
    },
    [search]
  )

  const handleClear = () => {
    setInputValue('')
    search('')
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="px-4 py-3 border-b border-white/8">
        <div className="flex items-center gap-2">
          <Search size={14} className="text-violet-400" />
          <span className="text-xs font-semibold text-white/70 uppercase tracking-wider">
            Scripture Search
          </span>
        </div>
        {/* Search input */}
        <div className="relative mt-2">
          <Search
            size={13}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-white/30"
          />
          <input
            type="text"
            value={inputValue}
            onChange={handleChange}
            placeholder="Search by book, verse, or Twi text…"
            className="w-full bg-white/6 border border-white/10 rounded-xl pl-8 pr-8 py-2 text-xs text-white placeholder:text-white/30 focus:outline-none focus:border-violet-500/60 focus:bg-white/8 transition-all"
          />
          {inputValue && (
            <button
              onClick={handleClear}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-white/30 hover:text-white/60 transition-colors"
            >
              <X size={12} />
            </button>
          )}
        </div>
      </div>

      {/* Results */}
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2">
        {searchQuery && searchResults.length === 0 && (
          <p className="text-xs text-white/30 text-center py-8">No results found</p>
        )}
        {!searchQuery && (
          <div className="flex flex-col items-center justify-center h-full gap-3 text-white/25">
            <Search size={28} />
            <p className="text-xs">Type to search Twi scriptures</p>
          </div>
        )}
        {searchResults.map((hit) => (
          <SuggestionCard key={hit.id} hit={hit} />
        ))}
      </div>
    </div>
  )
}
