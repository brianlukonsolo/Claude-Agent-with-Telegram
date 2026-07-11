#!/usr/bin/env python3
"""
Voice transcription utility using faster-whisper (Whisper large-v3-turbo).
Prints the transcript to stdout; diagnostics go to stderr.
"""

import os
import sys


def main():
    if len(sys.argv) < 2:
        print("Usage: transcribe.py <audio_file> [language]", file=sys.stderr)
        sys.exit(1)

    audio_path = sys.argv[1]
    language = sys.argv[2] if len(sys.argv) > 2 else None

    if not os.path.isfile(audio_path):
        print(f"Error: file not found: {audio_path}", file=sys.stderr)
        sys.exit(1)

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("Error: faster-whisper is not installed", file=sys.stderr)
        sys.exit(1)

    model_dir = os.environ.get("WHISPER_MODEL_DIR", "/opt/whisper-models")
    # WHISPER_MODEL is either a path to bundled weights (the default, baked
    # into the image from sandbox/whisper/) or a model name for
    # faster-whisper to download. large-v3-turbo: near large-v3 accuracy
    # at ~8x the speed on CPU.
    model_ref = os.environ.get("WHISPER_MODEL", "/opt/whisper-models/large-v3-turbo")
    if os.path.isabs(model_ref) and not os.path.isfile(
        os.path.join(model_ref, "model.bin")
    ):
        print(
            f"Bundled model not found at {model_ref} (image was built without "
            "running scripts/download-whisper-model.py); downloading "
            "large-v3-turbo — the first transcription will be slow...",
            file=sys.stderr,
        )
        model_ref = "large-v3-turbo"

    model = WhisperModel(
        model_ref,
        device="cpu",
        compute_type="int8",  # int8 keeps CPU time and memory manageable
        download_root=model_dir,
    )

    segments, info = model.transcribe(
        audio_path,
        language=language,  # None = auto-detect
        beam_size=5,
        vad_filter=True,
    )
    print(
        f"Detected language: {info.language} (p={info.language_probability:.2f})",
        file=sys.stderr,
    )

    text = " ".join(segment.text.strip() for segment in segments).strip()
    if not text:
        print("Error: no speech detected", file=sys.stderr)
        sys.exit(1)

    print(text)


if __name__ == "__main__":
    main()
