# 振動スピーカーの試験の音のページ(speaker_test.py)のテスト
import base64
import json
import re

import numpy as np

import speaker_test as sp
from haptic_export import load_page
from test_haptic_export import fake_page


def test_wave_segment_and_encoding(tmp_path):
  page = tmp_path / "page.html"
  fake_page(page)
  meta, blocks = load_page(page)
  ev, x, marks = sp.wave_segment(meta, blocks, 3, "Mimatsu")
  # P の 2 秒前から 12 秒分を 1000 Hz に。揺れ(発生の 2〜6 秒)は、切り出しの 2〜6 秒にある
  assert len(x) == int(sp.LENGTH * sp.WAVE_RATE)
  assert marks["P"] == sp.LEAD and abs(marks["S"] - 2.7) < 1e-9
  t = np.arange(len(x)) / sp.WAVE_RATE
  assert np.abs(x[(t > 2.5) & (t < 5.5)]).max() > 10 * np.abs(x[t > 8]).max()
  pcm, peak = sp.encode_wave(x)
  back = np.frombuffer(base64.b64decode(pcm), dtype="<i2")
  assert np.abs(back).max() == 32767 and abs(peak - np.abs(x).max()) < 1e-6


def test_build_page(tmp_path):
  page = tmp_path / "page.html"
  fake_page(page)
  text = sp.build(page, [(3, "Mimatsu", "テストの地震")])
  data = json.loads(re.search(r"const DATA = (.*?);\n", text).group(1))
  assert data["tones"] == sp.TONES and data["waveRate"] == sp.WAVE_RATE
  assert data["waves"][0]["name"] == "テストの地震" and len(data["waves"][0]["env"]) == 240
