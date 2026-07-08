// ─── Scripture ────────────────────────────────────────────────────────────────

export type DetectionMethod =
  | 'gazetteer'
  | 'reference_vector'
  | 'content_vector'
  | 'quote_boundary'
  | 'direct_fuzzy_db'
  | 'anchor'
  | 'fused'
  | 'manual_search'

export interface ScriptureHit {
  id: string
  book: string
  chapter: number
  verse: number
  verse_end?: number
  reference: string         // e.g. "Yohane 3:16"
  bible_text: string        // actual verse text in Twi
  confidence: number        // 0–1
  method: DetectionMethod
  original_phrase?: string
  context_snippet?: string  // ~12 words surrounding the matched phrase
  phrase_start?: number     // char offset of match start within context_snippet
  phrase_end?: number       // char offset of match end within context_snippet
  source_chunk_id?: string  // which transcript chunk triggered this detection
}

// ─── Transcription ────────────────────────────────────────────────────────────

export interface TranscriptChunk {
  id: string
  text: string
  timestamp: number       // ms since session start
  is_final: boolean
}

// ─── Presentation ─────────────────────────────────────────────────────────────

export type PresentationItemType = 'scripture' | 'song' | 'announcement' | 'blank' | 'logo'

export interface PresentationItem {
  id: string
  type: PresentationItemType
  // scripture
  scripture?: ScriptureHit
  // song
  song_title?: string
  song_verse?: string
  song_text?: string
  // announcement / lower-third
  headline?: string
  subtext?: string
}

export interface Screen {
  id: string
  label: string           // "Main Screen", "Side Screen", etc.
  active: boolean
  current_item: PresentationItem | null
}

// ─── Service ──────────────────────────────────────────────────────────────────

export interface ServiceOrderItem {
  id: string
  label: string
  type: 'worship' | 'prayer' | 'sermon' | 'offering' | 'announcement' | 'other'
  done: boolean
}
