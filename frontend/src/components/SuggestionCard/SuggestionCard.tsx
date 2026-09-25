import { Monitor, Send } from 'lucide-react'
import type { ScriptureHit } from '../../types'
import { ConfidenceBadge } from '../common/ConfidenceBadge'
import { usePresentationStore } from '../../stores/presentationStore'
import { useSessionStore } from '../../stores/sessionStore'

interface Props {
  hit: ScriptureHit
  highlight?: boolean
}

export function SuggestionCard({ hit, highlight = false }: Props) {
  const { screens, presentToScreen, presentToAll } = usePresentationStore()
  const { logPresented } = useSessionStore()

  const handlePresent = (screenId: string) => {
    const item = { id: `pi-${hit.id}`, type: 'scripture' as const, scripture: hit }
    presentToScreen(screenId, item)
    logPresented(hit)
  }

  const handlePresentAll = () => {
    const item = { id: `pi-${hit.id}`, type: 'scripture' as const, scripture: hit }
    presentToAll(item)
    logPresented(hit)
  }

  return (
    <div
      className={`
        rounded-xl border transition-all duration-200 group
        ${highlight
          ? 'border-violet-500/60 bg-violet-950/40 shadow-lg shadow-violet-900/20'
          : 'border-white/8 bg-white/4 hover:border-white/15 hover:bg-white/6'}
      `}
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-2 px-3 pt-3 pb-2">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-white leading-tight">
            {hit.reference}
          </p>
          {(() => {
            const spans = hit.provenance_spans ?? []
            const precise = spans.filter((s) => !s.approximate)
            if (precise.length > 0) {
              return (
                <p className="text-[11px] text-white/40 mt-1 leading-relaxed">
                  <span className="text-white/30">matched: </span>
                  {precise.map((s, i) => (
                    <span key={i}>
                      {i > 0 && <span className="text-white/25"> … </span>}
                      <mark className="bg-violet-500/30 text-violet-200 rounded px-0.5 not-italic font-medium">
                        {s.text}
                      </mark>
                    </span>
                  ))}
                </p>
              )
            }
            if (hit.context_snippet) {
              return (
                <p className="text-[11px] text-white/40 mt-1 leading-relaxed">
                  {hit.context_snippet.slice(0, hit.phrase_start)}
                  <mark className="bg-violet-500/30 text-violet-200 rounded px-0.5 not-italic font-medium">
                    {hit.context_snippet.slice(hit.phrase_start, hit.phrase_end)}
                  </mark>
                  {hit.context_snippet.slice(hit.phrase_end)}
                </p>
              )
            }
            if (hit.original_phrase) {
              return (
                <p className="text-[11px] text-white/35 mt-0.5 italic truncate max-w-[180px]">
                  "{hit.original_phrase}"
                </p>
              )
            }
            return null
          })()}
        </div>
        <ConfidenceBadge method={hit.method} confidence={hit.confidence} />
      </div>

      {/* Verse text */}
      <p className="px-3 pb-2 text-xs text-white/70 leading-relaxed line-clamp-3">
        {hit.bible_text}
      </p>

      {/* Actions */}
      <div className="flex items-center gap-1.5 px-3 pb-3">
        <button
          onClick={handlePresentAll}
          className="flex items-center gap-1 text-[11px] bg-violet-600 hover:bg-violet-500 text-white px-2.5 py-1 rounded-lg font-medium transition-colors"
        >
          <Send size={11} />
          All Screens
        </button>
        {screens.filter((s) => s.active).map((screen) => (
          <button
            key={screen.id}
            onClick={() => handlePresent(screen.id)}
            title={`Send to ${screen.label}`}
            className="flex items-center gap-1 text-[11px] bg-white/8 hover:bg-white/15 text-white/70 px-2 py-1 rounded-lg transition-colors"
          >
            <Monitor size={11} />
            {screen.label.replace(' Screen', '')}
          </button>
        ))}
      </div>
    </div>
  )
}
