# waveform_sound.py
# 波形表示の画面で、波形を音にして聴く(TODO 48)
#   音にする処理は、クイズ・比べるページ(shake_quiz.py)と同じ:
#   表示のフィルタ(A〜D・L。なしも選べる)→ 0.2 Hz の高域通過と電気の 50・100 Hz のノッチ → 最大でそろえる
#   フィルタはどれも往復(位相のずれなし)でかける
#   音は WAV にして、Mac は afplay、Windows は winsound(Python に入っている)で鳴らす。新しいライブラリは使わない
#   振動スピーカーで揺らす音(shake_samples)は、展示のページ(shake_kiosk.py)と同じ作り方(TODO 62 の続き)
import os
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np
from scipy import fft, signal

from quake_wave_view import filter_sections
from shake_quiz import ALL_FILTERS, audio_sections

# 選べる速さ(倍率)と、はじめの速さ
SPEEDS = (5, 10, 20, 40, 80)
DEFAULT_SPEED = 40
# 表示と音のフィルタ: [(画面に出す名前, (下限, 上限) [Hz] または None)]。クイズと同じ A〜D と L
FILTER_CHOICES = [("なし", None)] + [(f"{key} {lo:g}〜{hi:g} Hz", (lo, hi)) for key, lo, hi, _sound in ALL_FILTERS]
# 音のサンプリング [Hz](波形を速めた周波数から、帯域を制限して直す)
SOUND_RATE = 16000
# 音の長さの上限 [秒](長すぎる範囲を遅い速さで聴こうとしたとき)
MAX_SOUND_SECONDS = 600
# 音の始めと終わりを絞る長さ [秒](プツッという音を防ぐ)
FADE_SECONDS = 0.03
# 最大でそろえるときの大きさ(1 が上限)
PEAK_LEVEL = 0.9


# 振動スピーカーで揺らす(展示のページ shake_kiosk.py と同じ鳴らし方)
#   揺らし方: (画面に出す名前, 速さ(倍率), 速めたあとで上げる高さ [Hz])
#     近い地震は 4 倍速、遠くの地震は 2 倍速 +20 Hz、列車・花火はもとの速さ +10 Hz(振動スピーカーは 20 Hz より低い揺れを出しにくい)
#     選んだら、画面の表示のフィルタをその揺らし方のものにする(SHAKE_FILTER。波形の画面で): 列車・花火は D(20〜40 Hz)、地震は なし
SHAKE_FILTER = {4: "なし", 2: "なし", 1: "D 20〜40 Hz"}
SHAKE_CHOICES = [("×4(近い地震)", 4, 0.0), ("×2 +20 Hz(遠くの地震)", 2, 20.0), ("×1 +10 Hz(列車・花火)", 1, 10.0)]
#   出し方: (画面に出す名前, 記号)。混ぜる = 振動と音(耳で聞く音)を足して 1 つのスピーカーで、lr = 左に音・右に振動、vib = 振動だけ
SHAKE_OUTPUTS = [("振動と音を混ぜる", "mix"), ("左: 音 / 右: 振動", "lr"), ("振動だけ", "vib")]
# 耳の音を、振動と同じ速さのまま上げる高さ [Hz](展示と同じ。耳で聞こえるように)
EAR_SHIFT = 100.0
# 表示のフィルタが「なし」のときの揺らす帯域 [Hz]。もとの速さ(列車など)は高い揺れも残す
SHAKE_BAND = (2.0, 30.0)
SHAKE_BAND_PLAIN = (2.0, 80.0)


# 係数の表 [[b0, b1, b2, a1, a2], ...] を scipy の sos の形にする
def to_sos(rows):
  return np.array([[b0, b1, b2, 1.0, a1, a2] for b0, b1, b2, a1, a2 in rows])

# 欠けたところ(マスク)を 0 にした、平均を引いた float の配列
def plain_samples(data):
  x = np.ma.filled(np.ma.asarray(data, dtype=float), np.nan)
  if not np.isfinite(x).any():
    return np.zeros(len(x))
  return np.nan_to_num(x - np.nanmean(x))

# 波形に表示のフィルタをかける(band が None ならそのまま)。戻り値 ... float の配列
#   rate ... サンプリング [Hz] / band ... (下限, 上限) [Hz]。上限がナイキストに近すぎるときは下げる
def filter_samples(data, rate, band):
  x = plain_samples(data)
  if band is None or len(x) < 30:
    return x
  lo, hi = band
  hi = min(hi, rate / 2 * 0.9)
  if lo >= hi:
    return x
  return signal.sosfiltfilt(to_sos(filter_sections((lo, hi), rate)), x)

# 表示のフィルタをかけた Stream の写し(band が None なら元の Stream をそのまま返す)
def filtered_stream(st, band):
  if band is None:
    return st
  out = st.copy()
  for tr in out:
    tr.data = filter_samples(tr.data, tr.stats.sampling_rate, band)
  return out

# 波形の一部を音のサンプルにする
#   data  ... 波形(表示のフィルタをかける前) / rate ... そのサンプリング [Hz]
#   i0, i1 ... 音にする範囲(サンプルの番号) / band ... 表示のフィルタ / speed ... 速さ(倍率)
#   戻り値 ... (音のサンプル(-1〜1 の float), 音のサンプリング [Hz])。音にならないときは (空の配列, SOUND_RATE)
def sound_samples(data, rate, i0, i1, band, speed):
  # フィルタは範囲より少し広くかけてから切り出す(端で揺れが立ち上がって聞こえないように)
  pad = int(rate * 5)
  a, b = max(0, i0 - pad), min(len(data), i1 + pad)
  x = filter_samples(data[a:b], rate, band)
  if len(x) >= 30:
    x = signal.sosfiltfilt(to_sos(audio_sections(rate, False)), x)
  x = x[i0 - a:i1 - a]
  if len(x) < 2:
    return np.zeros(0), SOUND_RATE
  # 速めた周波数(rate × speed)から SOUND_RATE に直す(帯域を制限した間引き・補間)
  fin = int(round(rate * speed))
  g = np.gcd(SOUND_RATE, fin)
  y = signal.resample_poly(x, SOUND_RATE // g, fin // g)
  peak = np.max(np.abs(y)) if len(y) else 0.0
  if peak > 0:
    y = y / peak * PEAK_LEVEL
  fade = min(int(FADE_SECONDS * SOUND_RATE), len(y) // 2)
  if fade > 0:
    ramp = np.linspace(0.0, 1.0, fade)
    y[:fade] *= ramp
    y[-fade:] *= ramp[::-1]
  return y, SOUND_RATE

# 周波数を shift [Hz] だけずらす(解析信号に複素の正弦波をかける。展示の speaker_test.freq_shift と同じ)
#   長さを FFT の速い長さに延ばしてから計算し、元の長さに戻す
def freq_shift(x, shift, rate):
  if shift == 0 or len(x) < 2:
    return x
  n = len(x)
  t = np.arange(n) / rate
  return np.real(signal.hilbert(x, fft.next_fast_len(n))[:n] * np.exp(2j * np.pi * shift * t))

# 始めと終わりを FADE_SECONDS で絞る(その場で変える)
def fade_ends(y, rate):
  fade = min(int(FADE_SECONDS * rate), len(y) // 2)
  if fade > 0:
    ramp = np.linspace(0.0, 1.0, fade)
    y[:fade] *= ramp if y.ndim == 1 else ramp[:, None]
    y[-fade:] *= ramp[::-1] if y.ndim == 1 else ramp[::-1, None]
  return y

# 波形の一部を、振動スピーカーで揺らす音のサンプルにする(展示のページと同じ作り方)
#   data, rate, i0, i1 ... sound_samples と同じ / band ... 表示のフィルタ(None なら SHAKE_BAND。もとの速さなら SHAKE_BAND_PLAIN)
#   speed ... 速さ(倍率) / add ... 速めたあとで上げる高さ [Hz] / out ... "mix"・"lr"・"vib"(SHAKE_OUTPUTS)
#   ear_gain ... 耳の音の大きさ(振動に対する倍率。mix・lr のとき)
#   振動は、速めたあとで add [Hz] 上がるように、もとの速さで add / speed [Hz] ずらしてから速める。耳の音は EAR_SHIFT 上げる
#   戻り値 ... (音のサンプル(-1〜1。lr は [n, 2] で 左・右), 音のサンプリング [Hz])。音にならないときは (空の配列, SOUND_RATE)
def shake_samples(data, rate, i0, i1, band, speed, add, out="mix", ear_gain=1.0):
  if band is None:
    band = SHAKE_BAND_PLAIN if speed == 1 else SHAKE_BAND
  pad = int(rate * 5)
  a, b = max(0, i0 - pad), min(len(data), i1 + pad)
  x = filter_samples(data[a:b], rate, band)
  if len(x) >= 30:
    x = signal.sosfiltfilt(to_sos(audio_sections(rate, False)), x)
  x = x[i0 - a:i1 - a]
  if len(x) < 2:
    return np.zeros(0), SOUND_RATE
  fin = int(round(rate * speed))
  g = np.gcd(SOUND_RATE, fin)
  def to_sound(shift):
    y = signal.resample_poly(freq_shift(x, shift / speed, rate), SOUND_RATE // g, fin // g)
    peak = np.max(np.abs(y)) if len(y) else 0.0
    return y / peak if peak > 0 else y
  vib = to_sound(add)
  if out == "vib":
    y = vib * PEAK_LEVEL
  else:
    ear = to_sound(EAR_SHIFT) * ear_gain
    n = min(len(vib), len(ear))
    if out == "lr":
      y = np.column_stack([ear[:n], vib[:n]]) * PEAK_LEVEL
    else:
      y = vib[:n] + ear[:n]
      peak = np.max(np.abs(y)) if n else 0.0
      y = y / peak * PEAK_LEVEL if peak > 0 else y
  return fade_ends(y, SOUND_RATE), SOUND_RATE

# 音のサンプルを WAV(16 bit。1 チャンネル、または [n, 2] なら 2 チャンネル(左・右))に書く
def write_wav(path, y, rate):
  y = np.asarray(y)
  pcm = np.round(np.clip(y, -1.0, 1.0) * 32767).astype("<i2")
  with wave.open(str(path), "wb") as w:
    w.setnchannels(1 if y.ndim == 1 else y.shape[1])
    w.setsampwidth(2)
    w.setframerate(int(rate))
    w.writeframes(pcm.tobytes())


# --- 鳴らす ---

# この OS で音を鳴らす方法。戻り値 ... "afplay"・"winsound"・Linux のコマンドのパス、無ければ None
def player_kind():
  if sys.platform == "darwin" and shutil.which("afplay"):
    return "afplay"
  if sys.platform.startswith("win"):
    return "winsound"
  for name in ("paplay", "aplay"):
    path = shutil.which(name)
    if path:
      return path
  return None


# WAV を鳴らし、止める(1 つの画面に 1 つ)
class SoundPlayer:
  def __init__(self):
    self.proc = None
    self.path = None

  # 音のサンプルを一時ファイルにして鳴らし始める。戻り値 ... 鳴らせたら True
  def play(self, y, rate):
    self.stop()
    kind = player_kind()
    if kind is None:
      return False
    fd, path = tempfile.mkstemp(prefix="manten_sound_", suffix=".wav")
    os.close(fd)
    write_wav(path, y, rate)
    self.path = path
    if kind == "winsound":
      import winsound
      winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    else:
      self.proc = subprocess.Popen([kind, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True

  # 止めて、一時ファイルを消す
  def stop(self):
    if self.proc is not None:
      if self.proc.poll() is None:
        self.proc.terminate()
        try:
          self.proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
          self.proc.kill()
      self.proc = None
    elif self.path is not None and sys.platform.startswith("win"):
      import winsound
      winsound.PlaySound(None, 0)   # 鳴っている音を止める
    if self.path is not None:
      try:
        os.remove(self.path)
      except OSError:
        pass   # Windows で鳴らし終わる前など。一時フォルダなので残っても OS が消す
      self.path = None
