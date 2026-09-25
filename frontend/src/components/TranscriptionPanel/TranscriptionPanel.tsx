import { useEffect, useRef, useMemo } from 'react'
import type { ReactNode } from 'react'
import { Mic, MicOff, Radio, BookOpen, FileAudio, ChevronDown, Square, Pause, Play } from 'lucide-react'
import { useSessionStore } from '../../stores/sessionStore'
import type { AudioDevice } from '../../hooks/useAudioCapture'

/** Render `text` with the given character ranges wrapped in <mark>. Ranges are
 *  clamped and de-overlapped; anything outside a range renders as plain text. */
function renderHighlighted(text: string, ranges: { start: number; end: number }[]): ReactNode {
  if (ranges.length === 0) return text
  const sorted = [...ranges].sort((a, b) => a.start - b.start)
  const parts: ReactNode[] = []
  let cursor = 0
  sorted.forEach((r, i) => {
    const start = Math.max(cursor, Math.min(r.start, text.length))
    const end = Math.max(start, Math.min(r.end, text.length))
    if (start > cursor) parts.push(text.slice(cursor, start))
    if (end > start) {
      parts.push(
        <mark key={i} className="bg-violet-500/25 text-violet-300 rounded px-0.5">
          {text.slice(start, end)}
        </mark>
      )
    }
    cursor = Math.max(cursor, end)
  })
  if (cursor < text.length) parts.push(text.slice(cursor))
  return parts
}

const ASR_MODELS = [
  { value: 'mock',    label: 'Mock (demo)' },
  { value: 'mms',     label: 'MMS — facebook/mms-1b-all' },
  { value: 'whisper', label: 'Whisper — Twi-trained' },
  { value: 'api',     label: 'External API' },
]

interface Props {
  onStart:        (sessionId?: string) => void
  onStop:         (sessionId?: string) => void
  onPause?:       () => void
  onResume?:      () => void
  isPaused?:      boolean
  micError?:      string | null
  fileMode?:      boolean
  fileName?:      string | null
  fileProgress?:  number
  fileDuration?:  number
  fileElapsed?:   number
  devices?:       AudioDevice[]
  deviceId?:      string
  onDeviceChange?:(id: string) => void
  onFileSelect?:  (file: File) => void
  selectedModel?: string
  onModelChange?: (model: string) => void
}

function fmt(sec: number) {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}

export function TranscriptionPanel({
  onStart, onStop, onPause, onResume, isPaused = false, micError,
  fileMode, fileName, fileProgress = 0, fileDuration = 0, fileElapsed = 0,
  devices = [], deviceId = 'default', onDeviceChange,
  onFileSelect,
  selectedModel = 'mock', onModelChange,
}: Props) {
  const { isLive, isModelLoading, transcript, scriptureHits } = useSessionStore()
  const bottomRef  = useRef<HTMLDivElement>(null)

  // chunk_id → the verse refs matched from it + the exact char ranges to
  // highlight. Built from every hit's provenance_spans, so a match that
  // straddles two chunks highlights the right piece of each. Hits whose
  // spans are all `approximate` (layer couldn't localize) get their
  // reference tagged on the triggering chunk but no highlight.
  const chunkSpanMap = useMemo(() => {
    const map = new Map<string, { refs: Set<string>; ranges: { start: number; end: number }[] }>()
    const ensure = (id: string) => {
      let e = map.get(id)
      if (!e) { e = { refs: new Set(), ranges: [] }; map.set(id, e) }
      return e
    }
    for (const hit of scriptureHits) {
      const spans = hit.provenance_spans ?? []
      const precise = spans.filter((s) => !s.approximate)
      if (precise.length > 0) {
        for (const s of precise) {
          const e = ensure(s.chunk_id)
          e.refs.add(hit.reference)
          e.ranges.push({ start: s.char_start, end: s.char_end })
        }
      } else if (hit.source_chunk_id) {
        ensure(hit.source_chunk_id).refs.add(hit.reference)
      }
    }
    return map
  }, [scriptureHits])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [transcript])

  const latest = transcript[transcript.length - 1]

  const handleToggle = () => {
    if (isLive) onStop()
    else onStart()
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file || !onFileSelect) return
    onFileSelect(file)
    // Reset so the same file can be re-selected
    e.target.value = ''
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-white/8">
        <div className="flex items-center gap-2">
          <Radio size={14} className="text-violet-400" />
          <span className="text-xs font-semibold text-white/70 uppercase tracking-wider">
            Live Transcription
          </span>
          {isLive && (
            <span className="flex items-center gap-1 text-[10px] text-emerald-400">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
              {fileMode ? 'FILE' : 'LIVE'}
            </span>
          )}
        </div>
        <button
          onClick={handleToggle}
          disabled={isModelLoading}
          className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg font-medium transition-all ${
            isModelLoading
              ? 'bg-yellow-600/20 border border-yellow-500/40 text-yellow-400 cursor-not-allowed'
              : isLive
                ? 'bg-red-600/20 border border-red-500/40 text-red-400 hover:bg-red-600/30'
                : 'bg-emerald-600/20 border border-emerald-500/40 text-emerald-400 hover:bg-emerald-600/30'
          }`}
        >
          {isModelLoading
            ? <><span className="w-2 h-2 rounded-full border border-yellow-400 border-t-transparent animate-spin" />Loading…</>
            : isLive
              ? <><MicOff size={12} />Stop</>
              : <><Mic size={12} />Start</>
          }
        </button>
      </div>

      {/* Audio source controls */}
      <div className="px-4 pt-3 pb-2 space-y-2 shrink-0">
          {/* Device selector */}
          {devices.length > 0 && (
            <div className="relative">
              <select
                value={deviceId}
                onChange={(e) => onDeviceChange?.(e.target.value)}
                className="w-full appearance-none bg-white/6 border border-white/10 rounded-lg px-3 py-1.5 text-[11px] text-white/60 pr-7 focus:outline-none focus:border-violet-500/40 cursor-pointer"
              >
                <option value="default">Default microphone</option>
                {devices.map((d) => (
                  <option key={d.deviceId} value={d.deviceId}>{d.label}</option>
                ))}
              </select>
              <ChevronDown size={11} className="absolute right-2 top-1/2 -translate-y-1/2 text-white/30 pointer-events-none" />
            </div>
          )}

          {/* File input */}
          <label className="flex items-center gap-2 w-full px-3 py-1.5 rounded-lg bg-white/4 border border-white/8 hover:border-violet-500/30 hover:bg-violet-950/30 text-[11px] text-white/40 hover:text-white/60 transition-all cursor-pointer">
            <FileAudio size={11} />
            {fileName ? (
              <span className="truncate text-violet-300">{fileName}</span>
            ) : (
              <span>Use audio file instead…</span>
            )}
            <input
              type="file"
              accept="audio/*"
              className="hidden"
              onChange={handleFileChange}
            />
          </label>

          {/* Model selector */}
          <div className="relative">
            <select
              value={selectedModel}
              onChange={(e) => onModelChange?.(e.target.value)}
              disabled={isLive}
              className="w-full appearance-none bg-white/6 border border-white/10 rounded-lg px-3 py-1.5 text-[11px] text-white/60 pr-7 focus:outline-none focus:border-violet-500/40 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {ASR_MODELS.map((m) => (
                <option key={m.value} value={m.value}>{m.label}</option>
              ))}
            </select>
            <ChevronDown size={11} className="absolute right-2 top-1/2 -translate-y-1/2 text-white/30 pointer-events-none" />
          </div>


        </div>

      {/* Mic error banner */}
      {micError && (
        <div className="mx-4 mt-2 px-3 py-2 rounded-lg bg-red-900/30 border border-red-500/30 text-[11px] text-red-400">
          {micError}
        </div>
      )}

      {/* File playback progress */}
      {fileMode && fileDuration > 0 && (
        <div className="px-4 pt-3 pb-1 shrink-0">
          <div className="flex items-center justify-between text-[10px] text-white/30 mb-1">
            <span className="flex items-center gap-1">
              <FileAudio size={9} className="text-violet-400" />
              <span className="text-violet-300/70 truncate max-w-[140px]">{fileName}</span>
            </span>
            <div className="flex items-center gap-1.5">
              <span>{fmt(fileElapsed)} / {fmt(fileDuration)}</span>
              <button
                onClick={() => isPaused ? onResume?.() : onPause?.()}
                className="flex items-center justify-center w-4 h-4 rounded bg-violet-600/20 border border-violet-500/40 text-violet-400 hover:bg-violet-600/30 transition-all"
                title={isPaused ? 'Resume playback' : 'Pause playback'}
              >
                {isPaused ? <Play size={8} fill="currentColor" /> : <Pause size={8} />}
              </button>
              <button
                onClick={() => onStop()}
                className="flex items-center justify-center w-4 h-4 rounded bg-red-600/20 border border-red-500/40 text-red-400 hover:bg-red-600/30 transition-all"
                title="Stop playback"
              >
                <Square size={8} fill="currentColor" />
              </button>
            </div>
          </div>
          <div className="h-1 rounded-full bg-white/8 overflow-hidden">
            <div
              className="h-full bg-violet-500 rounded-full transition-all duration-500"
              style={{ width: `${fileProgress * 100}%` }}
            />
          </div>
        </div>
      )}

      {/* Live current text */}
      {latest && (
        <div className="px-4 pt-3 pb-2">
          <div className="rounded-xl bg-violet-950/50 border border-violet-500/20 p-4">
            <p className="text-sm font-medium text-white leading-relaxed">
              {latest.text}
              {isLive && (
                <span className="inline-block w-0.5 h-4 bg-violet-400 ml-1 animate-pulse align-middle" />
              )}
            </p>
          </div>
        </div>
      )}

      {/* History */}
      <div className="flex-1 overflow-y-auto px-4 pb-4 space-y-1 mt-2">
        {transcript.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full gap-3 text-white/25">
            <Mic size={32} />
            <p className="text-xs text-center">
              {isLive ? 'Listening…' : 'Press Start to begin transcription'}
            </p>
          </div>
        )}
        {transcript.slice(0, -1).reverse().map((chunk) => {
          const entry = chunkSpanMap.get(chunk.id)
          if (!entry) {
            return (
              <p key={chunk.id} className="text-[11px] text-white/30 leading-relaxed py-0.5">
                {chunk.text}
              </p>
            )
          }
          return (
            <div key={chunk.id} className="py-0.5">
              <p className="text-[11px] text-white/40 leading-relaxed">
                {renderHighlighted(chunk.text, entry.ranges)}
              </p>
              <span className="inline-flex items-center gap-1 text-[10px] text-violet-400/70 mt-0.5">
                <BookOpen size={9} />
                {[...entry.refs].join(', ')}
              </span>
            </div>
          )
        })}
        <div ref={bottomRef} />
      </div>
    </div>
  )
}
