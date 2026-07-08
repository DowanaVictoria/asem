import { useNavigate } from 'react-router-dom'
import { Monitor, Mic, Search, BookOpen } from 'lucide-react'

export function LandingView() {
  const navigate = useNavigate()

  return (
    <div className="min-h-screen bg-[#0f0d1a] flex flex-col items-center justify-center px-6 py-12">
      {/* Logo */}
      <div className="mb-10 text-center">
        <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-violet-600/20 border border-violet-500/30 mb-4">
          <span className="text-3xl">✝</span>
        </div>
        <h1 className="text-4xl font-bold text-white tracking-tight">Asem System</h1>
        <p className="text-white/40 mt-2 text-sm max-w-sm mx-auto">
          Live TWI transcription & scripture presentation for church services
        </p>
      </div>

      {/* Feature pills */}
      <div className="flex flex-wrap justify-center gap-2 mb-10">
        {[
          { icon: <Mic size={13} />, label: 'Live ASR Transcription' },
          { icon: <BookOpen size={13} />, label: 'AI Scripture Detection' },
          { icon: <Search size={13} />, label: 'Scripture Search' },
          { icon: <Monitor size={13} />, label: 'Multi-Screen Output' },
        ].map((f) => (
          <span
            key={f.label}
            className="flex items-center gap-1.5 text-xs text-white/50 bg-white/6 border border-white/10 px-3 py-1.5 rounded-full"
          >
            <span className="text-violet-400">{f.icon}</span>
            {f.label}
          </span>
        ))}
      </div>

      {/* Action buttons */}
      <div className="flex flex-col sm:flex-row gap-3">
        <button
          onClick={() => navigate('/operator')}
          className="flex items-center gap-2 bg-violet-600 hover:bg-violet-500 text-white px-8 py-3 rounded-xl font-semibold text-sm transition-colors shadow-lg shadow-violet-900/40"
        >
          <Mic size={16} />
          Open Operator View
        </button>
        <button
          onClick={() =>
            window.open('/screen/screen-1', 'asem-screen-1', 'width=1280,height=720,menubar=no,toolbar=no')
          }
          className="flex items-center gap-2 bg-white/8 hover:bg-white/12 text-white/70 border border-white/12 px-8 py-3 rounded-xl font-semibold text-sm transition-colors"
        >
          <Monitor size={16} />
          Open Main Screen
        </button>
      </div>

      {/* Tip */}
      <p className="mt-8 text-[11px] text-white/20 text-center max-w-xs">
        Open a screen window, then use the Operator View to present scriptures in real-time
      </p>
    </div>
  )
}
