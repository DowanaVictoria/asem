import type { ScriptureHit } from '../types'

export const MOCK_SCRIPTURE_HITS: ScriptureHit[] = [
  {
    id: 'hit-1',
    book: 'Yohane',
    chapter: 3,
    verse: 16,
    reference: 'Yohane 3:16',
    bible_text:
      'Onyankopɔn dɔɔ wiase yi daa, ma wɔde n\'Ababaawa baako a wɔwoo no, oo ne nyinaa, sɛ obiara a ɔdi no dwom no anya ohnwa da, na wanya nkwa a ɛnnwuwu.',
    confidence: 0.99,
    method: 'anchor',
    original_phrase: 'Onyankopɔn dɔɔ wiase yi',
  },
  {
    id: 'hit-2',
    book: 'Filipi',
    chapter: 4,
    verse: 13,
    reference: 'Filipi 4:13',
    bible_text:
      'Mɛtumi ayɛ biribiara wɔ Kristo a ɔma me ahoɔden no mu.',
    confidence: 0.95,
    method: 'fused',
    original_phrase: 'mɛtumi ayɛ biribiara wɔ Kristo mu',
  },
  {
    id: 'hit-3',
    book: 'Nnwom',
    chapter: 23,
    verse: 1,
    reference: 'Nnwom 23:1',
    bible_text:
      'Awurade yɛ me hwɛfo; biribiara remhia me.',
    confidence: 0.92,
    method: 'anchor',
    original_phrase: 'Awurade yɛ me hwɛfo',
  },
  {
    id: 'hit-4',
    book: 'Romafo',
    chapter: 8,
    verse: 28,
    reference: 'Romafo 8:28',
    bible_text:
      'Na yɛhunu sɛ Onyankopɔn na ɔhyehyɛ biribiara ano ma wɔn a wɔdɔ no no na wɔafrɛ wɔn wɔ n\'apɛde mu.',
    confidence: 0.81,
    method: 'content_vector',
    original_phrase: 'Onyankopɔn hyehyɛ biribiara ano',
  },
  {
    id: 'hit-5',
    book: 'Mateo',
    chapter: 11,
    verse: 28,
    reference: 'Mateo 11:28',
    bible_text:
      'Mommra me nkyɛn, mo a monim mfɛ na mo a eho yɛ mo den, na mɛma mo ahome.',
    confidence: 0.76,
    method: 'reference_vector',
    original_phrase: 'mommra me nkyɛn',
  },
]

export const MOCK_SEARCH_RESULTS: ScriptureHit[] = [
  {
    id: 'search-1',
    book: 'Efesofo',
    chapter: 2,
    verse: 8,
    reference: 'Efesofo 2:8',
    bible_text:
      'Efisɛ moadom wɔ mo kra mu wɔ gyidi mu; na ɛnyɛ mo ara mo adwuma, na ɛyɛ Onyankopɔn akyɛde.',
    confidence: 0.88,
    method: 'manual_search',
  },
  {
    id: 'search-2',
    book: 'Hebrifo',
    chapter: 11,
    verse: 1,
    reference: 'Hebrifo 11:1',
    bible_text:
      'Gyidi ne anidasoɔ a ɛwɔ hɔ no nneyɛe, ne nsɛm a wonhunu ho adanse.',
    confidence: 0.84,
    method: 'manual_search',
  },
]
