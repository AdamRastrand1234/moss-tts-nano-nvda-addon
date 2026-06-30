# MOSS-TTS-Nano synthesizer add-on for NVDA

A streaming neural text-to-speech driver for [NVDA](https://www.nvaccess.org/),
built on the Rust [`moss-tts-nano`](https://crates.io/crates/moss-tts-nano) engine
(ONNX Runtime) and exposed to NVDA's Python via [pyo3](https://pyo3.rs/).

The whole point is **true streaming inference**: the engine interleaves frame
generation with codec decoding and yields PCM chunks as it goes, so NVDA starts
speaking ~200–250 ms after a key press instead of waiting for the entire
utterance to synthesize. Barge-in (cancel) stops both playback and inference
instantly.

## Features

- **True frame-by-frame streaming** — low first-packet latency, faster than real
  time on CPU (RTF ~0.6 on the smoke test).
- **Voice cloning** — add your own voices from a local WAV file; manage them
  (add / delete) from a settings panel.
- **Rate, pitch and volume** — applied through `voxudio::SonicStream`
  (pitch-preserving time-stretch for rate, independent pitch shift, gain).
- **Self-contained native module** — ONNX Runtime is statically linked into the
  `.pyd`; no extra DLLs to install.

## Requirements

- **NVDA 2026.1 or newer** (64-bit, CPython 3.13). Earlier 32-bit NVDA
  (≤ 2025.x) is not supported, because ONNX Runtime ships no 32-bit binaries.
- Windows x86-64.

## Architecture

```
NVDA speak() ─enqueue─▶ worker thread (Python)
                          │  per text segment between IndexCommands:
                          │     for chunk in engine.speak(text):   # native iterator, streaming
                          │         WavePlayer.feed(chunk)         # mono 16-bit PCM @ 48 kHz
                          │     fire synthIndexReached
                          │  WavePlayer.idle(); fire synthDoneSpeaking
                          ▼
              moss_tts_nano_native.pyd  (Rust / pyo3)
                          │  worker thread owns MossTtsNano + tokio current-thread RT
                          │  synth_stream → SonicStream(rate/pitch/volume) → downmix → i16
                          ▼
              moss-tts-nano (ONNX Runtime, static) + voxudio sonic
```

The native module exposes `TtsEngine` whose `speak(text)` returns an `AudioStream`
iterator; each `__next__` blocks on the worker (with the GIL released) and returns
the next ready PCM chunk — preserving the engine's streaming end to end.

## Building

Prerequisites: a 64-bit Rust toolchain (`x86_64-pc-windows-msvc`), MSVC build
tools, and a 64-bit Python 3.13 on `PATH` (used by pyo3's build script).

```bash
# 1. Build the native module (release is required for usable ONNX speed)
cargo build --release

# 2. Stage it and zip the add-on (without bundling the large models)
python tools/buildAddon.py --build

# ...or bundle the ONNX models too (offline install, large file):
python tools/buildAddon.py --build --with-models F:/moss-tts-nano
#   expects   F:/moss-tts-nano/models/MOSS-TTS-Nano-100M-ONNX
#             F:/moss-tts-nano/models/MOSS-Audio-Tokenizer-Nano-ONNX
```

The result is `dist/mossTtsNano-<version>.nvda-addon`.

### Models

Download the ONNX models (once) and place them under
`addon/synthDrivers/models/` (or pass `--with-models`):

- [MOSS-TTS-Nano-100M-ONNX](https://huggingface.co/OpenMOSS-Team/MOSS-TTS-Nano-100M-ONNX)
- [MOSS-Audio-Tokenizer-Nano-ONNX](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX)

## Installing

Open the generated `.nvda-addon` with NVDA (or NVDA menu → Tools → Add-on store →
Install from external source), restart, then choose **MOSS-TTS-Nano** in
NVDA → Settings → Speech → Synthesizer.

## Using cloned voices

NVDA → Settings → **MOSS-TTS-Nano Voices** → *Add…*: enter a name and pick a
reference WAV. The voice then appears in the standard voice combo box (Speech
settings). Switching to a cloned voice reloads the engine (a few seconds).

## Development smoke test

Verifies streaming + rate/pitch/volume without NVDA (needs 64-bit Python 3.13):

```bash
cargo build --release
python tools/smoke_test.py \
    --model-dir F:/moss-tts-nano/models/MOSS-TTS-Nano-100M-ONNX \
    --codec-dir F:/moss-tts-nano/models/MOSS-Audio-Tokenizer-Nano-ONNX
```

Expected: first chunk in a few hundred ms, total synth well under audio duration,
and a `tools/smoke_out.wav` you can play.

## License

Apache-2.0 (matching the `moss-tts-nano` engine).
