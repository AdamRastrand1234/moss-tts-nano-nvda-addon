"""Small initial PCM buffer to cover varying inference times."""

from .engine import FRAME_BYTES, SAMPLE_RATE

MODES = ("auto", "fast", "smooth")


def buffer_size(mode, text, rtf):
	if mode == "fast":
		seconds = 0.08
	elif mode == "smooth":
		seconds = 0.9
	else:
		duration = min(3.0, max(0.7, len(text) / 18))
		seconds = min(0.7, 0.16 + duration * max(0, rtf - 1))
	return round(seconds * SAMPLE_RATE) * FRAME_BYTES


def buffered(chunks, minimum_bytes, cancel):
	initial = bytearray()
	started = False
	for chunk in chunks:
		if cancel.is_set():
			return
		if started:
			yield chunk
		else:
			initial.extend(chunk)
			if len(initial) >= minimum_bytes:
				yield bytes(initial)
				initial.clear()
				started = True
	if initial and not cancel.is_set():
		yield bytes(initial)
