"""Assemble the .nvda-addon package.

Steps:
  1. (optional) cargo build --release  -> target/release/moss_tts_nano_native.dll
  2. copy the cdylib into addon/synthDrivers/ as moss_tts_nano_native.pyd
  3. copy DirectML.dll beside it (shipped by `ort`; harmless if unused)
  4. (optional) copy the ONNX models into addon/synthDrivers/models/
  5. zip the addon/ tree into dist/<name>-<version>.nvda-addon

Usage:
    python tools/buildAddon.py [--build] [--with-models DIR_CONTAINING_models]
"""

import argparse
import configparser
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "addon")
SYNTH_DIR = os.path.join(ADDON, "synthDrivers")
TARGET_REL = os.path.join(ROOT, "target", "release")
DIST = os.path.join(ROOT, "dist")


def _read_manifest():
	cp = configparser.ConfigParser()
	# manifest.ini has no section header; wrap it.
	with open(os.path.join(ADDON, "manifest.ini"), "r", encoding="utf-8") as f:
		cp.read_string("[m]\n" + f.read())
	return cp["m"]["name"].strip(), cp["m"]["version"].strip()


def _cargo_build():
	print("[i] cargo build --release ...")
	subprocess.check_call(["cargo", "build", "--release"], cwd=ROOT)


def _copy_native():
	src = os.path.join(TARGET_REL, "moss_tts_nano_native.dll")
	if not os.path.isfile(src):
		sys.exit(f"[!] {src} not found; run with --build or `cargo build --release` first")
	# Remove artifacts from the previous (flat) layout so they are not packaged.
	for stale in ("moss_tts_nano_native.pyd", "DirectML.dll", "onnxruntime.dll"):
		p = os.path.join(SYNTH_DIR, stale)
		if os.path.isfile(p):
			os.remove(p)
			print(f"[i] removed stale {p}")

	dst = os.path.join(SYNTH_DIR, "moss_tts_nano_native.pyd")
	shutil.copyfile(src, dst)
	print(f"[ok] {dst}")
	# ONNX Runtime is statically linked into the .pyd (verified: it synthesizes
	# with no onnxruntime.dll / DirectML.dll beside it), so nothing else to ship.


def _copy_models(src_root):
	models_src = os.path.join(src_root, "models")
	if not os.path.isdir(models_src):
		sys.exit(f"[!] no 'models' dir under {src_root}")
	dst = os.path.join(SYNTH_DIR, "models")
	if os.path.isdir(dst):
		shutil.rmtree(dst)
	print("[i] copying models (large, please wait) ...")
	shutil.copytree(models_src, dst)
	print(f"[ok] {dst}")


def _zip_addon(name, version):
	os.makedirs(DIST, exist_ok=True)
	out = os.path.join(DIST, f"{name}-{version}.nvda-addon")
	if os.path.exists(out):
		os.remove(out)
	with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
		for base, _dirs, files in os.walk(ADDON):
			for fn in files:
				if fn.endswith((".pyc", ".pyo")):
					continue
				full = os.path.join(base, fn)
				arc = os.path.relpath(full, ADDON)
				zf.write(full, arc)
	print(f"[done] {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")


def main():
	ap = argparse.ArgumentParser()
	ap.add_argument("--build", action="store_true", help="run cargo build --release first")
	ap.add_argument(
		"--with-models",
		metavar="DIR",
		help="path to a directory containing a 'models' subfolder to bundle",
	)
	args = ap.parse_args()

	if args.build:
		_cargo_build()
	_copy_native()
	if args.with_models:
		_copy_models(args.with_models)

	name, version = _read_manifest()
	_zip_addon(name, version)


if __name__ == "__main__":
	main()
