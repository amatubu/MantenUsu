# 振動スピーカーの試験の音のページ(speaker_test.py)のテスト
import base64
import json
import re

import numpy as np

import speaker_test as sp
from haptic_export import load_page
from haptic_page import HAPTIC
from quake_wave_view import encode_samples
from test_haptic_export import fake_page


def test_quake_segment_and_encoding(tmp_path):
  page = tmp_path / "page.html"
  fake_page(page)
  meta, blocks = load_page(page)
  time, seg = sp.quake_segment(meta, blocks, 3, "Mimatsu", 12.0)
  x = seg["x"]
  # P の 2 秒前から 12 秒分を 1000 Hz に。揺れ(発生の 2〜6 秒)は、切り出しの 2〜6 秒にある
  assert time == "2026-05-20 23:51:57" and len(x) == 12 * sp.WAVE_RATE
  assert seg["marks"]["P"] == sp.LEAD and abs(seg["marks"]["S"] - 2.7) < 1e-9
  t = np.arange(len(x)) / sp.WAVE_RATE
  assert np.abs(x[(t > 2.5) & (t < 5.5)]).max() > 10 * np.abs(x[t > 8]).max()
  pcm, peak = sp.encode_wave(x)
  back = np.frombuffer(base64.b64decode(pcm), dtype="<i2")
  assert np.abs(back).max() == 32767 and abs(peak - np.abs(x).max()) < 1e-6


# 比べるページ: テーマ 2 の段 0、125 Hz、基準の -10 秒から 40 秒。P は 12 秒・S は 19 秒の見込み、P から 8 Hz の揺れ(途中に記録の無い所)
def fake_compare(path):
  rate, t0, n = 125, -10.0, 40 * 125
  t = t0 + np.arange(n) / rate
  rng = np.random.default_rng(1)
  x = np.round(rng.normal(0, 3, n) + np.where(t >= 12, 1500 * np.sin(2 * np.pi * 8 * t) * np.exp(-(t - 12) / 8), 0))
  item = {"d": encode_samples(x), "s": 2.0, "g": [[4800, 4900]]}
  meta = {"haptic": HAPTIC, "themes": [{"no": 2, "rate": rate, "n": n, "t0": t0,
          "rows": [{"time": "2026-10-25 12:23:08", "phases": {"Mimatsu": {"p": 12.0, "s": 19.0}}}]}]}
  path.write_text(f'<script type="application/json" id="meta">{json.dumps(meta)}</script>\n'
                  f'<script type="application/json" id="w2_0">{json.dumps({"Mimatsu": {"U": item}})}</script>', encoding="utf-8")


def test_compare_segment(tmp_path):
  path = tmp_path / "compare.html"
  fake_compare(path)
  meta, blocks = sp.load_compare(path)
  time, seg = sp.compare_segment(meta, blocks, (2, 0), "Mimatsu", 20.0)
  x = seg["x"]
  t = np.arange(len(x)) / sp.WAVE_RATE
  assert time == "2026-10-25 12:23:08" and len(x) == 20 * sp.WAVE_RATE
  assert seg["marks"] == {"P": sp.LEAD, "S": sp.LEAD + 7.0}
  # P(切り出しの 2 秒)の前は静か、後ろは揺れる。強さの曲線も P の前は 0 で、P のすぐ後がいちばん強い
  assert np.abs(x[(t > 2.3) & (t < 4)]).max() > 20 * np.abs(x[t < 1.5]).max()
  lv = seg["level"]()
  lt = lv["t0"] + np.arange(len(lv["v"])) * lv["dt"]
  v = np.array(lv["v"])
  assert abs(lv["dt"] - 0.04) < 1e-9 and v[lt < 1.2].max() == 0 and 2 < lt[v.argmax()] < 4


def test_build_page(tmp_path):
  page = tmp_path / "page.html"
  fake_page(page)
  text = sp.build(page, [("quake", 3, "Mimatsu", "テストの地震", 12.0)])
  data = json.loads(re.search(r"const DATA = (.*?);\n", text).group(1))
  assert data["tones"] == sp.TONES and data["waveRate"] == sp.WAVE_RATE
  assert data["waves"][0]["name"] == "テストの地震" and len(data["waves"][0]["env"]) == 240
  assert "Math.sin(Math.PI * d) / (Math.PI * d)" in text     # 音にするときは帯域を制限した補間(直線でつなぐと高い雑音が出る)


def test_freq_shift_moves_tone_up():
  # 10 Hz の音を +30 Hz ずらすと 40 Hz になり、長さと大きさはほぼ変わらない
  t = np.arange(4 * sp.WAVE_RATE) / sp.WAVE_RATE
  y = sp.freq_shift(np.sin(2 * np.pi * 10 * t), 30.0)
  spec = np.abs(np.fft.rfft(y))
  freqs = np.fft.rfftfreq(len(y), 1 / sp.WAVE_RATE)
  assert len(y) == len(t) and abs(freqs[spec.argmax()] - 40) < 0.5
  assert 0.9 < np.abs(y[500:-500]).max() < 1.1


def test_build_page_strength_and_shift(tmp_path):
  page = tmp_path / "page.html"
  fake_page(page)
  text = sp.build(page, [("quake", 3, "Mimatsu", "テストの地震", 12.0)])
  data = json.loads(re.search(r"const DATA = (.*?);\n", text).group(1))
  w = data["waves"][0]
  assert data["carrier"] == sp.CARRIER and data["shifts"] == [list(v) for v in sp.SHIFTS]
  # 強さの曲線: 20 ms ごと。揺れ(切り出しの 2〜6 秒)の所が強く、その前(フィルタと平均でにじむ分を除く)は 0。地震が 1 つなら「それぞれ」と「本当の比」は同じ
  lv = w["lvEach"]
  t = lv["t0"] + np.arange(len(lv["v"])) * lv["dt"]
  v = np.array(lv["v"])
  assert abs(lv["dt"] - 0.02) < 1e-9 and v.max() > 0.95
  assert v[t < 1.2].max() == 0 and v[(t > 2.5) & (t < 5.5)].min() > 0.5
  assert w["lvReal"] == lv
  assert len(w["shifts"]) == len(sp.SHIFTS)
  assert all(len(base64.b64decode(d["pcm"])) == len(base64.b64decode(w["pcm"])) for d in w["shifts"])


def test_compare_segment_without_p(tmp_path):
  # P波の見込みが無い段(花火・列車): 基準の時刻からの start 秒から切り出し、P・S の線は引かない。帯域を広げると高い揺れも残る
  path = tmp_path / "compare.html"
  fake_compare(path)
  meta, blocks = sp.load_compare(path)
  _, seg = sp.compare_segment(meta, blocks, (2, 0), "Mimatsu", 10.0, {"start": 10.0})
  assert seg["marks"] == {} and len(seg["x"]) == 10 * sp.WAVE_RATE
  t = np.arange(len(seg["x"])) / sp.WAVE_RATE
  assert np.abs(seg["x"][(t > 2.3) & (t < 4)]).max() > 20 * np.abs(seg["x"][t < 1.5]).max()     # 揺れは 12 秒 = 切り出しの 2 秒から
  rate = 250
  x = np.sin(2 * np.pi * 45 * np.arange(10 * rate) / rate) * 1000
  narrow, wide = sp.filtered(x, rate)[500:-500], sp.filtered(x, rate, (2.0, 80.0))[500:-500]
  assert np.abs(narrow).max() < 0.1 * np.abs(wide).max()
