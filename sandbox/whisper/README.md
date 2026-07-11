# 🎙️ Bundled Whisper model

The Whisper `large-v3-turbo` weights (~1.6GB) live here and get `COPY`'d
into the sandbox image at build time, so Docker builds never re-download
them.

The weights are **not** committed to git (GitHub rejects files over
100MB) — they live as assets on this repo's `whisper-large-v3-turbo`
release instead. Download them once with:

```bash
python scripts/download-whisper-model.py
```

The script fetches from the GitHub release first (fast, no rate limits)
and falls back to Hugging Face if needed. While this repo is private,
the release download authenticates automatically via `GITHUB_TOKEN`
(env or `.env`) or your Git Credential Manager login.

If you build without doing this, voice notes still work — the sandbox
just downloads the model itself on the first transcription instead.
