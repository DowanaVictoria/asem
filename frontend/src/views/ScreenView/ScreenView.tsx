import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import type { PresentationItem } from '../../types'

type BroadcastMsg =
  | { type: 'PRESENT'; screenId: string; item: PresentationItem }
  | { type: 'CLEAR'; screenId: string }
  | { type: 'PRESENT_ALL'; item: PresentationItem }
  | { type: 'CLEAR_ALL' }

export function ScreenView() {
  const { screenId } = useParams<{ screenId: string }>()

  // Restore last-pushed content immediately on open
  const [current, setCurrent] = useState<PresentationItem | null>(() => {
    try {
      const saved = localStorage.getItem(`asem-screen-${screenId}`)
      return saved ? JSON.parse(saved) : null
    } catch {
      return null
    }
  })

  useEffect(() => {
    const bc = new BroadcastChannel('asem-presentation')

    bc.onmessage = (e: MessageEvent<BroadcastMsg>) => {
      const msg = e.data
      switch (msg.type) {
        case 'PRESENT':
          if (msg.screenId === screenId) setCurrent(msg.item)
          break
        case 'CLEAR':
          if (msg.screenId === screenId) setCurrent(null)
          break
        case 'PRESENT_ALL':
          setCurrent(msg.item)
          break
        case 'CLEAR_ALL':
          setCurrent(null)
          break
      }
    }

    return () => bc.close()
  }, [screenId])

  return (
    <div className="flex items-center justify-center min-h-screen bg-[#0a0818] overflow-hidden select-none">
      {current === null ? (
        <BlankState />
      ) : current.type === 'scripture' && current.scripture ? (
        <ScriptureDisplay
          reference={current.scripture.reference}
          text={current.scripture.bible_text}
        />
      ) : current.type === 'announcement' ? (
        <AnnouncementDisplay
          headline={current.headline ?? ''}
          subtext={current.subtext}
        />
      ) : (
        <BlankState />
      )}
    </div>
  )
}

function BlankState() {
  return (
    <div className="flex flex-col items-center gap-4 opacity-10">
      {/* Church cross / logo placeholder */}
      <div className="w-16 h-16 border-2 border-white/30 rounded-full flex items-center justify-center">
        <span className="text-2xl font-light text-white">✝</span>
      </div>
      <p className="text-white/40 text-sm tracking-widest uppercase">Asem System</p>
    </div>
  )
}

function ScriptureDisplay({ reference, text }: { reference: string; text: string }) {
  return (
    <div className="max-w-4xl mx-auto px-12 text-center animate-fade-in">
      {/* Verse text */}
      <p className="text-3xl md:text-4xl lg:text-5xl text-white font-light leading-relaxed mb-10 tracking-wide">
        "{text}"
      </p>
      {/* Reference */}
      <div className="inline-flex items-center gap-3">
        <div className="h-px w-12 bg-violet-400/60" />
        <p className="text-lg md:text-xl text-violet-300 font-semibold tracking-widest uppercase">
          {reference}
        </p>
        <div className="h-px w-12 bg-violet-400/60" />
      </div>
    </div>
  )
}

function AnnouncementDisplay({ headline, subtext }: { headline: string; subtext?: string }) {
  return (
    <div className="max-w-3xl mx-auto px-12 text-center animate-fade-in">
      <p className="text-4xl md:text-5xl text-white font-semibold leading-tight mb-4">
        {headline}
      </p>
      {subtext && (
        <p className="text-xl text-white/60 leading-relaxed">{subtext}</p>
      )}
    </div>
  )
}
