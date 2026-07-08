import type { DetectionMethod } from '../../types'

const METHOD_LABELS: Record<DetectionMethod, string> = {
  anchor: 'Anchor',
  gazetteer: 'Ref',
  reference_vector: 'Vec·Ref',
  content_vector: 'Vec·Content',
  quote_boundary: 'Quote',
  direct_fuzzy_db: 'Fuzzy',
  fused: 'Fused',
  manual_search: 'Search',
}

const METHOD_COLORS: Record<DetectionMethod, string> = {
  anchor: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30',
  gazetteer: 'bg-blue-500/20 text-blue-300 border-blue-500/30',
  reference_vector: 'bg-violet-500/20 text-violet-300 border-violet-500/30',
  content_vector: 'bg-purple-500/20 text-purple-300 border-purple-500/30',
  quote_boundary: 'bg-amber-500/20 text-amber-300 border-amber-500/30',
  direct_fuzzy_db: 'bg-orange-500/20 text-orange-300 border-orange-500/30',
  fused: 'bg-indigo-500/20 text-indigo-300 border-indigo-500/30',
  manual_search: 'bg-sky-500/20 text-sky-300 border-sky-500/30',
}

interface Props {
  method: DetectionMethod
  confidence: number
}

export function ConfidenceBadge({ method, confidence }: Props) {
  const pct = Math.round(confidence * 100)
  const barColor =
    pct >= 90 ? 'bg-emerald-400' : pct >= 70 ? 'bg-amber-400' : 'bg-red-400'

  return (
    <div className="flex items-center gap-2">
      <span
        className={`text-[10px] font-medium px-1.5 py-0.5 rounded border ${METHOD_COLORS[method]}`}
      >
        {METHOD_LABELS[method]}
      </span>
      <div className="flex items-center gap-1.5">
        <div className="w-16 h-1 rounded-full bg-white/10 overflow-hidden">
          <div
            className={`h-full rounded-full transition-all ${barColor}`}
            style={{ width: `${pct}%` }}
          />
        </div>
        <span className="text-[10px] text-white/40">{pct}%</span>
      </div>
    </div>
  )
}
