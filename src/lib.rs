//! Native CPython extension bridging the `moss-tts-nano` streaming TTS engine
//! into NVDA. Exposes [`TtsEngine`], whose [`TtsEngine::speak`] returns an
//! [`AudioStream`] iterator that yields 16-bit mono PCM chunks as the engine
//! decodes each frame — preserving the engine's true streaming end to end.

mod audio;
mod engine;
mod stream;

use pyo3::prelude::*;

#[pymodule]
fn moss_tts_nano_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<engine::TtsEngine>()?;
    m.add_class::<stream::AudioStream>()?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
