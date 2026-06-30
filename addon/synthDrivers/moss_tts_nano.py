# MOSS-TTS-Nano synthesizer driver for NVDA
# Copyright (C) 2026
# Licensed under the Apache License, Version 2.0.

"""NVDA speech synthesizer backed by the Rust `moss_tts_nano_native` extension.

Audio is streamed: the native engine yields PCM chunks as each frame is decoded,
and this driver feeds them to nvwave.WavePlayer immediately, so speech starts
~quarter of a second after a speak request rather than after the whole utterance
is synthesized. Barge-in (cancel) stops playback and inference instantly.
"""

import os
import queue
import threading
from collections import OrderedDict

import config
import nvwave
from logHandler import log
from speech.commands import BreakCommand, CharacterModeCommand, IndexCommand
from synthDriverHandler import SynthDriver, VoiceInfo, synthDoneSpeaking, synthIndexReached

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))

if hasattr(os, "add_dll_directory") and os.path.isdir(_THIS_DIR):
	try:
		os.add_dll_directory(_THIS_DIR)
	except OSError:
		pass

try:
	import synthDrivers.moss_tts_nano_native as _native
except ImportError:
	_native = None
	log.error("moss_tts_nano_native could not be imported", exc_info=True)

try:
	from globalPlugins.mossTtsNanoVoices import voiceStore
except ImportError:
	voiceStore = None
	log.warning("MOSS-TTS-Nano voice store unavailable", exc_info=True)


#: Default built-in preset shipped by the engine.
_DEFAULT_PRESET = "Junhao"

_TTS_SUBDIR = "MOSS-TTS-Nano-100M-ONNX"
_CODEC_SUBDIR = "MOSS-Audio-Tokenizer-Nano-ONNX"


def _candidate_model_roots():
	"""Folders that may contain the two model sub-directories, in priority order."""
	roots = [
		# 1. bundled inside the add-on (synthDrivers/models/...)
		os.path.join(_THIS_DIR, "models"),
		# 2. explicit override via environment variable
		os.environ.get("MOSS_TTS_NANO_MODELS"),
		# 3. path recorded by the voice-management panel / config
		_configured_model_root(),
		# 4. common local checkout of the engine repo
		r"F:\moss-tts-nano\models",
		os.path.join(os.path.expanduser("~"), "moss-tts-nano", "models"),
	]
	return [r for r in roots if r]


def _configured_model_root():
	try:
		import globalVars

		cfg = os.path.join(globalVars.appArgs.configPath, "mossTtsNano_models.txt")
		if os.path.isfile(cfg):
			with open(cfg, "r", encoding="utf-8") as f:
				return f.read().strip()
	except Exception:
		pass
	return None


def _resolve_model_dirs():
	"""Return (tts_dir, codec_dir) if a usable pair is found, else (None, None)."""
	for root in _candidate_model_roots():
		tts = os.path.join(root, _TTS_SUBDIR)
		codec = os.path.join(root, _CODEC_SUBDIR)
		if os.path.isdir(tts) and os.path.isdir(codec):
			return tts, codec
	return None, None


_MODEL_DIR, _CODEC_DIR = _resolve_model_dirs()


def _models_present():
	return _MODEL_DIR is not None and _CODEC_DIR is not None


class _Job:
	"""One queued speak request: an ordered list of (kind, value) ops plus its
	own cancel flag, so cancelling one utterance can never affect another."""

	__slots__ = ("ops", "cancel")

	def __init__(self, ops):
		self.ops = ops
		self.cancel = threading.Event()


class SynthDriver(SynthDriver):
	name = "moss_tts_nano"
	description = "MOSS-TTS-Nano"

	supportedSettings = (
		SynthDriver.VoiceSetting(),
		SynthDriver.RateSetting(),
		SynthDriver.PitchSetting(),
		SynthDriver.VolumeSetting(),
	)
	supportedCommands = {IndexCommand, CharacterModeCommand, BreakCommand}
	supportedNotifications = {synthIndexReached, synthDoneSpeaking}

	@classmethod
	def check(cls):
		if _native is None:
			log.warning("MOSS-TTS-Nano: native module not importable; synth hidden")
			return False
		if not _models_present():
			log.warning(
				"MOSS-TTS-Nano: ONNX models not found; synth hidden. Looked in: "
				+ "; ".join(_candidate_model_roots())
			)
			return False
		return True

	def __init__(self):
		super().__init__()
		if _native is None:
			raise RuntimeError("native module not available")
		if not _models_present():
			raise RuntimeError(
				"MOSS-TTS-Nano models not found. Bundle them under the add-on's "
				"synthDrivers\\models folder, set the MOSS_TTS_NANO_MODELS environment "
				"variable, or write the path into mossTtsNano_models.txt in your NVDA "
				"config folder."
			)

		self._rate = 50
		self._pitch = 50
		self._volume = 100
		self._voiceId = _DEFAULT_PRESET

		self._engine = _native.TtsEngine(_MODEL_DIR, _CODEC_DIR, _DEFAULT_PRESET)
		self._engine.set_rate(self._rate)
		self._engine.set_pitch(self._pitch)
		self._engine.set_volume(self._volume)

		self._player = self._createPlayer()
		self._activeStream = None  # current native AudioStream, for barge-in

		# Worker thread that drains the speak queue and feeds the player.
		self._queue = queue.Queue()
		self._lock = threading.Lock()
		self._activeJob = None  # job currently being spoken, for barge-in
		self._worker = threading.Thread(
			target=self._workerLoop, name="mossTtsNanoSynth", daemon=True
		)
		self._worker.start()

	def _createPlayer(self):
		kwargs = dict(channels=self._engine.channels, samplesPerSec=self._engine.sample_rate,
			bitsPerSample=self._engine.bits_per_sample)
		try:
			kwargs["outputDevice"] = config.conf["audio"]["outputDevice"]
		except Exception:
			pass
		return nvwave.WavePlayer(**kwargs)

	# -- speech sequence -> ops ------------------------------------------------

	def speak(self, speechSequence):
		ops = []
		text_parts = []

		def flush_text():
			if text_parts:
				joined = "".join(text_parts).strip()
				if joined:
					ops.append(("text", joined))
				text_parts.clear()

		for item in speechSequence:
			if isinstance(item, str):
				text_parts.append(item)
			elif isinstance(item, IndexCommand):
				flush_text()
				ops.append(("index", item.index))
			elif isinstance(item, BreakCommand):
				flush_text()
				ops.append(("break", item.time))
			# Other commands (CharacterModeCommand, etc.) leave the text intact.
		flush_text()

		if not ops:
			# Nothing to say: still notify completion so NVDA's queue advances.
			synthDoneSpeaking.notify(synth=self)
			return

		self._queue.put(_Job(ops))

	def _workerLoop(self):
		while True:
			job = self._queue.get()
			if job is None:
				return
			try:
				with self._lock:
					self._activeJob = job
				self._runJob(job)
			except Exception:
				log.error("MOSS-TTS-Nano synthesis failed", exc_info=True)
			finally:
				with self._lock:
					self._activeJob = None
				self._queue.task_done()

	def _runJob(self, job):
		cancel = job.cancel
		for kind, value in job.ops:
			if cancel.is_set():
				break
			if kind == "text":
				self._feedText(value, cancel)
			elif kind == "break":
				self._feedSilence(value, cancel)
			elif kind == "index":
				self._fireIndexAfterAudio(value, cancel)
		if not cancel.is_set():
			self._player.idle()
			synthDoneSpeaking.notify(synth=self)

	def _feedText(self, text, cancel):
		stream = self._engine.speak(text)
		self._activeStream = stream
		try:
			for chunk in stream:
				if cancel.is_set():
					break
				if chunk:
					self._player.feed(chunk)
		finally:
			try:
				stream.close()
			except Exception:
				pass
			self._activeStream = None

	def _feedSilence(self, ms, cancel):
		if cancel.is_set() or ms <= 0:
			return
		nbytes = int(self._engine.sample_rate * ms / 1000) * (self._engine.bits_per_sample // 8)
		if nbytes > 0:
			self._player.feed(b"\x00" * nbytes)

	def _fireIndexAfterAudio(self, index, cancel):
		if cancel.is_set():
			return
		# One inaudible sample carrying an onDone that fires once all audio queued
		# before it has finished playing — exactly when NVDA wants the index.
		silence = b"\x00" * (self._engine.bits_per_sample // 8)
		self._player.feed(
			silence, onDone=lambda i=index: synthIndexReached.notify(synth=self, index=i)
		)

	# -- barge-in / lifecycle --------------------------------------------------

	def cancel(self):
		# Cancel the in-flight utterance and drop everything still queued.
		with self._lock:
			if self._activeJob is not None:
				self._activeJob.cancel.set()
		try:
			while True:
				job = self._queue.get_nowait()
				if job is not None:
					job.cancel.set()
				self._queue.task_done()
		except queue.Empty:
			pass
		try:
			self._engine.stop()
		except Exception:
			pass
		stream = self._activeStream
		if stream is not None:
			try:
				stream.close()
			except Exception:
				pass
		self._player.stop()

	def pause(self, switch):
		self._player.pause(switch)

	def terminate(self):
		self.cancel()
		self._queue.put(None)
		try:
			self._worker.join(timeout=5)
		except RuntimeError:
			pass
		try:
			self._engine.terminate()
		except Exception:
			pass
		try:
			self._player.close()
		except Exception:
			pass

	# -- settings --------------------------------------------------------------

	def _get_availableVoices(self):
		voices = OrderedDict()
		voices[_DEFAULT_PRESET] = VoiceInfo(_DEFAULT_PRESET, _DEFAULT_PRESET)
		if voiceStore is not None:
			for v in voiceStore.load_voices():
				vid = voiceStore.CLONE_PREFIX + v["name"]
				voices[vid] = VoiceInfo(vid, v["name"])
		return voices

	def _get_voice(self):
		return self._voiceId

	def _set_voice(self, voiceId):
		available = self.availableVoices
		if voiceId not in available:
			voiceId = _DEFAULT_PRESET
		try:
			if voiceStore is not None and voiceId.startswith(voiceStore.CLONE_PREFIX):
				name = voiceId[len(voiceStore.CLONE_PREFIX):]
				wav = next(
					(v["wav"] for v in voiceStore.load_voices() if v["name"] == name), None
				)
				if not wav or not os.path.isfile(wav):
					raise RuntimeError(f"reference WAV missing for voice {name!r}")
				self._engine.set_voice(wav_path=wav)
			else:
				self._engine.set_voice(name=voiceId)
			self._voiceId = voiceId
		except Exception:
			log.error(f"Could not switch to voice {voiceId!r}", exc_info=True)

	def _get_rate(self):
		return self._rate

	def _set_rate(self, value):
		self._rate = max(0, min(100, int(value)))
		self._engine.set_rate(self._rate)

	def _get_pitch(self):
		return self._pitch

	def _set_pitch(self, value):
		self._pitch = max(0, min(100, int(value)))
		self._engine.set_pitch(self._pitch)

	def _get_volume(self):
		return self._volume

	def _set_volume(self, value):
		self._volume = max(0, min(100, int(value)))
		self._engine.set_volume(self._volume)
