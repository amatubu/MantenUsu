# ear_test.py(耳で聴く音の試験のページ)のテスト
import base64
import json
import re

import numpy as np

import ear_test as et
import speaker_test as sp
from test_speaker_test import fake_compare


def test_build_page(tmp_path, monkeypatch):
  # 振動と同じ速さのまま、耳の音の高さだけを上げる(長さは振動と同じ)
  path = tmp_path / "compare.html"
  fake_compare(path)
  monkeypatch.setattr(sp, "WAVES", [("compare", (2, 0), "Mimatsu", "テストの地震", 20.0)])
  monkeypatch.setattr(et, "EAR_WAVES", [(0, (2, 20.0), 40)])
  text = et.build(compare=path)
  data = json.loads(re.search(r"const DATA = (.*?);\n", text).group(1))
  w = data["waves"][0]
  assert data["shifts"] == et.EAR_SHIFTS and w["vib"]["speed"] == 2 and w["ref"] == 40 and len(w["ear"]) == len(et.EAR_SHIFTS)
  pcm = lambda s: np.frombuffer(base64.b64decode(s), "<i2").astype(float)
  rate = sp.WAVE_RATE
  def dominant(x):
    seg = x[int(2.5 * rate):int(6.5 * rate)]
    f = np.fft.rfftfreq(len(seg), 1 / rate)
    return f[np.abs(np.fft.rfft(seg * np.hanning(len(seg)))).argmax()]
  # もとの揺れは 8 Hz。+200 Hz は、2 倍速にしたあとで 216 Hz → もとの波形では 8 + 100 Hz
  assert abs(dominant(pcm(w["ear"][0])) - 8) < 1
  assert abs(dominant(pcm(w["ear"][2])) - 108) < 1 and abs(dominant(pcm(w["vib"]["pcm"])) - 18) < 1
  assert all(len(pcm(e)) == len(pcm(w["vib"]["pcm"])) == 20 * rate for e in w["ear"])
