# 🎙️ Bundled Whisper model

The Whisper `large-v3-turbo` weights (~1.6GB) live here and get `COPY`'d
into the sandbox image at build time, so Docker builds never re-download
them.

The weights are **not** committed to git. Download them once with:

```bash
python scripts/download-whisper-model.py
```

If you build without doing this, voice notes still work — the sandbox
just downloads the model itself on the first transcription instead.
