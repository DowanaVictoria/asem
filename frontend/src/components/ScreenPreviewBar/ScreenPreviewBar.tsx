import { ExternalLink, Trash2, Monitor, MonitorOff, PlusCircle, EyeOff, X, ChevronLeft, ChevronRight } from 'lucide-react'
import { usePresentationStore } from '../../stores/presentationStore'
import { useVerseNav } from '../../hooks/useVerseNav'
import type { Screen, ScriptureHit } from '../../types'

export function ScreenPreviewBar() {
  const { screens, toggleScreen, clearScreen, clearAll, addScreen, removeScreen } = usePresentationStore()
  const { step, loadingScreenId } = useVerseNav()

  const openScreenWindow = (screenId: string) => {
    window.open(`/screen/${screenId}`, `asem-${screenId}`, 'width=1280,height=720,menubar=no,toolbar=no')
  }

  return (
    <div className="px-4 py-4">
      {/* Section header */}
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <Monitor size={13} className="text-violet-400" />
          <span className="text-xs font-semibold text-white/60 uppercase tracking-wider">
            Output Screens
          </span>
          <span className="text-[10px] text-white/25">{screens.filter(s => s.active).length} active</span>
        </div>
        <button
          onClick={clearAll}
          className="flex items-center gap-1 text-[11px] px-2 py-1 rounded-lg bg-white/5 hover:bg-red-500/15 text-white/35 hover:text-red-400 border border-white/8 hover:border-red-500/25 transition-all"
        >
          <EyeOff size={10} />
          Clear All
        </button>
      </div>

      {/* Screen cards row */}
      <div className="flex items-start gap-3 overflow-x-auto pb-1">
        {screens.map((screen) => (
          <ScreenCard
            key={screen.id}
            screen={screen}
            onOpen={() => openScreenWindow(screen.id)}
            onToggle={() => toggleScreen(screen.id)}
            onClear={() => clearScreen(screen.id)}
            onRemove={() => removeScreen(screen.id)}
            onStepVerse={step}
            verseNavLoading={loadingScreenId === screen.id}
          />
        ))}

        {/* Add screen card */}
        <button
          onClick={() => addScreen(`Screen ${screens.length + 1}`)}
          className="w-[340px] shrink-0 flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-white/10 hover:border-violet-500/40 hover:bg-violet-500/5 transition-all text-white/25 hover:text-violet-400"
          style={{ aspectRatio: '16/9' }}
        >
          <PlusCircle size={24} />
          <span className="text-xs font-medium">Add Screen</span>
        </button>
      </div>
    </div>
  )
}

interface ScreenCardProps {
  screen: Screen
  onOpen: () => void
  onToggle: () => void
  onClear: () => void
  onRemove: () => void
  onStepVerse: (screenId: string, current: ScriptureHit, direction: 'next' | 'prev') => void
  verseNavLoading: boolean
}

function ScreenCard({ screen, onOpen, onToggle, onClear, onRemove, onStepVerse, verseNavLoading }: ScreenCardProps) {
  const hasContent = screen.current_item !== null
  const scripture = screen.current_item?.type === 'scripture' ? screen.current_item.scripture : null

  return (
    <div className={`w-[340px] shrink-0 transition-all ${!screen.active ? 'opacity-40' : ''}`}>
      {/* Monitor bezel */}
      <div
        className={`
          rounded-xl border-2 overflow-hidden transition-all
          ${hasContent
            ? 'border-violet-500/50 shadow-lg shadow-violet-900/30'
            : 'border-white/12'}
        `}
        style={{ background: '#070510' }}
      >
        {/* Screen area — 16:9 */}
        <div className="relative w-full" style={{ aspectRatio: '16/9' }}>
          {scripture ? (
            /* Scripture preview */
            <div className="absolute inset-0 flex flex-col items-center justify-center px-5 gap-2 bg-[#0a0818]">
              <p className="text-[11px] font-bold text-violet-300 uppercase tracking-widest text-center">
                {scripture.reference}
              </p>
              <p className="text-[10px] text-white/70 text-center leading-relaxed line-clamp-4">
                {scripture.bible_text}
              </p>

              {/* Manual verse navigation — step to the next/previous verse */}
              <button
                onClick={(e) => {
                  e.stopPropagation()
                  onStepVerse(screen.id, scripture, 'prev')
                }}
                disabled={verseNavLoading}
                title="Previous verse"
                className="absolute left-1.5 top-1/2 -translate-y-1/2 p-1.5 rounded-full bg-black/50 hover:bg-black/70 text-white/60 hover:text-white border border-white/10 transition-colors disabled:opacity-30 disabled:cursor-not-allowed"
              >
                <ChevronLeft size={14} />
              </button>
              <button
                onClick={(e) => {
                  e.stopPropagation()
                  onStepVerse(screen.id, scripture, 'next')
                }}
                disabled={verseNavLoading}
                title="Next verse"
                className="absolute right-1.5 top-1/2 -translate-y-1/2 p-1.5 rounded-full bg-black/50 hover:bg-black/70 text-white/60 hover:text-white border border-white/10 transition-colors disabled:opacity-30 disabled:cursor-not-allowed"
              >
                <ChevronRight size={14} />
              </button>
            </div>
          ) : screen.current_item?.type === 'announcement' ? (
            <div className="absolute inset-0 flex flex-col items-center justify-center px-5 bg-[#0a0818]">
              <p className="text-xs font-semibold text-white text-center line-clamp-2">
                {screen.current_item.headline}
              </p>
            </div>
          ) : (
            /* Blank state */
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-1.5 bg-[#0a0818]">
              <span className="text-white/10 text-2xl">✝</span>
              <span className="text-[10px] text-white/10 tracking-widest uppercase">Asem</span>
            </div>
          )}

          {/* Active/inactive overlay */}
          {!screen.active && (
            <div className="absolute inset-0 bg-black/60 flex items-center justify-center">
              <MonitorOff size={16} className="text-white/30" />
            </div>
          )}
        </div>
      </div>

      {/* Below bezel: label + controls */}
      <div className="flex items-center justify-between mt-1.5 px-0.5">
        <div className="flex items-center gap-1.5 min-w-0">
          {/* Active indicator dot */}
          <span
            className={`w-1.5 h-1.5 rounded-full shrink-0 ${
              screen.active ? 'bg-emerald-400' : 'bg-white/20'
            }`}
          />
          <span className="text-[11px] text-white/60 truncate">{screen.label}</span>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          <button
            onClick={onOpen}
            title="Open in new window"
            className="p-1 rounded hover:bg-white/8 text-white/25 hover:text-white/60 transition-colors"
          >
            <ExternalLink size={10} />
          </button>
          <button
            onClick={onToggle}
            title={screen.active ? 'Disable' : 'Enable'}
            className="p-1 rounded hover:bg-white/8 text-white/25 hover:text-white/60 transition-colors"
          >
            {screen.active ? <Monitor size={10} /> : <MonitorOff size={10} />}
          </button>
          <button
            onClick={onClear}
            title="Clear content"
            className="p-1 rounded hover:bg-white/8 text-white/25 hover:text-white/60 transition-colors"
          >
            <Trash2 size={10} />
          </button>
          <button
            onClick={onRemove}
            title="Remove screen"
            className="p-1 rounded hover:bg-red-500/15 text-white/25 hover:text-red-400 transition-colors"
          >
            <X size={10} />
          </button>
        </div>
      </div>
    </div>
  )
}
