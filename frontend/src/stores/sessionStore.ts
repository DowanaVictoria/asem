import { create } from 'zustand'
import type { TranscriptChunk, ScriptureHit, ServiceOrderItem } from '../types'
import { MOCK_SERVICE_ORDER } from '../mocks/transcription'

interface SessionState {
  isLive: boolean
  isModelLoading: boolean
  activeModel: string
  transcript: TranscriptChunk[]
  scriptureHits: ScriptureHit[]
  typingHits: ScriptureHit[]
  presentedLog: ScriptureHit[]
  serviceOrder: ServiceOrderItem[]
  searchQuery: string
  searchResults: ScriptureHit[]

  setLive: (live: boolean) => void
  setModelLoading: (loading: boolean) => void
  setActiveModel: (model: string) => void
  addChunk: (chunk: TranscriptChunk) => void
  addScriptureHits: (hits: ScriptureHit[]) => void
  clearScriptureHits: () => void
  addTypingHits: (hits: ScriptureHit[]) => void  // replaces current hits with latest top-N
  clearTypingHits: () => void
  logPresented: (hit: ScriptureHit) => void
  markServiceItem: (id: string, done: boolean) => void
  setSearchQuery: (q: string) => void
  setSearchResults: (results: ScriptureHit[]) => void
  clearSession: () => void
}

export const useSessionStore = create<SessionState>((set) => ({
  isLive: false,
  isModelLoading: false,
  activeModel: 'mock',
  transcript: [],
  scriptureHits: [],
  typingHits: [],
  presentedLog: [],
  serviceOrder: MOCK_SERVICE_ORDER,
  searchQuery: '',
  searchResults: [],

  setLive: (live) => set({ isLive: live }),
  setModelLoading: (loading) => set({ isModelLoading: loading }),
  setActiveModel: (model) => set({ activeModel: model }),

  addChunk: (chunk) =>
    set((s) => ({
      transcript: [...s.transcript.slice(-200), chunk], // keep last 200 chunks
    })),

  addScriptureHits: (hits) =>
    set((s) => {
      const existing = new Map(s.scriptureHits.map((h) => [h.id, h]))
      for (const h of hits) existing.set(h.id, h)   // new hit wins on duplicate id
      return { scriptureHits: Array.from(existing.values()) }
    }),

  clearScriptureHits: () => set({ scriptureHits: [] }),

  addTypingHits: (hits) => set({ typingHits: hits }),

  clearTypingHits: () => set({ typingHits: [] }),

  logPresented: (hit) =>
    set((s) => ({ presentedLog: [hit, ...s.presentedLog] })),

  markServiceItem: (id, done) =>
    set((s) => ({
      serviceOrder: s.serviceOrder.map((item) =>
        item.id === id ? { ...item, done } : item
      ),
    })),

  setSearchQuery: (q) => set({ searchQuery: q }),
  setSearchResults: (results) => set({ searchResults: results }),

  clearSession: () =>
    set({ transcript: [], scriptureHits: [], typingHits: [], presentedLog: [], searchQuery: '', searchResults: [] }),

}))
