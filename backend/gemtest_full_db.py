import json
import faiss
from sentence_transformers import SentenceTransformer

# 1. Load the specific Asante Twi ABENA model, wrapped the same way build_index.py does
#    (SentenceTransformer auto-adds mean pooling over the raw BertModel)
model_name = "Ghana-NLP/abena-base-asante-twi-uncased"
model = SentenceTransformer(model_name)

# 2. Load the prebuilt full-Bible index + metadata (31,170 verses), built by build_index.py
#    with the exact same model + normalize_embeddings=True + IndexFlatIP the live scanner uses
INDEX_PATH = "../data/indices/abena/content_index.faiss"
METADATA_PATH = "../data/indices/abena/content_metadata.json"

index = faiss.read_index(INDEX_PATH)
with open(METADATA_PATH, encoding="utf-8") as f:
    metadata = json.load(f)

TOP_K = 5

# 3. Real noisy ASR chunks from scanner_comparison.txt where the FAISS-based
#    StreamingScriptureDetector and the LLMOnlyDetector disagreed, plus what each
#    of them said at the time, so we can compare against the full-DB search here.
asr_chunks = [
    {
        "id": "asr-3",
        "chunk": "papa bi a wootu kwan na wo gyaa a",
        "streaming_said": "Mateo 25:24 (conf=0.43)",
        "llm_said": "Mateo 25:14 (conf=0.85)",
    },
    {
        "id": "asr-4",
        "chunk": "tu kwan na wogyaa ea anaa ne nhwɛsofo na",
        "streaming_said": "Numeri 30:13 (conf=0.43)",
        "llm_said": "Mateo 21:33 (conf=0.95)",
    },
    {
        "id": "asr-7",
        "chunk": "wo mpo sɛ wɔmfa nkɔyɛ atwuma mombo a wɔkɔeɛ na odi kanyɛ",
        "streaming_said": "Eksodɔs 5:11 (conf=0.57)",
        "llm_said": "Mateo 25:14 (conf=0.95)",
    },
    {
        "id": "asr-8",
        "chunk": "kanyɛ mane nnu papa ne ɛba ɔho nte ɔmaane du",
        "streaming_said": "Yesaia 48:5 (conf=0.43)",
        "llm_said": "Mateo 7:17 (conf=0.85)",
    },
    {
        "id": "asr-9",
        "chunk": "aɛ baako no ɔhwɛe nesi ɔde kosiei",
        "streaming_said": "Lewitikɔs 13:55 (conf=0.43)",
        "llm_said": "Luka 15:23 (conf=0.75)",
    },
    {
        "id": "asr-12",
        "chunk": "lum wudeɛ num kaaho nhira nkawo abie gu de abie aka won ii",
        "streaming_said": "Lewitikɔs 21:1 (conf=0.61)",
        "llm_said": "Romafoɔ 10:9 (conf=0.85)",
    },
    {
        "id": "asr-17",
        "chunk": "akmu atom nkɔmaw wuyedi ɛnkɔmano",
        "streaming_said": "Mmebusɛm 150:22 (conf=0.53)",
        "llm_said": "Deuteronomium 4:2 (conf=0.95)",
    },
    {
        "id": "asr-21",
        "chunk": "oa naapya anaane hwesopanin nsɛmta wɔnhwɛ",
        "streaming_said": "Hiob 28:15 (conf=0.54)",
        "llm_said": "Mateo 25:26 (conf=0.80)",
    },
]


def verse_ref(entry):
    return f"{entry['canonical_book']} {entry['chapter']}:{entry['verse']}"


for case in asr_chunks:
    query_embedding = model.encode([case["chunk"]], normalize_embeddings=True)
    scores, indices = index.search(query_embedding, TOP_K)

    print(f"[{case['id']}] chunk: '{case['chunk']}'")
    print(f"  StreamingScriptureDetector said: {case['streaming_said']}")
    print(f"  LLMOnlyDetector said:            {case['llm_said']}")
    print(f"  Full-DB abena top-{TOP_K}:")
    for rank, (score, idx) in enumerate(zip(scores[0], indices[0]), start=1):
        entry = metadata[idx]
        print(f"    {rank}. {verse_ref(entry):<20} score={score:.4f}  \"{entry['text'][:60]}\"")
    print()
