# MOSS-TTS-Nano add-on — voice management global plugin
# Copyright (C) 2026
# Licensed under the Apache License, Version 2.0.

"""Adds a "MOSS-TTS-Nano Voices" category to NVDA's settings dialog where the
user can add cloned voices from a local WAV file or delete existing ones.

The driver (synthDrivers/moss_tts_nano.py) reads the same store, so added voices
appear in the standard NVDA voice combo box after a settings refresh.
"""

import os

import globalVars
import globalPluginHandler
import gui
import wx
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel
from logHandler import log

from . import voiceStore


class MossVoicesPanel(SettingsPanel):
	# Translators: title of the MOSS-TTS-Nano voice-management settings panel.
	title = _("MOSS-TTS-Nano 发音人")

	def makeSettings(self, settingsSizer):
		helper = gui.guiHelper.BoxSizerHelper(self, sizer=settingsSizer)

		# Translators: label for the list of cloned voices.
		self._listBox = helper.addLabeledControl(
			_("克隆发音人(&V)："), wx.ListBox, style=wx.LB_SINGLE
		)
		self._reloadList()

		buttons = gui.guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: button to add a cloned voice from an audio file.
		addBtn = buttons.addButton(self, label=_("添加(&A)..."))
		# Translators: button to delete the selected cloned voice.
		self._deleteBtn = buttons.addButton(self, label=_("删除(&D)"))
		settingsSizer.Add(buttons.sizer)

		addBtn.Bind(wx.EVT_BUTTON, self._onAdd)
		self._deleteBtn.Bind(wx.EVT_BUTTON, self._onDelete)
		self._updateButtons()
		self._listBox.Bind(wx.EVT_LISTBOX, lambda evt: self._updateButtons())

	def _reloadList(self):
		self._voices = voiceStore.load_voices()
		self._listBox.Set([v["name"] for v in self._voices])

	def _updateButtons(self):
		self._deleteBtn.Enable(self._listBox.GetSelection() != wx.NOT_FOUND)

	def _onAdd(self, evt):
		# Translators: title of the dialog asking for the cloned voice name.
		with wx.TextEntryDialog(self, _("发音人名称："), _("添加克隆发音人")) as nameDlg:
			if nameDlg.ShowModal() != wx.ID_OK:
				return
			name = nameDlg.GetValue().strip()
		if not name:
			return
		# Translators: file picker title for the reference audio file (WAV or MP3).
		with wx.FileDialog(
			self,
			_("选择参考音频文件"),
			wildcard=_("音频文件 (*.wav;*.mp3)|*.wav;*.mp3|WAV 文件 (*.wav)|*.wav|MP3 文件 (*.mp3)|*.mp3|所有文件 (*.*)|*.*"),
			style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
		) as fileDlg:
			if fileDlg.ShowModal() != wx.ID_OK:
				return
			wavPath = fileDlg.GetPath()
		if not os.path.isfile(wavPath):
			return
		voiceStore.add_voice(name, wavPath)
		self._reloadList()
		# Select the newly added voice.
		idx = self._listBox.FindString(name)
		if idx != wx.NOT_FOUND:
			self._listBox.SetSelection(idx)
		self._updateButtons()

	def _onDelete(self, evt):
		idx = self._listBox.GetSelection()
		if idx == wx.NOT_FOUND:
			return
		name = self._voices[idx]["name"]
		voiceStore.remove_voice(name)
		self._reloadList()
		self._updateButtons()

	def onSave(self):
		# Changes are persisted immediately on add/delete; nothing to do here.
		pass


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._calibration = None
		try:
			NVDASettingsDialog.categoryClasses.append(MossVoicesPanel)
		except Exception:
			log.error("Could not register MOSS-TTS-Nano voices panel", exc_info=True)
		if not globalVars.appArgs.secure:
			try:
				from synthDrivers._mossTtsNano import model_dirs
				from synthDrivers._mossTtsNano.calibration import Calibration

				models = model_dirs()
				if models:
					self._calibration = Calibration(models)
			except (ImportError, OSError):
				log.warning("Could not start MOSS-TTS-Nano device calibration", exc_info=True)

	def terminate(self, *args, **kwargs):
		if self._calibration is not None:
			self._calibration.stop()
		try:
			NVDASettingsDialog.categoryClasses.remove(MossVoicesPanel)
		except ValueError:
			pass
		super().terminate(*args, **kwargs)
