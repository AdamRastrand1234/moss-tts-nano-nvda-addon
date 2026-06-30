"""Quick check that switching voice no longer reloads the ONNX models.

Times the initial engine build (full model load) against set_voice() for a
preset and a cloned WAV. After the fix the switches should be orders of
magnitude faster than the initial build.

    python tools/voice_switch_check.py
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for d in (
    os.path.join(HERE, "..", "target", "release"),
    os.path.join(HERE, "..", "addon", "synthDrivers", "_mossTtsNano"),
):
    d = os.path.abspath(d)
    pyd = os.path.join(d, "moss_tts_nano_native.pyd")
    dll = os.path.join(d, "moss_tts_nano_native.dll")
    # Always refresh from the freshly built .dll: a stale .pyd would silently
    # load old code and mask whether the fix actually works.
    if os.path.exists(dll):
        import shutil

        shutil.copyfile(dll, pyd)
    if os.path.exists(pyd):
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(d)
        sys.path.insert(0, d)
        break

import moss_tts_nano_native as native

MODEL = "F:/moss-tts-nano/models/MOSS-TTS-Nano-100M-ONNX"
CODEC = "F:/moss-tts-nano/models/MOSS-Audio-Tokenizer-Nano-ONNX"
REF_WAV = "F:/moss-tts-nano/assets/test.wav"


def _timed(label, fn):
    t = time.perf_counter()
    fn()
    dt = time.perf_counter() - t
    print(f"[{label}] {dt * 1000:.0f} ms")
    return dt


def main():
    build = _timed("initial build (full load)", lambda: globals().__setitem__(
        "engine", native.TtsEngine(MODEL, CODEC, "Junhao")))
    engine = globals()["engine"]

    preset = _timed("set_voice preset", lambda: engine.set_voice(name="Junhao"))
    clone = _timed("set_voice clone WAV", lambda: engine.set_voice(wav_path=REF_WAV))

    # Sanity: still synthesizes after switching.
    n = sum(len(c) for c in engine.speak("切换之后还能正常合成。"))
    print(f"[synth after switch] {n} PCM bytes")

    engine.terminate()
    assert preset < build * 0.2, "preset switch not meaningfully faster -> still reloading?"
    assert clone < build * 0.5, "clone switch not meaningfully faster -> still reloading?"
    print("[ok] voice switching no longer reloads the models")


if __name__ == "__main__":
    main()
