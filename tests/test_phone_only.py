import json
import os
import struct
import sys
import tempfile
import tkinter as tk
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import matplotlib
matplotlib.use("TkAgg")
from obspy import Stream, Trace, UTCDateTime

import phone_records
import waveform_window


# iSeismometer の記録の形(.bin と .json の組)を作る。100 Hz、z に重力、x に 2 Hz の揺れ
def write_record(folder, start_utc, seconds):
  n = seconds * 100
  t = np.arange(n) / 100
  x = 0.01 * np.sin(2 * np.pi * 2 * t)
  name = start_utc.strftime("%Y%m%d_%H%M%S")
  with open(folder / f"{name}.bin", "wb") as f:
    for k in range(n):
      f.write(struct.pack("<Qfff", int(t[k] * 1e6), x[k], 0.0, 1.0))
  meta = {"startDate": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
          "endDate": (start_utc + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ"),
          "channels": ["x", "y", "z"]}
  (folder / f"{name}.json").write_text(json.dumps(meta))


class TestLoadPeriod(unittest.TestCase):
  """満点の記録が無い期間を、iPhone の記録だけで読む(phone_records.load_period)"""

  def setUp(self):
    self.dir = Path(tempfile.mkdtemp())
    # 日本時間 2026/12/11 03:00〜03:06 の記録(UTC では 12/10 18:00 から)
    write_record(self.dir, datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc), 360)
    phone_records._index["key"] = None
    p = mock.patch.object(phone_records, "search_dirs", return_value=[self.dir])
    p.start()
    self.addCleanup(p.stop)

  def test_period_in_jst_and_100hz(self):
    st = phone_records.load_period(datetime(2026, 12, 11, 3, 1), datetime(2026, 12, 11, 3, 2))
    self.assertEqual([tr.stats.channel for tr in st], ["U", "N", "E"])
    tr = st.select(channel="N")[0]
    # 終了の分も含めて 2 分、100 Hz
    self.assertEqual(tr.stats.npts, 12000)
    self.assertEqual(tr.stats.starttime, UTCDateTime(2026, 12, 11, 3, 1))
    self.assertEqual(tr.stats.station, phone_records.STATION)
    # 北(X)の 2 Hz の揺れが速度として出る: 振幅 0.01 g / (2π·2) ≈ 7.8 mm/s = 7.8e6 nm/s
    self.assertAlmostEqual(np.abs(tr.data[3000:9000]).max() / 7.8e6, 1.0, delta=0.1)

  def test_no_record(self):
    self.assertIsNone(phone_records.load_period(datetime(2026, 12, 12, 3, 0), datetime(2026, 12, 12, 3, 1)))


def phone_stream():
  st = Stream()
  rng = np.random.default_rng(0)
  for c in "UNE":
    st += Trace(rng.normal(size=6000), header={"station": phone_records.STATION, "network": "PH", "channel": c,
                                               "sampling_rate": 100.0, "starttime": UTCDateTime(2026, 12, 18, 21, 54)})
  return st


def walk(w):
  for c in w.winfo_children():
    yield c
    yield from walk(c)


class TestPhoneOnlyWindow(unittest.TestCase):
  """iPhone の記録だけで開いた波形表示の画面: 震度推定・P波・S波検出は押せない、iPhone を並べる段は出さない"""

  def setUp(self):
    try:
      self.root = tk.Tk()
    except tk.TclError:
      self.skipTest("画面が使えない")
    self.root.withdraw()
    self.addCleanup(self.root.destroy)

  def open(self, phone_only):
    figs = []
    real = waveform_window.create_waveform_figure
    with mock.patch.object(waveform_window, "create_waveform_figure",
                           side_effect=lambda st: figs.append(real(st)) or figs[-1]), \
         mock.patch.object(waveform_window.phone_records, "available", return_value=True):
      win = waveform_window.open_waveform_window(self.root, phone_stream(), "test", phone_only=phone_only)
    self.addCleanup(lambda: win.winfo_exists() and win.event_generate("<<CloseWaveform>>"))
    return win, figs[0]

  def buttons(self, win):
    return {str(w.cget("text")).split(" ")[0].split("(")[0]: w for w in walk(win) if isinstance(w, ttk.Button)}

  def test_phone_only(self):
    win, fig = self.open(True)
    b = self.buttons(win)
    self.assertTrue(b["震度推定"].instate(["disabled"]))
    self.assertTrue(b["P波・S波検出"].instate(["disabled"]))
    self.assertFalse(b["▶"].instate(["disabled"]))   # 聴く・揺らすは使える
    texts = [str(w.cget("text")) for w in walk(win) if isinstance(w, ttk.Checkbutton)]
    self.assertFalse(any("iPhone の揺れを並べる" in t for t in texts))
    self.assertIn("iPhone", fig._suptitle.get_text())
    self.assertNotIn("満点", fig._suptitle.get_text())
    self.assertIn(phone_records.TITLE, win.title())

  def test_normal_window_keeps_buttons(self):
    win, _fig = self.open(False)
    self.assertFalse(self.buttons(win)["震度推定"].instate(["disabled"]))


class TestAskPhoneOnly(unittest.TestCase):
  """メイン画面の「実行」で満点の記録が無いとき、iPhone の記録だけで開くかたずねる(open_phone_only)"""

  def setUp(self):
    import UsuMantenViewer
    self.app_mod = UsuMantenViewer
    self.app = SimpleNamespace(root=None, add_history=mock.Mock(), load_phone_range=mock.Mock())
    self.args = (datetime(2026, 12, 18, 21, 54), datetime(2026, 12, 18, 21, 58), "202612182154", "202612182158",
                 "北海道東方沖", None, True)

  def run_open(self, loaded, answer):
    m = self.app_mod
    with mock.patch.object(m.phone_records, "available", return_value=True), \
         mock.patch.object(m.phone_records, "load_period", return_value=loaded), \
         mock.patch.object(m.messagebox, "askyesno", return_value=answer) as ask, \
         mock.patch.object(m.messagebox, "showwarning") as warn, \
         mock.patch.object(m, "open_waveform_window", return_value="win") as open_win:
      result = m.MantenUsuSeismographApp.open_phone_only(self.app, *self.args)
    return result, ask, warn, open_win

  def test_yes_opens_phone_only_and_adds_history(self):
    result, ask, _warn, open_win = self.run_open(phone_stream(), True)
    self.assertEqual(result, "win")
    ask.assert_called_once()
    self.assertTrue(open_win.call_args.kwargs["phone_only"])
    self.app.add_history.assert_called_once_with("202612182154", "202612182158", "北海道東方沖")

  def test_no_does_nothing(self):
    result, _ask, _warn, open_win = self.run_open(phone_stream(), False)
    self.assertIsNone(result)
    open_win.assert_not_called()
    self.app.add_history.assert_not_called()

  def test_no_phone_record_warns(self):
    result, ask, warn, open_win = self.run_open(None, True)
    self.assertIsNone(result)
    ask.assert_not_called()
    warn.assert_called_once()
    open_win.assert_not_called()


if __name__ == "__main__":
  unittest.main()
