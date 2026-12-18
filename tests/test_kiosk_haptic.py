# kiosk_haptic.py(展示の 6 つの揺れを iPhone の振動のファイルにする)のテスト
import json

import numpy as np

import kiosk_haptic as kh
import speaker_test as sp


def wave(wid, x, speed, rate=None):
  w = {"id": wid, "vib": sp.encode_wave(x)[0], "speed": speed, "time": "2026-01-01 00:00:00",
       "all": {"name": "名前 " + wid, "sub": "ひとこと\n日付"}}
  if rate:
    w["rate"] = rate
  return w


def test_levels_and_files(tmp_path):
  rate = sp.WAVE_RATE
  t = np.arange(8 * rate) / rate
  # 2 秒目から弱く、4 秒目から強く揺れる 10 Hz の波(4 倍速で鳴らす → 0.5 秒・1 秒・全体 2 秒)
  x = np.sin(2 * np.pi * 10 * t) * np.where(t >= 4, 1.0, np.where(t >= 2, 0.1, 0.002))
  times, v, length = kh.levels(wave("a", x, 4), rate)
  assert length == 2 and times[-1] < 2
  quiet, weak, strong = (v[(times > a) & (times < b)].mean() for a, b in ((0.1, 0.4), (0.6, 0.9), (1.2, 1.4)))
  assert quiet < 0.05 < weak < strong and strong > 0.9 and 0.15 < weak < 0.5     # 0.6 乗で弱い所も感じられる
  # rate を持つ揺れ(花火。100 Hz)もその rate で読む
  r2 = 100
  t2 = np.arange(30 * r2) / r2
  y = np.sin(2 * np.pi * 4 * t2) * (t2 > 10)
  times2, _, length2 = kh.levels(wave("b", y, 10, r2), rate)
  assert length2 == 3 and abs(times2[1] - 0.001) < 1e-9
  data = {"waveRate": rate, "waves": [wave("a", x, 4), wave("b", y, 10, r2)]}
  kh.write_haptic(data, tmp_path)
  names = sorted(p.name for p in tmp_path.iterdir())
  assert names == ["a_kukkiri.ahap", "a_yawaraka.ahap", "b_kukkiri.ahap", "b_yawaraka.ahap", "index.html"]
  pattern = json.loads((tmp_path / "b_yawaraka.ahap").read_text(encoding="utf-8"))["Pattern"]
  assert pattern and min(e["Event"]["Time"] for e in pattern) >= 0.96 and max(e["Event"]["Time"] for e in pattern) < 3
  page = (tmp_path / "index.html").read_text(encoding="utf-8")
  assert "満点地震計の揺れを振動で感じる" in page and 'href="a_kukkiri.ahap"' in page and "10 倍速・3 秒" in page
