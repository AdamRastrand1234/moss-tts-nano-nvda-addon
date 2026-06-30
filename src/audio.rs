//! Audio post-processing: downmix the engine's stereo f32 stream to mono,
//! apply pitch-preserving rate / pitch / volume via `voxudio::SonicStream`,
//! and convert to little-endian 16-bit PCM bytes for NVDA's `WavePlayer`.

use voxudio::SonicStream;

/// Number of interleaved channels produced by `MossTtsNano::synth_stream`.
///
/// The engine's sample rate / channel count are not exposed publicly, but the
/// crate documents (and its own `examples/infer.rs` hard-codes) 48 kHz stereo.
pub const ENGINE_CHANNELS: usize = 2;

/// Output sample rate handed to NVDA. Matches the engine's 48 kHz output.
pub const SAMPLE_RATE: u32 = 48_000;

/// Speed / pitch / volume factors applied to one utterance.
///
/// `speed` and `pitch` are pitch-preserving and pitch-shift factors for Sonic;
/// `volume` is a linear gain in `0.0..=1.0`.
#[derive(Clone, Copy, Debug)]
pub struct Params {
    pub speed: f32,
    pub pitch: f32,
    pub volume: f32,
}

impl Default for Params {
    fn default() -> Self {
        Self {
            speed: 1.0,
            pitch: 1.0,
            volume: 1.0,
        }
    }
}

impl Params {
    /// True when no processing is required and Sonic can be bypassed entirely
    /// (keeps first-packet latency minimal in the default case).
    fn is_neutral(&self) -> bool {
        (self.speed - 1.0).abs() < 1e-3
            && (self.pitch - 1.0).abs() < 1e-3
            && (self.volume - 1.0).abs() < 1e-3
    }
}

/// Streaming audio pipeline for a single utterance.
///
/// Holds an optional Sonic stream (mono). When the parameters are neutral the
/// Sonic stage is skipped and chunks are only downmixed + quantized.
pub struct Pipeline {
    sonic: Option<SonicStream>,
}

impl Pipeline {
    pub fn new(sample_rate: usize, params: Params) -> Result<Self, String> {
        if params.is_neutral() {
            return Ok(Self { sonic: None });
        }
        // Operate on mono (we downmix before Sonic).
        let mut sonic = SonicStream::new(sample_rate, 1).map_err(|e| e.to_string())?;
        sonic.set_speed(params.speed.clamp(0.05, 20.0));
        sonic.set_pitch(params.pitch.clamp(0.05, 20.0));
        // Sonic's volume floor is 0.01; let true silence fall through as ~0.
        sonic.set_volume(params.volume.clamp(0.0, 100.0).max(0.0001));
        Ok(Self { sonic: Some(sonic) })
    }

    /// Process one interleaved-stereo chunk, returning ready PCM bytes (may be
    /// empty while Sonic buffers).
    pub fn push(&mut self, interleaved: &[f32]) -> Vec<u8> {
        let mono = downmix_to_mono(interleaved, ENGINE_CHANNELS);
        match self.sonic.as_mut() {
            None => f32_to_i16_bytes(&mono),
            Some(sonic) => {
                if sonic.write::<f32>(&mono).is_err() {
                    return Vec::new();
                }
                let avail = sonic.get_samples_available();
                if avail == 0 {
                    return Vec::new();
                }
                let out = sonic.read::<f32>(avail);
                f32_to_i16_bytes(&out)
            }
        }
    }

    /// Flush any audio still buffered inside Sonic at end of utterance.
    pub fn finish(&mut self) -> Vec<u8> {
        match self.sonic.as_mut() {
            None => Vec::new(),
            Some(sonic) => {
                if sonic.flush().is_err() {
                    return Vec::new();
                }
                let avail = sonic.get_samples_available();
                if avail == 0 {
                    return Vec::new();
                }
                let out = sonic.read::<f32>(avail);
                f32_to_i16_bytes(&out)
            }
        }
    }
}

/// Average `channels` interleaved channels down to a single mono track.
fn downmix_to_mono(interleaved: &[f32], channels: usize) -> Vec<f32> {
    if channels <= 1 {
        return interleaved.to_vec();
    }
    let frames = interleaved.len() / channels;
    let mut mono = Vec::with_capacity(frames);
    let scale = 1.0 / channels as f32;
    for frame in interleaved.chunks_exact(channels) {
        let sum: f32 = frame.iter().copied().sum();
        mono.push(sum * scale);
    }
    mono
}

/// Convert f32 samples in `-1.0..=1.0` to little-endian signed 16-bit PCM bytes.
fn f32_to_i16_bytes(samples: &[f32]) -> Vec<u8> {
    let mut out = Vec::with_capacity(samples.len() * 2);
    for &s in samples {
        let v = (s.clamp(-1.0, 1.0) * 32767.0).round() as i16;
        out.extend_from_slice(&v.to_le_bytes());
    }
    out
}
