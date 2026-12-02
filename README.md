# MOSS-TTS-Nano synthesizer add-on for NVDA

MOSS-TTS-Nano streams speech to NVDA as the model generates it. The add-on
supports reference-WAV voices and NVDA's rate, pitch and volume controls. It uses
the Rust [moss-tts-nano engine](https://crates.io/crates/moss-tts-nano) and ONNX Runtime.

## Install

Open the `.nvda-addon` file with NVDA, restart NVDA, and choose **MOSS-TTS-Nano**
under **Settings → Speech → Synthesizer**. The prebuilt packages contain both
ONNX models and the inference runtime. Installation and speech synthesis work
offline.

The add-on requires Windows x86-64 and NVDA 2026.1 or later with CPython 3.13.
GPU inference requires a compatible graphics driver. DirectML supports
DirectX 12 GPUs from NVIDIA, AMD and Intel. The CUDA package also tests the
NVIDIA CUDA backend on supported devices.
[DirectML device support](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html)

## Automatic device selection

On the first NVDA startup after installation, the add-on benchmarks CPU and
the available hardware GPU adapters in a background process. It prefers a device
that can generate each test phrase at playback speed, then compares time to the
first PCM chunk. If every device takes longer than playback, it chooses the
fastest generator. Each utterance uses the selected device. ONNX Runtime can
execute operators that the GPU provider does not support on the CPU.

The result is stored in the NVDA configuration directory. If you select the
synthesizer before the test finishes, the result applies automatically the
next time NVDA starts. A changed add-on version or detected device list triggers
a new comparison. NVDA's log records the selected device and timings.

## Build from source

Use the x64 MSVC developer prompt, 64-bit Python 3.13, the Rust MSVC toolchain and
libclang (used by the audio library's C bindings). Download each model into the
matching folder under `models/`.

- `models/MOSS-TTS-Nano-100M-ONNX`. [OpenMOSS speech model](https://huggingface.co/OpenMOSS-Team/MOSS-TTS-Nano-100M-ONNX)
- `models/MOSS-Audio-Tokenizer-Nano-ONNX`. [OpenMOSS audio tokenizer](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX)

```powershell
python tools/buildAddon.py --build --with-models .
python tools/buildAddon.py --build --with-models . --with-cuda
```

Both commands produce installable files in `dist/`. The second also bundles
the NVIDIA runtime and produces a filename ending in `-cuda.nvda-addon`.
The build script verifies runtime downloads against pinned SHA-256 checksums.

## Smoke test

Extract a built package to `target/smoke`. The smoke test imports its Python
extension and synthesizes PCM from its bundled models. Repeat it with
`--device directml:0` or `--device cuda:0` on a compatible machine.

```powershell
python tools/smoke_test.py --native-dir target/smoke/synthDrivers/_mossTtsNano `
    --model-dir target/smoke/synthDrivers/models/MOSS-TTS-Nano-100M-ONNX `
    --codec-dir target/smoke/synthDrivers/models/MOSS-Audio-Tokenizer-Nano-ONNX
```

The packaged benchmark executable takes the speech model directory, codec
directory, absolute path to the device's `onnxruntime.dll`, and the device name.
It reports model load time, first PCM latency and real-time factor (generation
time divided by audio duration). A factor below 1.0 is faster than playback.

## Voice cloning

Add a reference WAV in the **MOSS-TTS-Nano Voices** settings panel. The new
voice appears in NVDA's normal voice selector. Voice changes reuse the loaded
models.

The add-on and models use Apache-2.0. The archive's `licenses/` directory
includes the third-party terms and notices for the bundled runtimes.
