# shake_kiosk.py(揺れを体で感じる展示のページ)のテスト
import base64
import json
import re
from datetime import datetime, timedelta

import numpy as np
import obspy

import shake_kiosk as sk
import speaker_test as sp
from test_speaker_test import fake_compare


def pcm(s):
  return np.frombuffer(base64.b64decode(s), "<i2").astype(float)

def dominant(x, a, b, rate=sp.WAVE_RATE):
  seg = x[int(a * rate):int(b * rate)]
  f = np.fft.rfftfreq(len(seg), 1 / rate)
  return f[np.abs(np.fft.rfft(seg * np.hanning(len(seg)))).argmax()]


def test_build_page(tmp_path):
  # 比べるページの段と daily_zips の記録を切り出し、振動と耳の音(+100 Hz)を入れる
  path = tmp_path / "compare.html"
  fake_compare(path)
  p_time = datetime(2025, 12, 8, 23, 15, 40, 500000)
  def load(t0, t1):
    # 1 分の頭から始まる 250 Hz の記録。P波から 6 Hz の揺れ
    start = t0.replace(second=0, microsecond=0)
    rate, n = 250.0, int((t1 - start).total_seconds() * 250) + 250
    t = np.arange(n) / rate - (p_time - start).total_seconds()
    x = np.where(t >= 0, 5000 * np.sin(2 * np.pi * 6 * t) * np.exp(-np.clip(t, 0, None) / 20), 0) + np.random.default_rng(2).normal(0, 2, n)
    tr = obspy.Trace(x.astype(np.int32), {"station": "Mimatsu", "channel": "U", "sampling_rate": rate,
                                          "starttime": obspy.UTCDateTime(start.isoformat())})
    return obspy.Stream([tr])
  kiosk = [("a", ("compare", (2, 0), "Mimatsu", None, 20.0), (2, 20.0, 40), True, "A", "テストの地震", "ひとこと", "せつめい"),
           ("b", ("win", p_time, "Mimatsu", 5.0, 30.0), (2, 0.0, 40), False, "B", "とおくの じしん", "ひとこと", "せつめい")]
  text = sk.build(compare=path, load=load, kiosk=kiosk)
  data = json.loads(re.search(r"const DATA = (.*?);\n", text).group(1))
  a, b = data["waves"]
  assert [w["kids"] for w in data["waves"]] == [True, False] and a["speed"] == 2
  assert a["all"] == {"name": "テストの地震", "sub": "ひとこと", "after": "せつめい"}     # ADULT に無い id は、こどもの言葉のまま
  rate = sp.WAVE_RATE
  # もとの揺れは 8 Hz。振動は 2 倍速で +20 Hz → もとの波形では +10 Hz、耳は 2 倍速で +100 Hz → +50 Hz
  assert abs(dominant(pcm(a["vib"]), 2.5, 6.5) - 18) < 1 and abs(dominant(pcm(a["ear"]), 2.5, 6.5) - 58) < 1
  assert len(pcm(a["vib"])) == len(pcm(a["ear"])) == 20 * rate and len(a["env"]) == 20 * rate // 50
  # daily_zips の記録(振動の高さは上げない): P波の 5 秒前から 30 秒。P波より前は静か(端と P波のすぐ前は、解析信号とフィルタの広がりがあるので除く)
  x = pcm(b["vib"])
  assert len(x) == 30 * rate and b["time"] == "2025-12-08 23:15:40"
  assert np.abs(x[int(5.3 * rate):int(8 * rate)]).max() > 10 * np.abs(x[int(0.5 * rate):int(4 * rate)]).max()
  assert abs(dominant(x, 6, 14) - 6) < 1 and b["plain"] is None
  # 音だけ: 高さを上げない波形を、速めて聴く(地震は 40 倍速など)
  assert a["ref"] == 40 and abs(dominant(pcm(a["plain"]), 2.5, 6.5) - 8) < 1 and '["ear", "音だけ(速めて聴く)"]' in text
  # 設定はアドレスと、左上の隅の長押しの両方で変えられる
  assert "URLSearchParams(location.search)" in text and "setTimeout(openAdmin, 3000)" in text
  # 読み直すときは、押したことが分かるように「読み直しています」を出す
  assert 'id="loading"' in text and "読み直しています…" in text
  # クイズ: いまの組から前の問題と違う揺れを選び、名前を出さずに鳴らして、揺れのボタンで答える。設定で出さないこともできる
  assert 'id="quizBtn"' in text and 'id="ask"' in text and "w.id !== lastQuiz" in text and 'id="answerBtn"' in text and "ask(true)" in text and "#askBox.hold { pointer-events: none" in text and 'quiz: [["1", "出す"], ["0", "出さない"]]' in text


def test_kiosk_list():
  # ぜんぶは 6 つ、こども向けは 4 つ(発破と貨物列車を除く)
  assert len(sk.KIOSK) == 6
  assert [k[0] for k in sk.KIOSK if k[3]] == ["usu", "far", "express", "fireworks"]
  # 「ぜんぶ」は中学生以上向けの言葉(すべての揺れにある)
  assert set(sk.ADULT) == {k[0] for k in sk.KIOSK} and all(len(v) == 3 and all(v) for v in sk.ADULT.values())


def test_service_worker():
  # オフライン用: ページを取っておき、つながらないときは取っておいたページを出す。版が変わると古い取っておきを消す
  js = sk.service_worker("index.html", "abc123")
  assert 'const PAGE = "index.html", PREFIX = "shake-kiosk-" + PAGE.replace(' in js and "CACHE = PREFIX + \"abc123\";" in js
  assert "cache.match(PAGE)" in js and "caches.delete(k)" in js and "__" not in js
  # ブラウザの HTTP のキャッシュの古いページを使わない
  assert 'cache: "reload"' in js and 'cache: "no-cache"' in js
  # 同じフォルダのほかのページ(phone.html)とぶつからないように: 取っておきの名前はページごと、受け持つ範囲はそのページだけ
  assert 'k.startsWith(PREFIX)' in js and 'PAGE === "index.html" && url.pathname.endsWith("/")' in js
  page = lambda sw: re.search(r"navigator\.serviceWorker\.register\((.*?)\)\.catch", sk.build(kiosk=[], sw=sw)).group(1)
  assert page("index_sw.js") == '"index_sw.js", { scope: "./" }'
  assert page("phone_sw.js") == '"phone_sw.js", { scope: "./phone.html" }'


def test_tame():
  # 大きな 1 発を弱め、小さな揺れとの差を縮める。雑音だけの所はさらに小さくする
  rate = 100
  rng = np.random.default_rng(1)
  x = rng.normal(0, 1, 30 * rate)
  for t, a in ((5, 10), (15, 10), (25, 100)):                 # 小さな 2 発と大きな 1 発(0.3 秒の 30 Hz)
    i = t * rate
    x[i:i + 30] += a * np.sin(2 * np.pi * 30 * np.arange(30) / rate)
  y = sk.tame(x, rate)
  peak = lambda v, t: np.abs(v[t * rate:t * rate + 30]).max()
  assert peak(x, 25) / peak(x, 5) > 8 and peak(y, 25) / peak(y, 5) < 4
  noise = lambda v: np.abs(v[10 * rate:13 * rate]).max()
  assert peak(y, 5) / noise(y) > 1.5 * peak(x, 5) / noise(x)


def test_show():
  # 長い記録(花火)を 20〜40 Hz にして 10 倍速。耳の音は 100 Hz のまま、振動は 1 発ごとの強さで 4 Hz(40 Hz / 10)
  t0, t1 = datetime(2026, 6, 27, 21, 0, 0), datetime(2026, 6, 27, 21, 1, 0)
  shots = [10, 20, 30, 45]
  def load(a, b):
    rate, n = 250.0, int((b - a).total_seconds() * 250)
    t = np.arange(n) / rate
    x = np.random.default_rng(3).normal(0, 2, n) + 3 * np.sin(2 * np.pi * 3 * t)     # 雑音と、低い揺れ(フィルタで消える)
    for s in shots:
      m = (t >= s) & (t < s + 0.4)
      x[m] += 200 * np.sin(2 * np.pi * 30 * t[m])
    return obspy.Stream([obspy.Trace(x.astype(np.int32), {"station": "Hokudai", "channel": "U", "sampling_rate": rate,
                                                          "starttime": obspy.UTCDateTime(a.isoformat())})])
  time, vib, ear, rate = sk.show_cut(load, t0, t1, "Hokudai", {"speed": 10})
  assert time == "2026-06-27 21:00:00" and rate == 100 and len(vib) == len(ear) == 60 * rate
  env = np.abs(vib)
  for s in shots:
    assert env[s * rate:s * rate + 40].max() > 5 * env[(s + 3) * rate:(s + 4) * rate].max()
  kiosk = [("fw", ("show", (t0, t1), "Hokudai", {}, 0), (10, 0.0, 10), True, "F", "はなび", "ひとこと", "せつめい")]
  data = json.loads(re.search(r"const DATA = (.*?);\n", sk.build(load=load, kiosk=kiosk, page=None)).group(1))
  w = data["waves"][0]
  assert w["rate"] == 100 and w["length"] == 60 and w["speed"] == w["ref"] == 10 and w["plain"] == w["ear"]
