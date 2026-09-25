# Per-Chunk Timing Breakdown — Live Test Run (2026-09-19, 19:52:42–19:55:40)

Parsed directly from a real backend log (`LLM_MODE=realtime`, session `demo-session-001`, chunks asr-22 through asr-63 — 42 chunks). Three timings pulled per chunk:

- **Transcription time** — how long MMS took to turn that chunk's audio into text (`inference took ...`)
- **Time to reach scanner** — the queueing/coalescing delay between the chunk being ready and the scanner actually starting on it (`Scanner start | lag so far: ...`). This is 0 unless a detection pass was still busy on a previous chunk.
- **Scanner detection time** — how long the full detection pass took, layers plus (if consulted) the LLM (`scan took: ...`)

| Chunk | Text (Twi) | Transcription time | Time to reach scanner | Scanner detection time | Result |
|---|---|---|---|---|---|
| asr-22 | (not captured — log starts mid-chunk) | — | — | 0.955s | no hit |
| asr-23 | awra adaa | 1.015s | 0.000s | 0.943s | no hit |
| asr-24 | a o ti a | 0.234s | 0.001s | 0.792s | no hit |
| asr-25 | si kamenkoan | 1.174s | 0.001s | 0.802s | no hit |
| asr-26 | obiara sɔre anɔ par anwɛmma wobɛdi ɛkan... | 1.042s | 0.000s | 1.898s | no hit |
| asr-27 | ɔo tweriamfɔnyame ma wɔnhyira mmra me | 0.236s | 0.001s | 2.595s | no hit |
| asr-28 | s sɛ biribriwɔhɔ a nnipa bɛhwehwɛa mama... | 1.195s | 0.001s | 2.681s | no hit |
| asr-29 | raa ɛba nipa so ɔma yɛn nsrɛ daa sɛ awu... | 0.931s | 0.003s | 1.691s | no hit |
| asr-30 | ma wonhyira mmra me so wo mmaa daa wonn... | 1.263s | 0.004s | 1.973s | 1 Samuel 23:21 (46.5%) |
| asr-31 | na yɛ ohiani no ɛyɛ afa wa nsa totowɔ m... | 0.546s | 0.000s | 2.148s | no hit |
| asr-32 | ma wo nhyira mmra me mmra yisiɛ | 0.516s | 0.000s | 4.162s | no hit |
| asr-33 | enti sɛ obi bɛsuro biribi a ɛyɛ asuro ɔno | 1.483s | 0.000s | 1.970s | no hit |
| asr-34 | mʼakoma mu mpaeɛbɔno sɛ nyamesuro bɛba ... | 0.407s | 0.000s | 2.100s | Gyenesis 12:3 (67.3%) |
| asr-35 | fim na bɛtena nnipa tweram na yɛtumi de | 0.334s | 0.000s | 1.873s | no hit |
| asr-36 | asom twɛdi ampɔnyam ne asom twɛdi ampɔ ... | 0.956s | 0.001s | 3.083s | Gyenesis 12:3 (67.9%) |
| asr-37 | akenkansɛ ma yɛ kenkanɛ no ɛfa dawid a | 1.307s | 0.000s | 0.909s | no hit |
| asr-38 | meba absalom repam no afi na hennu ase a | 1.142s | 0.001s | 1.346s | no hit |
| asr-39 | hen no ɔredwane ɛywom mmiɛnsa | 1.280s | 0.001s | 1.887s | 2 Samuel 13:38 (71.2%) |
| asr-40 | ne nan nnipa susu sɛ | 0.973s | 0.000s | 5.120s | no hit |
| asr-41 | ne nyinaa fa dawid a ɔredwane ho nwom | 0.278s | 1.706s | 3.934s | no hit |
| asr-42 | nakyirei wɔakyerɔ ywom ti mmiɛnsa | 0.679s | 1.113s | 4.274s | Nnwom 3:1 (45.0%) |
| asr-43 | ne ti ɛnan anaasɛ nwo mmiɛnsa ne nann | 0.599s | 1.867s | 2.043s | Nnwom 3:3 (69.0%) |
| asr-44 | ɛfa dawid a ɔredwane afiiɛ ne ba absalo... | 1.243s | 0.000s | 1.590s | no hit |
| asr-45 | na ɛkyerei wɔtyrɔɔ saa nnyo nodo | 0.924s | 0.003s | 2.103s | no hit |
| asr-46 | ɛberɛ a absalom yɛɛ sɛ ɔbɛgye ahem | 1.128s | 0.000s | 2.549s | no hit |
| asr-47 | an fi ne papa nsam na papa nʼ nyini kak... | 1.128s | 0.004s | 1.926s | no hit |
| asr-48 | ɔde mfeɛ bebree no ɔdedɔ dɔɔ israelfoɔ na | 0.270s | 0.000s | 2.645s | 2 Samuel 15:6 (70.5%) |
| asr-49 | mmon makoma kɔdii nʼakyi ɛnna ɔsɛn nya ... | 0.256s | 0.000s | 2.251s | no hit |
| asr-50 | ikkɔdi nʼakyi anyaa anyansafoɔ kraa a w... | 1.218s | 0.000s | 3.293s | 2 Samuel 15:6 (68.3%) |
| asr-51 | tuu nnepapafoɔ no sesan kɔdi nʼakyi ɔtu... | 0.920s | 0.000s | 1.479s | no hit |
| asr-52 | apaa ɛpo no ano ahemfie kwan ɛnna ɔno n... | 1.105s | 0.000s | 1.342s | no hit |
| asr-53 | abo sɛ obiara nni wa a na nʼaho ɔfɛ to ... | 0.257s | 0.001s | 2.139s | 2 Samuel 14:25 (71.5%) |
| asr-54 | a mfeɛ mmienu biar ne tiwi kuraa ɔtwitw... | 0.699s | 0.000s | 1.641s | 2 Samuel 14:26 (68.3%) |
| asr-55 | m tina menim ne ti ne tenten sɛdeɛ ɛsi ... | 1.170s | 0.000s | 1.660s | no hit |
| asr-56 | fri ne tii so bɛpem ne na ase dɛ wɔs no... | 0.975s | 0.001s | 2.531s | 2 Samuel 14:25 (69.3%) |
| asr-57 | hansam ni bitif na sɛ wɔba abɛbɛgyina | 1.413s | 0.000s | 2.612s | 2 Samuel 14:25 (68.4%) |
| asr-58 | ɛporono an no saa wɔn a wɔreba ne papa ... | 0.336s | 0.001s | 1.391s | no hit |
| asr-59 | mfee no anka wɔde hɔ asɛm ho ba no sɛ w... | 1.163s | 0.001s | 1.790s | no hit |
| asr-60 | aktona na ɔno mumadi ɛka akoto na wɔasɔ... | 0.262s | 0.000s | 4.115s | no hit |
| asr-61 | ho nsa akyi ɔse dɛn na wode bae woka wʼ... | 1.164s | 0.000s | 2.419s | 2 Samuel 15:2 (69.4%) |
| asr-62 | sɛ nka wa mi na me wɔ hɔ a kasɛm yɛde b... | 0.401s | 0.000s | 2.338s | Mmebusɛm 24:29 (48.4%) |
| asr-63 | ne sei wayaa ti ni pa | 1.419s | 0.004s | 1.347s | 2 Samuel 15:4 (69.0%) |

## Summary

- Chunks captured: 42
- Hits emitted: 15
- Transcription time — avg: 0.855s, min: 0.234s, max: 1.483s
- Time to reach scanner — avg: 0.115s, min: 0.000s, max: 1.867s
- Scanner detection time — avg: 2.199s, min: 0.792s, max: 5.120s

## Notable outliers

- **asr-40** (`ne nan nnipa susu sɛ`): scanner detection took **5.120s** — much higher than the ~0.9–3s norm. This is the chunk where the log shows `[realtime] session connected` right in the middle of its scan — the persistent LLM WebSocket had dropped and had to reconnect mid-pass, and that reconnect cost is folded into this chunk's detection time.
- **asr-41 and asr-42** (`ne nyinaa fa dawid...`, `nakyirei wɔakyerɔ...`): time-to-reach-scanner jumped to **1.706s** and **1.113s** — both queued up behind asr-40's slow (5.12s) scan, since only one detection pass runs at a time (see the coalescing rule). Their own transcription times were fast (0.278s, 0.679s); the delay is entirely queueing, not ASR.
- **asr-43**: time-to-reach-scanner climbed further to **1.867s**, the tail end of the same backlog clearing.
- Once the backlog cleared (asr-44 onward), time-to-reach-scanner dropped straight back to ~0.000–0.004s for the rest of the run.
