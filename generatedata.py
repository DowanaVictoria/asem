import os
import scipy.io.wavfile
from transformers import pipeline

# 1. Initialize the Hugging Face TTS pipeline
# This bypasses Coqui entirely and pulls the model directly from the Hugging Face Hub
model_name = "ghananlpcommunity/Simba-TTS-twi-akuapem"
print(f"Loading Ghana NLP model: {model_name}...")
synthesizer = pipeline("text-to-speech", model=model_name)

# 2. Create output folder
output_folder = "twi_citations_dataset"
os.makedirs(output_folder, exist_ok=True)

input_file = "/Users/vdowana/Downloads/asem_system_3/data/verse_reference_patterns.txt"
print(f"Streaming data from {input_file} line-by-line...")

# 3. Stream and generate
with open(input_file, "r", encoding="utf-8") as file:
    for index, line in enumerate(file):
        text = line.strip()
        if not text:
            continue
            
        file_id = f"verse_{index + 1}"
        output_filename = os.path.join(output_folder, f"{file_id}.wav")
        
        # Crash protection (skip if already generated)
        if os.path.exists(output_filename):
            continue
            
        try:
            # Generate the audio array
            speech = synthesizer(text)
            
            # Save it as a .wav file using scipy
            scipy.io.wavfile.write(
                output_filename, 
                rate=speech["sampling_rate"], 
                data=speech["audio"][0] # Extract the raw audio array
            )
            
            if (index + 1) % 100 == 0:
                print(f"Progress: Processed {index + 1} verses...")
                
        except Exception as e:
            print(f"Error processing {file_id} ('{text}'): {e}")
            continue

print("Dataset generation complete!")