import { create } from 'zustand'
import type { Screen, PresentationItem } from '../types'

interface PresentationState {
  screens: Screen[]
  addScreen: (label: string) => void
  removeScreen: (id: string) => void
  toggleScreen: (id: string) => void
  presentToScreen: (screenId: string, item: PresentationItem) => void
  clearScreen: (screenId: string) => void
  presentToAll: (item: PresentationItem) => void
  clearAll: () => void
}

const makeScreen = (id: string, label: string): Screen => ({
  id,
  label,
  active: true,
  current_item: null,
})

const bc = () => new BroadcastChannel('asem-presentation')

export const usePresentationStore = create<PresentationState>((set) => ({
  screens: [
    makeScreen('screen-1', 'Main Screen'),
    makeScreen('screen-2', 'Side Screen'),
  ],

  addScreen: (label) =>
    set((s) => ({
      screens: [...s.screens, makeScreen(`screen-${Date.now()}`, label)],
    })),

  removeScreen: (id) => {
    localStorage.removeItem(`asem-screen-${id}`)
    set((s) => ({ screens: s.screens.filter((sc) => sc.id !== id) }))
  },

  toggleScreen: (id) =>
    set((s) => ({
      screens: s.screens.map((sc) =>
        sc.id === id ? { ...sc, active: !sc.active } : sc
      ),
    })),

  presentToScreen: (screenId, item) => {
    set((s) => ({
      screens: s.screens.map((sc) =>
        sc.id === screenId ? { ...sc, current_item: item } : sc
      ),
    }))
    localStorage.setItem(`asem-screen-${screenId}`, JSON.stringify(item))
    const channel = bc()
    channel.postMessage({ type: 'PRESENT', screenId, item })
    channel.close()
  },

  clearScreen: (screenId) => {
    set((s) => ({
      screens: s.screens.map((sc) =>
        sc.id === screenId ? { ...sc, current_item: null } : sc
      ),
    }))
    localStorage.removeItem(`asem-screen-${screenId}`)
    const channel = bc()
    channel.postMessage({ type: 'CLEAR', screenId })
    channel.close()
  },

  presentToAll: (item) => {
    set((s) => {
      s.screens.filter((sc) => sc.active).forEach((sc) => {
        localStorage.setItem(`asem-screen-${sc.id}`, JSON.stringify(item))
      })
      return {
        screens: s.screens.map((sc) =>
          sc.active ? { ...sc, current_item: item } : sc
        ),
      }
    })
    const channel = bc()
    channel.postMessage({ type: 'PRESENT_ALL', item })
    channel.close()
  },

  clearAll: () => {
    set((s) => {
      s.screens.forEach((sc) => localStorage.removeItem(`asem-screen-${sc.id}`))
      return { screens: s.screens.map((sc) => ({ ...sc, current_item: null })) }
    })
    const channel = bc()
    channel.postMessage({ type: 'CLEAR_ALL' })
    channel.close()
  },
}))
