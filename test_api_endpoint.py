import wave
import struct
import urllib.request
import urllib.error

API_URL = "https://whisper-service-public-194975005212.europe-west4.run.app/transcribe"
WAV_PATH = "/tmp/test_asr.wav"


def make_test_wav(path: str, duration_s: int = 3, sample_rate: int = 16000):
    samples = [0] * (duration_s * sample_rate)
    with wave.open(path, "w") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sample_rate)
        f.writeframes(struct.pack("<" + "h" * len(samples), *samples))
    print(f"WAV written: {path} ({duration_s}s, {sample_rate}Hz mono)")


def post_multipart(url: str, wav_path: str) -> tuple[int, str]:
    boundary = "----AsemTestBoundary"
    with open(wav_path, "rb") as f:
        wav_bytes = f.read()

    def field(name: str, value: str) -> bytes:
        return (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()

    body = (
        field("language", "tw")
        + field("isImpaired", "false")
        + (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode()
        + wav_bytes
        + f"\r\n--{boundary}--\r\n".encode()
    )

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except urllib.error.URLError as e:
        return 0, str(e.reason)


if __name__ == "__main__":
    print(f"Target: {API_URL}\n")
    make_test_wav(WAV_PATH)

    print("Sending request (timeout=60s, may take a while on cold start)...")
    status, body = post_multipart(API_URL, WAV_PATH)

    print(f"\nHTTP status : {status}")
    print(f"Response    : {body}")

    if status == 200:
        print("\nEndpoint is reachable and responding.")
    elif status == 0:
        print("\nConnection failed — service may be down or unreachable.")
    else:
        print(f"\nServer returned an error (HTTP {status}).")
