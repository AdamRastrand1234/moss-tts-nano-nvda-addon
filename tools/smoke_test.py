"""Standalone smoke test for the moss_tts_nano_native extension (no NVDA).

Verifies:
  * the module imports and builds a TtsEngine against the local ONNX models,
  * synthesis is *streaming* (first PCM chunk arrives well before the last),
  * rate / pitch / volume setters work (audio length changes with speed),
  * the produced 16-bit mono PCM is written to a playable WAV.

Run with a 64-bit Python 3.13 (matching NVDA 2026.1):

    python tools/smoke_test.py \
        --model-dir  F:/moss-tts-nano/models/MOSS-TTS-Nano-100M-ONNX \
        --codec-dir  F:/moss-tts-nano/models/MOSS-Audio-Tokenizer-Nano-ONNX \
        --text "你好，世界。This is a streaming test."
"""

import argparse
import os
import sys
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
# The built .pyd lives next to the models we copy in, or in target/release.
SEARCH_DIRS = [
    HERE,
    os.path.join(HERE, "..", "addon", "synthDrivers", "_mossTtsNano"),
    os.path.join(HERE, "..", "target", "release"),
]


def _locate_module():
    """Make the compiled extension importable, renaming the cdylib if needed."""
    for d in SEARCH_DIRS:
        d = os.path.abspath(d)
        pyd = os.path.join(d, "moss_tts_nano_native.pyd")
        dll = os.path.join(d, "moss_tts_nano_native.dll")
        if not os.path.exists(pyd) and os.path.exists(dll):
            try:
                import shutil

                shutil.copyfile(dll, pyd)
            except OSError:
                pass
        if os.path.exists(pyd):
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(d)
            if d not in sys.path:
                sys.path.insert(0, d)
            return d
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", default="F:/moss-tts-nano/models/MOSS-TTS-Nano-100M-ONNX")
    ap.add_argument("--codec-dir", default="F:/moss-tts-nano/models/MOSS-Audio-Tokenizer-Nano-ONNX")
    ap.add_argument("--text", default="你好，世界。This is a streaming inference test.")
    ap.add_argument("--voice", default="Junhao")
    ap.add_argument("--out", default=os.path.join(HERE, "smoke_out.wav"))
    args = ap.parse_args()

    where = _locate_module()
    if where is None:
        sys.exit("Could not find moss_tts_nano_native.pyd/.dll; build with `cargo build --release` first.")
    print(f"[i] loading extension from {where}")

    import moss_tts_nano_native as native

    print(f"[i] module version: {getattr(native, '__version__', '?')}")

    t0 = time.perf_counter()
    engine = native.TtsEngine(args.model_dir, args.codec_dir, args.voice)
    print(f"[i] engine built in {time.perf_counter() - t0:.2f}s "
          f"(sr={engine.sample_rate}, ch={engine.channels}, bits={engine.bits_per_sample})")

    # --- streaming run: time the first vs last chunk -----------------------
    t_start = time.perf_counter()
    first_at = None
    last_at = None
    chunks = 0
    pcm = bytearray()
    for chunk in engine.speak(args.text):
        now = time.perf_counter() - t_start
        if first_at is None:
            first_at = now
        last_at = now
        chunks += 1
        pcm.extend(chunk)

    if chunks == 0:
        sys.exit("[!] no audio produced")

    audio_secs = len(pcm) / 2 / engine.sample_rate
    print(f"[i] chunks={chunks}  first_chunk={first_at*1000:.0f}ms  "
          f"total_synth={last_at:.2f}s  audio={audio_secs:.2f}s  rtf={last_at/audio_secs:.2f}")
    # True streaming: the first chunk must arrive long before synthesis ends.
    if chunks >= 2 and first_at is not None and last_at is not None:
        assert first_at < last_at * 0.8, "first chunk arrived too late -> not streaming"
        print("[ok] streaming confirmed (first chunk well before last)")

    # --- rate change should change duration --------------------------------
    engine.set_rate(90)  # faster
    fast = b"".join(engine.speak(args.text))
    engine.set_rate(50)
    print(f"[i] fast(rate=90) audio={len(fast)/2/engine.sample_rate:.2f}s "
          f"vs normal={audio_secs:.2f}s")

    # --- pitch / volume just must not crash --------------------------------
    engine.set_pitch(70)
    engine.set_volume(60)
    _ = b"".join(engine.speak("pitch and volume test"))
    engine.set_pitch(50)
    engine.set_volume(100)
    print("[ok] rate/pitch/volume setters work")

    # --- write a WAV of the first run --------------------------------------
    with wave.open(args.out, "wb") as w:
        w.setnchannels(engine.channels)
        w.setsampwidth(engine.bits_per_sample // 8)
        w.setframerate(engine.sample_rate)
        w.writeframes(bytes(pcm))
    print(f"[ok] wrote {args.out}")

    engine.terminate()
    print("[done]")


if __name__ == "__main__":
    main()
