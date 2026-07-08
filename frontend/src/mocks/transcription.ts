export const MOCK_TRANSCRIPT_STREAM = [
  'Yɛ kae sɛ Onyankopɔn',
  'Yɛ kae sɛ Onyankopɔn dɔɔ wiase yi',
  'Onyankopɔn dɔɔ wiase yi daa, ma wɔde n\'Ababaawa baako',
  'Onyankopɔn dɔɔ wiase yi daa, ma wɔde n\'Ababaawa baako a wɔwoo no, oo ne nyinaa sɛ obiara a ɔdi no dwom no anya nkwa.',
  'Na yɛhunu sɛ Onyankopɔn na ɔhyehyɛ biribiara ano ma wɔn a wɔdɔ no.',
  'Ɛno nti mommra me nkyɛn, mo a monim mfɛ.',
  'Awurade yɛ me hwɛfo, biribiara remhia me.',
  'Mɛtumi ayɛ biribiara wɔ Kristo a ɔma me ahoɔden no mu.',
]

export const MOCK_SERVICE_ORDER = [
  { id: 'so-1', label: 'Nsɛnkyerɛnne Dwom (Praise & Worship)', type: 'worship' as const, done: false },
  { id: 'so-2', label: 'Mpae (Opening Prayer)', type: 'prayer' as const, done: false },
  { id: 'so-3', label: 'Ntease Adwuma (Tithes & Offering)', type: 'offering' as const, done: false },
  { id: 'so-4', label: 'Asɛm (The Word / Sermon)', type: 'sermon' as const, done: false },
  { id: 'so-5', label: 'Mpaebɔ (Altar Call / Prayer)', type: 'prayer' as const, done: false },
  { id: 'so-6', label: 'Mpae a Ɛtwa Ho (Closing Prayer)', type: 'prayer' as const, done: false },
]

export const MOCK_SONGS = [
  {
    id: 'song-1',
    title: 'Awurade Yɛ Nyame Kɛseɛ',
    verses: [
      'Awurade yɛ Nyame kɛseɛ\nŌne ne nyinaa hunu\nŌyɛ adwuma wɔ yɛn nkwa mu\nYɛn Agya wɔ soro',
      'Yɛbɔ din wɔ wo ho\nYɛde wo ayɛ\nWo dɔ wɔ hɔ daa\nYɛn Nyame kɛseɛ',
    ],
  },
  {
    id: 'song-2',
    title: 'Meda Wo Ase Awurade',
    verses: [
      'Meda wo ase Awurade\nWo adɔe yɛ dɛ\nWo adom wɔ hɔ daa\nMeda wo ase',
    ],
  },
]
