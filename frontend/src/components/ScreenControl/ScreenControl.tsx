import { Monitor, MonitorOff, ExternalLink, Trash2, PlusCircle, EyeOff } from 'lucide-react'
import { usePresentationStore } from '../../stores/presentationStore'

export function ScreenControl() {
  const { screens, toggleScreen, clearScreen, clearAll, addScreen } = usePresentationStore()

  const openScreenWindow = (screenId: string) => {
    window.open(`/screen/${screenId}`, `asem-${screenId}`, 'width=1280,height=720,menubar=no,toolbar=no')
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-white/8">
        <div className="flex items-center gap-2">
          <Monitor size={14} className="text-violet-400" />
          <span className="text-xs font-semibold text-white/70 uppercase tracking-wider">
            Screens
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            onClick={clearAll}
            title="Clear all screens"
            className="text-[11px] flex items-center gap-1 px-2 py-1 rounded-lg bg-white/6 hover:bg-red-500/20 text-white/40 hover:text-red-400 border border-white/8 hover:border-red-500/30 transition-all"
          >
            <EyeOff size={11} />
            Clear All
          </button>
          <button
            onClick={() => addScreen(`Screen ${screens.length + 1}`)}
            title="Add screen"
            className="text-[11px] flex items-center gap-1 px-2 py-1 rounded-lg bg-white/6 hover:bg-violet-500/20 text-white/40 hover:text-violet-300 border border-white/8 hover:border-violet-500/30 transition-all"
          >
            <PlusCircle size={11} />
            Add
          </button>
        </div>
      </div>

      {/* Screen list */}
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2">
        {screens.map((screen) => (
          <div
            key={screen.id}
            className={`rounded-xl border p-3 transition-all ${
              screen.active
                ? 'border-white/10 bg-white/4'
                : 'border-white/5 bg-white/2 opacity-50'
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                {screen.active ? (
                  <Monitor size={13} className="text-emerald-400" />
                ) : (
                  <MonitorOff size={13} className="text-white/30" />
                )}
                <span className="text-xs font-medium text-white/80">{screen.label}</span>
              </div>
              <div className="flex items-center gap-1">
                <button
                  onClick={() => openScreenWindow(screen.id)}
                  title="Open screen window"
                  className="p-1 rounded-md hover:bg-white/10 text-white/30 hover:text-white/70 transition-colors"
                >
                  <ExternalLink size={11} />
                </button>
                <button
                  onClick={() => toggleScreen(screen.id)}
                  title={screen.active ? 'Disable screen' : 'Enable screen'}
                  className="p-1 rounded-md hover:bg-white/10 text-white/30 hover:text-white/70 transition-colors"
                >
                  {screen.active ? <Monitor size={11} /> : <MonitorOff size={11} />}
                </button>
                <button
                  onClick={() => clearScreen(screen.id)}
                  title="Clear screen"
                  className="p-1 rounded-md hover:bg-red-500/20 text-white/30 hover:text-red-400 transition-colors"
                >
                  <Trash2 size={11} />
                </button>
              </div>
            </div>

            {/* Current content */}
            {screen.current_item ? (
              <div className="rounded-lg bg-violet-900/30 border border-violet-500/20 px-3 py-2">
                {screen.current_item.type === 'scripture' && screen.current_item.scripture ? (
                  <>
                    <p className="text-[11px] font-semibold text-violet-300">
                      {screen.current_item.scripture.reference}
                    </p>
                    <p className="text-[10px] text-white/50 mt-0.5 line-clamp-2">
                      {screen.current_item.scripture.bible_text}
                    </p>
                  </>
                ) : (
                  <p className="text-[11px] text-white/40">{screen.current_item.type}</p>
                )}
              </div>
            ) : (
              <div className="rounded-lg bg-white/4 border border-white/6 px-3 py-2">
                <p className="text-[11px] text-white/25 italic">No content</p>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
