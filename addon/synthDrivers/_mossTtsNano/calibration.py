"""Select the best local inference device once and reuse the result."""

import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import threading

import globalVars
from logHandler import log

from . import NATIVE_DIR, native, runtime_path

_lock = threading.Lock()
_process_device = None


def _cache_path():
	return Path(globalVars.appArgs.configPath) / "mossTtsNano_device.json"


def _devices():
	has_cuda = runtime_path("cuda:0").is_file()
	return dict(native.inference_devices(has_cuda))


def _key(models, devices):
	return {
		"version": native.__version__,
		"processor": os.environ.get("PROCESSOR_IDENTIFIER"),
		"threads": os.cpu_count(),
		"devices": devices,
		"models": [str(path) for path in models],
	}


def _cached_device(models, devices):
	try:
		record = json.loads(_cache_path().read_text(encoding="utf-8"))
		if record["key"] == _key(models, devices) and record["device"] in devices:
			return record["device"]
	except (OSError, ValueError, TypeError, KeyError):
		pass
	return None


def _save_device(models, devices, device):
	path = _cache_path()
	with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
		temporary = Path(file.name)
	try:
		temporary.write_text(
			json.dumps({"key": _key(models, devices), "device": device}),
			encoding="utf-8",
		)
		temporary.replace(path)
	finally:
		temporary.unlink(missing_ok=True)


def device_for_process(models):
	global _process_device
	with _lock:
		if _process_device is None:
			devices = _devices()
			_process_device = _cached_device(models, devices)
			if _process_device is None:
				# Calibration can still be running when the synth is first selected.
				_process_device = next((name for name in devices if name.startswith("cuda:")), next(iter(devices)))
				log.info("MOSS-TTS-Nano calibration pending. Using %s for this NVDA session.", devices[_process_device])
		return _process_device


def _score(result):
	rtf = result["rtf"]
	first_ms = result["first_ms"]
	if not all(isinstance(value, (int, float)) and math.isfinite(value) and value > 0 for value in (rtf, first_ms)):
		raise ValueError("Invalid benchmark timings")
	# Prefer audio that can be streamed in real time, then the earliest first
	# chunk. If all devices lag, prefer the one with the least playback stalling.
	return (0, first_ms, rtf) if rtf <= 1 else (1, rtf, first_ms)


class Calibration:
	def __init__(self, models):
		self._models = models
		self._stopped = threading.Event()
		self._lock = threading.Lock()
		self._process = None
		threading.Thread(target=self._run, name="mossTtsNanoCalibration", daemon=True).start()

	def stop(self):
		with self._lock:
			self._stopped.set()
			if self._process is not None:
				self._process.terminate()

	def _measure(self, device):
		with self._lock:
			if self._stopped.is_set():
				return None
			process = subprocess.Popen(
				[NATIVE_DIR / "moss_tts_nano_calibrate.exe", *self._models, runtime_path(device), device],
				stdout=subprocess.PIPE,
				stderr=subprocess.PIPE,
				encoding="utf-8",
				errors="replace",
				creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
			)
			self._process = process
		try:
			output, errors = process.communicate(timeout=120)
		except subprocess.TimeoutExpired:
			process.kill()
			process.communicate()
			raise
		finally:
			with self._lock:
				self._process = None
		if self._stopped.is_set():
			return None
		if process.returncode:
			raise RuntimeError(errors.strip() or f"Benchmark exited with code {process.returncode}")
		result = json.loads(output)
		if result["device"] != device:
			raise ValueError("Benchmark returned a different device")
		return result

	def _run(self):
		try:
			devices = _devices()
			if _cached_device(self._models, devices):
				return
			results = {}
			for device, name in devices.items():
				try:
					result = self._measure(device)
					if result is None:
						return
					results[device] = _score(result)
					log.info("MOSS-TTS-Nano %s (%s) %.0f ms to PCM, RTF %.2f", name, device, result["first_ms"], result["rtf"])
				except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.TimeoutExpired):
					log.warning("MOSS-TTS-Nano could not benchmark %s (%s)", name, device, exc_info=True)
			if results and not self._stopped.is_set():
				selected = min(results, key=results.get)
				_save_device(self._models, devices, selected)
				log.info("MOSS-TTS-Nano automatic selection: %s (%s)", devices[selected], selected)
		except Exception:
			log.error("MOSS-TTS-Nano calibration failed", exc_info=True)
