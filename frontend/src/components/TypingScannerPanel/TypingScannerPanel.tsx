import { useRef } from 'react'
import { Keyboard, X, Loader2, Sparkles, Search } from 'lucide-react'
import { useSessionStore } from '../../stores/sessionStore'
import { useTypingScanner } from '../../hooks/useTypingScanner'
import { SuggestionCard } from '../SuggestionCard/SuggestionCard'

export function TypingScannerPanel() {
  const { typingHits } = useSessionStore()
  const { handleChange, handleClear, isScanning } = useTypingScanner()
  const textareaRef = useRef<HTMLInputElement>(null)

  const onClear = async () => {
    await handleClear()
    if (textareaRef.current) textareaRef.current.value = ''
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-white/8 shrink-0">
        <div className="flex items-center gap-2">
          <Keyboard size={13} className="text-violet-400" />
          <span className="text-xs font-semibold text-white/60 uppercase tracking-wider">
            Bible Search
          </span>
          {isScanning && (
            <Loader2 size={11} className="text-violet-400 animate-spin" />
          )}
        </div>
        <button
          onClick={onClear}
          className="flex items-center gap-1 text-[11px] px-2 py-1 rounded-lg bg-white/5 hover:bg-red-500/15 text-white/35 hover:text-red-400 border border-white/8 hover:border-red-500/25 transition-all"
        >
          <X size={10} />
          Clear
        </button>
      </div>

      {/* Search input */}
      <div className="px-4 pt-3 pb-2 shrink-0">
        <div className="relative">
          <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-white/30" />
          <input
            ref={textareaRef}
            type="text"
            onChange={(e) => handleChange(e as unknown as React.ChangeEvent<HTMLTextAreaElement>)}
            placeholder="Type a book, reference, or verse… e.g. John 3:16"
            className="w-full bg-white/6 border border-white/10 rounded-xl pl-8 pr-8 py-2.5 text-sm text-white placeholder:text-white/25 focus:outline-none focus:border-violet-500/60 focus:bg-white/8 transition-all"
          />
        </div>
        <p className="text-[10px] text-white/20 mt-1 px-0.5">
          Results appear after a short pause as you type
        </p>
      </div>

      {/* Label row */}
      <div className="flex items-center gap-2 px-4 pb-2 shrink-0">
        <span className="text-[11px] text-white/35 font-medium">
          Results ({typingHits.length})
        </span>
        <div className="flex-1 h-px bg-white/6" />
        {typingHits.length > 0 && (
          <button
            onClick={onClear}
            className="flex items-center gap-1 text-[10px] px-2 py-0.5 rounded bg-white/5 hover:bg-red-500/15 text-white/35 hover:text-red-400 border border-white/8 hover:border-red-500/25 transition-all"
          >
            <X size={9} />
            Clear
          </button>
        )}
      </div>

      {/* Hits list */}
      <div className="flex-1 overflow-y-auto px-4 pb-4 space-y-2">
        {typingHits.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full gap-3 text-white/20">
            <Sparkles size={28} />
            <p className="text-xs text-center">
              Scripture suggestions will appear here<br />as you type
            </p>
          </div>
        )}
        {typingHits.map((hit, i) => (
          <SuggestionCard key={hit.id} hit={hit} highlight={i === 0} />
        ))}
      </div>
    </div>
  )
}
