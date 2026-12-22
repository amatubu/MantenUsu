# phone_records.py
# iPhone の iSeismometer で記録した揺れを、満点地震計の波形と並べて見るために読み込む(TODO 63)
#   記録の形(1 時間ごとに .bin と .json の組):
#     .bin  ... 1 サンプル 20 バイト(開始からのマイクロ秒 UInt64、ax・ay・az の Float32 [g]。重力を含む)。1 秒に約 100 回
#     .json ... startDate(UTC、秒まで)、endDate など。送信を止めて再開すると同じファイルに続き、止めていた間は時刻が飛ぶ
#   さがす場所:
#     1. Mac の iSeismometer が iPhone から受け取った記録(RECORDINGS)
#     2. プロジェクトの experiment フォルダの中(iPhone から書き出した記録。下のフォルダもさがす)
#     3. 設定ファイル(settings.json)の "iphone_recordings_dirs" に書いたフォルダ(いくつでも)
#     同じ時刻の記録が何か所かにあるときは、先にさがした場所のものを使う
#   置き方(2026-11-30〜): 床に、カメラ側が西、画面が上 → X = 北、Y = 西(東 = −Y)、Z = 上
#   満点(速度)とそろえるため、加速度を 0.1 Hz の高域通過のあとで積分して速度にし、満点の SAC と同じ nm/s で返す
#   時刻は UTC で入っているので、満点の SAC と同じ日本時間に直す。Mac が受け取った記録は iPhone の時計で数えるため
#   1 日に約 1 秒進むので、.json の endDate とのずれから直す。それでも満点より 1〜3 秒遅れることがある
#   (12/11 浦河沖・12/18 北海道東方沖で確かめた)ので、画面で秒をずらせるようにしている
#   満点の記録が無い期間は、iPhone の記録だけで波形表示の画面を開ける(load_period。メイン画面の「実行」でたずねる)
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from obspy import Stream, Trace, UTCDateTime
from scipy import signal

import app_paths
from log_common import log_message

STATION = "iPhone"
TITLE = "iPhone(加速度を積分した速度)"
G = 9.80665
JST = timedelta(hours=9)
RECORDINGS = Path.home() / "Library/Containers/com.objectgraph.iSeismometer/Data/Library/Application Support/iSeismometer/Recordings"
SETTINGS_KEY = "iphone_recordings_dirs"
# 速度にするときの高域通過 [Hz]。これより遅い揺れは雑音(傾き・温度)が大きい
HIGHPASS_HZ = 0.1
# フィルタの端の乱れを避けるため、前後に余分に読む秒数
PAD_SECONDS = 120
# この間隔より空いたら、記録が切れているとみなす [秒]
GAP_SECONDS = 0.05
# これより短いつながりは使わない [秒]
MIN_SEGMENT_SECONDS = 20
# 送信が切れたファイルは endDate がつなぎ直した時刻になるので、ずれがこれを超えたら直さない [秒]
MAX_DRIFT_SECONDS = 60
# iPhone の記録だけで見るときのサンプリング間隔 [秒](満点と同じ 100 Hz)
PERIOD_DELTA = 0.01

_index = {"key": None, "files": []}


def _iso(text):
  return datetime.fromisoformat(text.replace("Z", "+00:00"))


# さがすフォルダ(先のものを優先)
def search_dirs():
  dirs = [RECORDINGS]
  experiment = app_paths.PROJECT_DIR / "experiment"
  if experiment.is_dir():
    dirs += sorted({p.parent for p in experiment.rglob("*.bin")})
  dirs += [Path(d).expanduser() for d in app_paths.load_settings().get(SETTINGS_KEY, [])]
  return [d for d in dict.fromkeys(dirs) if d.is_dir()]


# 記録が1つでもあるか(画面に「iPhone」の欄を出すかどうか)
def available():
  return any(any(d.glob("*.bin")) for d in search_dirs())


# 記録の一覧: (優先の順番, 開始(UTC), 終わり(UTC。書き足し中は今), .bin のパス)。フォルダの中身が変わったら作り直す
def _files():
  dirs = search_dirs()
  bins = [(rank, p) for rank, d in enumerate(dirs) for p in sorted(d.glob("*.bin"))]
  key = tuple((str(p), p.stat().st_size) for _rank, p in bins)
  if key == _index["key"]:
    return _index["files"]
  files, seen = [], set()
  for rank, p in bins:
    if p.name in seen:
      continue   # 同じファイルの写し
    try:
      meta = json.loads(p.with_suffix(".json").read_text())
      start = _iso(meta["startDate"])
    except (OSError, ValueError, KeyError):
      continue
    seen.add(p.name)
    end = _iso(meta["endDate"]) if "endDate" in meta else datetime.now(timezone.utc)
    # 送信が切れたファイルは endDate がずっと後になるので、長さはサンプル数からも見積もる(長いほうを使う)
    end = max(end, start + timedelta(seconds=p.stat().st_size / 20 / 100))
    files.append((rank, start, end, p))
  _index["key"], _index["files"] = key, files
  return files


# ファイルの終わりで、サンプルの時刻(開始+経過秒)が本当の時刻より何秒進んでいるか。求められなければ None
def _end_drift(binp):
  meta = json.loads(binp.with_suffix(".json").read_text())
  if "endDate" not in meta:
    return None
  raw = binp.read_bytes()
  n = len(raw) // 20
  if n == 0:
    return None
  t_last = np.frombuffer(raw[(n - 1) * 20:(n - 1) * 20 + 8], dtype="<u8")[0] / 1e6
  drift = t_last - (_iso(meta["endDate"]) - _iso(meta["startDate"])).total_seconds()
  return drift if abs(drift) <= MAX_DRIFT_SECONDS else None


# 1 つのファイルを読む。戻り値: (開始(UTC), 経過秒, 加速度 [n, 3](g))。時刻のずれは直してある
#   ずれは、前のファイルの終わりと、このファイルの終わりのずれの間を直線で結んで直す
#   (前のファイルとつながっていなければ、記録を始めたときはずれなし)
def _load(binp):
  meta = json.loads(binp.with_suffix(".json").read_text())
  nch = len(meta["channels"])
  dt = np.dtype([("t", "<u8")] + [(f"c{i}", "<f4") for i in range(nch)])
  raw = binp.read_bytes()
  raw = raw[:len(raw) // dt.itemsize * dt.itemsize]   # 書きかけの 1 サンプルは捨てる
  d = np.frombuffer(raw, dtype=dt)
  start = _iso(meta["startDate"])
  acc = np.vstack([d[f"c{i}"] for i in range(nch)]).T.astype(float)
  t = d["t"] / 1e6
  if len(t):
    prev = sorted(p for p in binp.parent.glob("*.bin") if p.name < binp.name)
    d0 = None
    if prev:
      prev_start = _iso(json.loads(prev[-1].with_suffix(".json").read_text())["startDate"])
      if abs((start - prev_start).total_seconds() - 3600) <= 5:
        d0 = _end_drift(prev[-1])
    d0 = 0.0 if d0 is None else d0
    d1 = _end_drift(binp)
    d1 = d0 if d1 is None else d1
    t = t - (d0 + (d1 - d0) * t / max(t[-1], 1))
  return start, t, acc


# 指定した時間の iPhone の揺れを、満点の SAC と同じ形(日本時間・nm/s・等間隔)の Stream にする
#   start      ... 始まり(日本時間の UTCDateTime。満点の SAC と同じ)
#   npts, delta ... サンプル数・間隔(満点の波形に合わせる)
#   shift      ... iPhone の時刻を何秒早めるか(iPhone が遅れているときは正の値)
#   戻り値 ... 上下(U)・南北(N)・東西(E)の 3 本。記録が無い所は 0。記録が無ければ None
def load(start, npts, delta, shift=0.0):
  fs = 1.0 / delta
  t0 = float(start.timestamp)   # 日本時間の時刻を、UTC の秒として数えたもの
  t1 = t0 + npts * delta
  # 日本時間 → UTC に直して、重なるファイルを選ぶ(ずらす分と前後の余分も含める)
  lo = datetime.fromtimestamp(t0 - PAD_SECONDS + shift, timezone.utc) - JST
  hi = datetime.fromtimestamp(t1 + PAD_SECONDS + shift, timezone.utc) - JST
  files = [f for f in _files() if f[1] < hi and f[2] > lo]
  if not files:
    return None

  out = np.zeros((npts, 3))
  filled = np.zeros(npts, dtype=bool)
  for _rank, f_start, _f_end, path in sorted(files, key=lambda f: (f[0], f[1])):
    try:
      start_utc, t, acc = _load(path)
    except (OSError, ValueError, KeyError) as e:
      log_message(f"  - iPhone の記録を読めませんでした: {path.name} ({e})")
      continue
    # 日本時間の秒にし、ずらす
    tt = (start_utc + JST).replace(tzinfo=timezone.utc).timestamp() + t - shift
    keep = (tt >= t0 - PAD_SECONDS) & (tt <= t1 + PAD_SECONDS)
    tt, acc = tt[keep], acc[keep] * G
    if len(tt) == 0:
      continue
    # 向きをそろえる: U = Z、N = X、E = −Y
    enu = np.column_stack([acc[:, 2], acc[:, 0], -acc[:, 1]])
    # 記録が切れている所(時刻が飛ぶ・戻る)で分け、つながった区間ごとに速度にする
    cuts = np.where((np.diff(tt) > GAP_SECONDS) | (np.diff(tt) <= 0))[0] + 1
    for seg in np.split(np.arange(len(tt)), cuts):
      if len(seg) < 2 or tt[seg[-1]] - tt[seg[0]] < MIN_SEGMENT_SECONDS:
        continue
      # 満点と同じ時刻の格子(t0 + k·delta)に直線で補間する
      k_first = int(np.ceil((tt[seg[0]] - t0) * fs))
      k_last = int(np.floor((tt[seg[-1]] - t0) * fs))
      if k_last - k_first < MIN_SEGMENT_SECONDS * fs:
        continue
      grid = t0 + np.arange(k_first, k_last + 1) / fs
      vel = np.column_stack([_to_velocity(np.interp(grid, tt[seg], enu[seg, c]), fs) for c in range(3)])
      # 画面の範囲に入る所だけ、まだ埋まっていない所に入れる(先にさがした場所の記録を優先)
      a, b = max(k_first, 0), min(k_last + 1, npts)
      if a >= b:
        continue
      empty = ~filled[a:b]
      out[a:b][empty] = vel[a - k_first:b - k_first][empty]
      filled[a:b] |= empty
  if not filled.any():
    return None
  missing = 1 - filled.mean()
  if missing > 0.001:
    log_message(f"  - iPhone の記録が無い所が {missing * 100:.0f}% あります(0 にしています)")

  st = Stream()
  for c, comp in enumerate("UNE"):
    tr = Trace(data=out[:, c] * 1e9)   # m/s → nm/s(満点の SAC と同じ)
    tr.stats.network = "PH"
    tr.stats.station = STATION
    tr.stats.channel = comp
    tr.stats.starttime = start
    tr.stats.delta = delta
    st.append(tr)
  return st


# 満点の記録が無いときに、iPhone の記録だけで見るための Stream(load と同じ形。100 Hz にそろえる)
#   start_dt, end_dt ... 開始・終了の分(日本時間の datetime。終了の分も含む。メイン画面の「実行」と同じ)
#   戻り値 ... 3 本の Stream。その期間に記録が無ければ None
def load_period(start_dt, end_dt, delta=PERIOD_DELTA):
  start = UTCDateTime(start_dt)
  npts = int(round((end_dt - start_dt).total_seconds() / delta + 60 / delta))
  return load(start, npts, delta)


# 加速度 [m/s²] → 速度 [m/s]。重力と傾きの分を除き、0.1 Hz の高域通過のあと積分し、もう一度高域通過する
def _to_velocity(a, fs):
  a = signal.detrend(a)
  taper = signal.windows.tukey(len(a), alpha=min(1.0, 2 * 10 * fs / len(a)))   # 両端 10 秒をなめらかに
  sos = signal.butter(2, HIGHPASS_HZ, btype="highpass", fs=fs, output="sos")
  v = np.cumsum(signal.sosfiltfilt(sos, a * taper)) / fs
  return signal.sosfiltfilt(sos, v)
