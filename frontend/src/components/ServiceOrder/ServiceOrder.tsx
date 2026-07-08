import { CheckCircle2, Circle, BookOpen, Music, Heart, DollarSign, Megaphone, MoreHorizontal } from 'lucide-react'
import { useSessionStore } from '../../stores/sessionStore'
import type { ServiceOrderItem } from '../../types'

const TYPE_ICONS: Record<ServiceOrderItem['type'], React.ReactNode> = {
  worship: <Music size={12} />,
  prayer: <Heart size={12} />,
  sermon: <BookOpen size={12} />,
  offering: <DollarSign size={12} />,
  announcement: <Megaphone size={12} />,
  other: <MoreHorizontal size={12} />,
}

export function ServiceOrder() {
  const { serviceOrder, markServiceItem } = useSessionStore()
  const done = serviceOrder.filter((i) => i.done).length

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-white/8">
        <div className="flex items-center gap-2">
          <BookOpen size={14} className="text-violet-400" />
          <span className="text-xs font-semibold text-white/70 uppercase tracking-wider">
            Order of Service
          </span>
        </div>
        <span className="text-[10px] text-white/30">
          {done}/{serviceOrder.length}
        </span>
      </div>

      {/* Progress bar */}
      <div className="h-0.5 bg-white/6">
        <div
          className="h-full bg-violet-500 transition-all"
          style={{ width: `${serviceOrder.length ? (done / serviceOrder.length) * 100 : 0}%` }}
        />
      </div>

      {/* Items */}
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-1">
        {serviceOrder.map((item, index) => (
          <button
            key={item.id}
            onClick={() => markServiceItem(item.id, !item.done)}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-all ${
              item.done
                ? 'opacity-40 hover:opacity-60'
                : 'hover:bg-white/6'
            }`}
          >
            <span className="text-white/25 text-[10px] w-4 shrink-0">{index + 1}</span>
            <span className={`shrink-0 ${item.done ? 'text-emerald-400' : 'text-white/20'}`}>
              {item.done ? <CheckCircle2 size={14} /> : <Circle size={14} />}
            </span>
            <span className={`text-white/30 shrink-0 ${item.done ? 'text-emerald-400/50' : ''}`}>
              {TYPE_ICONS[item.type]}
            </span>
            <span
              className={`text-xs leading-tight flex-1 ${
                item.done ? 'line-through text-white/30' : 'text-white/70'
              }`}
            >
              {item.label}
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}
