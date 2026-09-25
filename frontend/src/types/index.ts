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
  | 'verse_nav'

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
  provenance_spans?: ProvenanceSpan[]  // exact source text of the match, per chunk
  source_chunk_id?: string  // which transcript chunk triggered this detection
}

export interface ProvenanceSpan {
  chunk_id: string
  char_start: number   // offset within that chunk's raw text
  char_end: number
  text: string
  approximate?: boolean  // true = layer couldn't localize; whole-chunk fallback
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
