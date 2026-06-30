# MOSS-TTS-Nano add-on — install tasks
# Copyright (C) 2026
# Licensed under the Apache License, Version 2.0.

"""Install/uninstall hooks.

Per NVDA guidance this file must NOT import the add-on's native module (the
`.pyd`) or any DLL it ships, otherwise the files stay loaded and removal can
fail. We only do light, pure-Python housekeeping here.
"""

import os

import globalVars
from logHandler import log

_VOICE_STORE = os.path.join(globalVars.appArgs.configPath, "mossTtsNano_voices.json")


def onUninstall():
	# Remove the cloned-voice store written by the add-on, if present.
	try:
		if os.path.isfile(_VOICE_STORE):
			os.remove(_VOICE_STORE)
	except OSError:
		log.warning("Could not remove MOSS-TTS-Nano voice store on uninstall", exc_info=True)
