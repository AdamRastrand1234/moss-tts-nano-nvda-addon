# MOSS-TTS-Nano add-on — cloned-voice store
# Copyright (C) 2026
# Licensed under the Apache License, Version 2.0.

"""Persistent store of user-added (cloned) voices.

A cloned voice is just a display name plus the path to a reference WAV file the
engine clones from. Stored as JSON next to NVDA's configuration so that both the
synth driver (which reads it to build the voice list) and the settings panel
(which edits it) see the same data.
"""

import json
import os
import threading

import globalVars
from logHandler import log

_LOCK = threading.Lock()
_FILE_NAME = "mossTtsNano_voices.json"

#: Prefix marking a voice id as a cloned voice (vs. a built-in preset).
CLONE_PREFIX = "clone:"


def _store_path():
	return os.path.join(globalVars.appArgs.configPath, _FILE_NAME)


def load_voices():
	"""Return the list of cloned voices as ``[{"name": str, "wav": str}, ...]``."""
	path = _store_path()
	with _LOCK:
		if not os.path.isfile(path):
			return []
		try:
			with open(path, "r", encoding="utf-8") as f:
				data = json.load(f)
		except (OSError, ValueError):
			log.warning("Could not read MOSS-TTS-Nano voice store", exc_info=True)
			return []
	voices = data.get("voices", []) if isinstance(data, dict) else []
	# Keep only well-formed, existing entries.
	result = []
	for v in voices:
		name = (v or {}).get("name")
		wav = (v or {}).get("wav")
		if name and wav:
			result.append({"name": str(name), "wav": str(wav)})
	return result


def save_voices(voices):
	"""Persist the given list of ``{"name", "wav"}`` dicts."""
	path = _store_path()
	with _LOCK:
		try:
			with open(path, "w", encoding="utf-8") as f:
				json.dump({"voices": voices}, f, ensure_ascii=False, indent=2)
		except OSError:
			log.error("Could not write MOSS-TTS-Nano voice store", exc_info=True)


def add_voice(name, wav_path):
	"""Add or update a cloned voice. Returns the updated list."""
	voices = load_voices()
	voices = [v for v in voices if v["name"] != name]
	voices.append({"name": name, "wav": wav_path})
	save_voices(voices)
	return voices


def remove_voice(name):
	"""Delete a cloned voice by name. Returns the updated list."""
	voices = [v for v in load_voices() if v["name"] != name]
	save_voices(voices)
	return voices
