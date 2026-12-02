"""Share the loaded models across speech, voice previews and synth switches."""

from concurrent.futures import Future, TimeoutError
import threading
import time

from logHandler import log

from . import load_native, runtime_path
from .calibration import device_for_process, model_activity
from .voices import DEFAULT_PRESET

SAMPLE_RATE = 48000
FRAME_BYTES = 2
_state = threading.Lock()
_requests = threading.Lock()
_future = None
_current_voice = None
_active = None


def _load(future, models):
	try:
		start = time.perf_counter()
		with model_activity():
			device = device_for_process(models)
			engine = load_native().TtsEngine(
				*map(str, models), DEFAULT_PRESET, runtime_path=str(runtime_path(device)), device=device
			)
		log.info("MOSS-TTS-Nano loaded %s in %.2f seconds", device, time.perf_counter() - start)
	except Exception as error:
		future.set_exception(error)
		log.error("Could not load MOSS-TTS-Nano", exc_info=True)
	else:
		future.set_result(engine)


def prepare(models):
	global _future
	with _state:
		if _future is None or (_future.done() and _future.exception() is not None):
			_future = Future()
			threading.Thread(
				target=_load, args=(_future, models), name="mossTtsNanoLoad", daemon=True
			).start()
		return _future


def stop(cancel):
	cancel.set()
	with _state:
		if _active is not None and _active[1] is cancel:
			_active[0].stop()


def speech_chunks(future, text, voice, params, cancel):
	global _active, _current_voice
	while not cancel.is_set():
		try:
			engine = future.result(timeout=0.05)
			break
		except TimeoutError:
			if future.done():
				raise
	else:
		return
	while not cancel.is_set():
		if _requests.acquire(timeout=0.05):
			break
	else:
		return

	try:
		with _state:
			_active = (engine, cancel)
		with model_activity():
			if cancel.is_set():
				return
			if _current_voice != voice:
				if voice.audio is not None:
					engine.set_voice(wav_path=str(voice.audio))
				else:
					engine.set_voice(name=voice.preset)
				_current_voice = voice
			if cancel.is_set():
				return
			rate, pitch, volume = params
			engine.set_rate(rate)
			engine.set_pitch(pitch)
			engine.set_volume(volume)
			stream = engine.speak(text)
			try:
				if not cancel.is_set():
					for chunk in stream:
						if cancel.is_set():
							break
						yield chunk
			finally:
				stream.close()
	finally:
		with _state:
			_active = None
		_requests.release()
