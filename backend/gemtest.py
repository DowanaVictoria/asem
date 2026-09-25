import torch
from transformers import AutoTokenizer, AutoModel
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

# 1. Load the specific Asante Twi ABENA model
model_name = "Ghana-NLP/abena-base-asante-twi-uncased"
tokenizer = AutoTokenizer.from_pretrained(model_name)
model = AutoModel.from_pretrained(model_name)

def get_embedding(text):
    inputs = tokenizer(text, return_tensors="pt", padding=True, truncation=True, max_length=512)
    with torch.no_grad():
        outputs = model(**inputs)
    # Use Mean Pooling to get a single vector for the entire text chunk
    return outputs.last_hidden_state.mean(dim=1).numpy()

# 2. Database of your target Twi scriptures (Example verses)
bible_verses = {
    "Yohane 3:16": "Na sɛnea Onyankopɔn dɔɔ wiase ni, sɛ ɔde ne Ba a ɔwoo no koro no mae...",
    "Asomafo no Nnwuma 1:8": "Na sɛ Honhom Kronkron ba mo so a, mobɛnya tumi...",
    "Dwom 23:1": "Awurade ne me hwɛfo, hwee nni a ɛbɛhian me..."
}

# Pre-calculate embeddings for the database
verse_labels = list(bible_verses.keys())
database_embeddings = np.vstack([get_embedding(verse) for verse in bible_verses.values()])

# 3. Embed your incoming user chunk
user_chunk = "Onyankopɔn dɔɔ nnipa nyinaa baabiara nti ɔde ne ba dɔfo no bɔɔ afɔre"
query_embedding = get_embedding(user_chunk)

# 4. Calculate similarities
similarities = cosine_similarity(query_embedding, database_embeddings)[0]
nearest_index = np.argmax(similarities)

# Output results
print(f"Nearest Scripture: {verse_labels[nearest_index]}")
print(f"Similarity Score: {similarities[nearest_index]:.4f}")
