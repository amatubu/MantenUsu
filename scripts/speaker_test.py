# speaker_test.py
# 振動スピーカー(体感用のトランスデューサー)の試験の音のページ(TODO 60)
#   iPhone などのイヤホン端子からアンプを通して振動スピーカーに流し、どの周波数から体に伝わるか、どの音量がよいかを確かめる。
#   ページ(ファイル1つ)の中で WAV を作り、audio 要素で鳴らす(iPhone の消音モードでも鳴る。Web Audio は消音モードで鳴らない)
#   ・一定の高さの音(5〜80 Hz、各 4 秒) ・ゆっくり上がっていく音(5→80 Hz、30 秒。今の周波数を表示)
#   ・とぎれとぎれの音(20 Hz を 0.5 秒ごと) ・地震・発破の上下動(2〜30 Hz。それぞれ最大か、本当の大きさの比)を 9 通りで:
#     もとの速さ/2 倍速・4 倍速・8 倍速(高さも 2・4・8 倍になる)/40 Hz の音の強さを揺れの強さの曲線で変える(iPhone の振動と同じ計算)/
#     もとの速さのまま高さを +30 Hz ずらす(解析信号で周波数をずらす。2〜15 Hz → 32〜45 Hz)/2 倍速にして +20 Hz(2〜15 Hz → 24〜50 Hz)
#   4 倍速と +30 Hz がよく感じられた。馬場の発破は 4 倍速では少し弱い(地盤のため低い揺れが多いからか)→ 2 倍速 +15 Hz を足した。+15 Hz は 4 倍速・+30 Hz より弱く感じた → +20 Hz にした
#   試した結果(2026-12-10): 20 Hz ははっきり、15 Hz はなんとなく、10 Hz はかすか。40 Hz 付近がいちばん強い。もとの速さの波形は音量最大でも感じない
#   どの音も、いちばん大きい所を音の上限の 0.7 倍(約 −3 dB)にそろえ、始めと終わりを 0.05 秒で弱める(「ボン」という音を防ぐ)。
#   波形は 2 Hz より下(ゆっくりした揺れ)を切ってある(板を大きく動かすだけで体に伝わらず、スピーカーに無理をさせるため)
#   波形は波形のページ batch_plots/quakes/locate/usu_quakes_waves.html(quake_wave_view.py)と、少し遠い地震(S-P 時間の長いもの)は
#   揺れを比べるページ batch_plots/quiz/compare.html(shake_compare.py)から読む。満点の記録だけを使う
#   有珠山の地震は S-P 0.7 秒で P波と S波を分けて感じにくかった(2026-12-10)→ 渡島地方東部 M2.9(S-P 約 7 秒)・苫小牧沖 M3.6(約 14 秒)を足した
#   花火(川南)・列車(特急・貨物。馬場)は 10 Hz より高い揺れが多いので、もとの速さで感じられるかを試す(2〜80 Hz。2026-12-10)
#   → 音としては聴き取りにくいが、振動はもとの速さでも感じられた。列車のために、もとの速さで +5 Hz・+10 Hz を足した
# 使い方: ../venv/bin/python3 scripts/speaker_test.py [-o batch_plots/quiz/speaker_test.html]
import argparse
import base64
import json
import re
from pathlib import Path

import numpy as np
from scipy.signal import hilbert, resample_poly, sosfilt

from haptic_export import PAGE, load_page, window_levels
from haptic_page import HAPTIC, haptic_curve, haptic_envelope
from quake_wave_view import PICK_BAND, decode_samples, filter_sections

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "batch_plots/quiz/speaker_test.html"
COMPARE = ROOT / "batch_plots/quiz/compare.html"     # 揺れを比べるページ(shake_compare.py)。少し遠い地震をここから読む
WAVE_RATE = 1000     # ページに入れる波形のサンプリング周波数(250 Hz から上げておく。ページでは 8000 Hz の WAV にする)
LEAD = 2.0           # P波の何秒前から切り出すか
# ページに入れる波形: (読むページ, 地震, 拠点, 表示の名前, 長さ [秒][, 設定])
#   "quake" ... 波形のページの地震の番号(P・S は読み取り)、"compare" ... 比べるページの (テーマの番号, 段の番号)(P・S は震源からの見込み)
#   設定: "start" ... P波の見込みが無い段(花火・列車)で、段の基準の時刻から何秒の所から切り出すか、
#         "band" ... 使う揺れの帯域 [Hz](省くと 2〜30 Hz。上の端はサンプリングの 0.45 倍まで)
WAVES = [("quake", 17, "Mimatsu", "有珠山の地震 M1.2(三松。S-P 0.7 秒)", 12.0),
         ("quake", 20, "Mimatsu", "発破(三松)", 12.0),
         ("quake", 20, "Bamba", "発破(馬場。発破の場所にいちばん近い)", 12.0),
         ("compare", (8, 0), "Mimatsu", "渡島地方東部 M2.9(58 km。三松。S-P 約 7 秒)", 20.0),
         ("compare", (2, 1), "Mimatsu", "苫小牧沖 M3.6(100 km。三松。S-P 約 14 秒)", 30.0),
         # 花火・列車は 10 Hz より高い揺れが多い(花火の北大は半分ほどが 20 Hz より上)ので、もとの速さで感じられるかを試す(2〜80 Hz)
         ("compare", (5, 0), "Hokudai", "花火 1 発(川南。音が空気を伝わって届く)", 12.0, {"start": -2.0, "band": (2.0, 80.0)}),
         ("compare", (3, 0), "Bamba", "列車 特急(馬場)", 30.0, {"start": -15.0, "band": (2.0, 80.0)}),
         ("compare", (3, 4), "Bamba", "列車 貨物(馬場)", 40.0, {"start": -10.0, "band": (2.0, 80.0)})]
TONES = [5, 8, 10, 15, 20, 30, 45, 60, 80]
CARRIER = 40         # 強さの曲線で鳴らす音の高さ [Hz](BST-2 でいちばん強く感じた高さ)
# 高さをずらす鳴らし方: (速さの倍率, 鳴らすときに上がる幅 [Hz])。速めると高さも倍になるので、もとの波形では 上がる幅 ÷ 倍率 だけずらしておく
#   (1, 5)・(1, 10) ... もとの速さで少しだけ上げる(列車は 10〜20 Hz が中心なので、20 Hz より上に寄せる)、(1, 30) ... もとの速さで 5 Hz → 35 Hz、(2, 20) ... 2 倍速で 5 Hz → 30 Hz・10 Hz → 40 Hz(低い揺れの多い馬場の発破も上げつつ、時間は 1/2)
SHIFTS = [(1, 5.0), (1, 10.0), (1, 30.0), (2, 20.0)]


# ページと同じフィルタ(2〜30 Hz、往復。カウントの整数に丸める)。rate は波形のサンプリング周波数、band は帯域(上の端は 0.45 倍まで)
def filtered(values, rate, band=PICK_BAND):
  band = (band[0], min(band[1], 0.45 * rate))
  sos = np.array([[b0, b1, b2, 1.0, a1, a2] for b0, b1, b2, a1, a2 in filter_sections(band, rate)])
  x = np.asarray(values, dtype=float)
  return np.round(sosfilt(sos, sosfilt(sos, x)[::-1])[::-1])

# 1 つの段を切り出す。v ... フィルタをかけた上下動 [nm/s](rate、最初の点は P波から t0 秒)、s ... P波から S波までの秒
#   P波の無い段(花火・列車)は、切り出しの LEAD 秒後を 0 秒にして渡し、p_mark=False で P の線を引かない
#   戻り値 ... {"x": P波の LEAD 秒前から length 秒の WAVE_RATE の波形, "marks": 区間の先頭からの P・S の秒,
#              "level": 強さの曲線の関数(ref ... 強さ 1 にする揺れの大きさ。省くと区間の中のいちばん強い所), "envPeak": 揺れの大きさの最大}
#   強さの曲線は iPhone の振動と同じ計算(haptic_page.haptic_curve)だが、上下動だけで求める(鳴らすのが上下動のため)。
#   雑音は P波の 1 秒前までで見る(発生の時刻の代わりに P波を 0 秒にして渡す)
def cut_segment(v, rate, t0, s, length, hp=HAPTIC, p_mark=True):
  start = -LEAD
  i0 = int(round((start - t0) * rate))
  x = resample_poly(v[i0:i0 + int(round(length * rate))], WAVE_RATE, rate)
  traces = [(v, 1.0)]
  def level(ref=None):
    levels = haptic_curve(traces, len(v), t0, rate, hp, ref=ref)
    times, vals = window_levels(levels, t0, start, length, rate, hp["frame"])
    if ref is None and vals.max() > 0:     # 段ごとなら、区間の中のいちばん強い所を 1 に(区間の外がいちばん大きいことがある)
      vals = vals / vals.max()
    return {"t0": round(float(times[0]), 4), "dt": hp["frame"] / rate, "v": [round(float(a), 3) for a in vals]}
  marks = {"P": LEAD, "S": s + LEAD if s is not None else None} if p_mark else {}
  return {"x": x, "marks": marks, "level": level,
          "envPeak": float(haptic_envelope(traces, len(v), rate, hp).max())}

# 波形のページの地震 no の拠点(P・S は読み取り)。戻り値 ... (時刻の文字列, cut_segment の結果)
def quake_segment(meta, blocks, no, station, length, opts=None):
  ev = next(e for e in meta["events"] if e["no"] == no)
  item = json.loads(blocks[str(no)])[station]["U"]
  pick = ev["picks"][station]
  v = filtered(decode_samples(item["d"]), meta["rate"]) * item["s"]
  s = pick["s"] - pick["p"] if pick.get("s") is not None else None
  return ev["time"][:19], cut_segment(v, meta["rate"], ev["t0"] - pick["p"], s, length, meta.get("haptic", HAPTIC))

# 比べるページを読む。戻り値 ... (設定, {"<テーマ>_<段>": 波形の JSON の文字列})
def load_compare(path):
  text = Path(path).read_text(encoding="utf-8")
  meta = json.loads(re.search(r'id="meta"[^>]*>(.*?)</script>', text, re.S).group(1))
  return meta, dict(re.findall(r'<script type="application/json" id="w(\d+_\d+)">(.*?)</script>', text, re.S))

# 比べるページのテーマ no の段 k の拠点(P・S は震源からの見込み。記録の無い所は 0)。opts は WAVES の設定
def compare_segment(meta, blocks, key, station, length, opts=None):
  opts = opts or {}
  no, k = key
  th = next(t for t in meta["themes"] if t["no"] == no)
  row = th["rows"][k]
  item = json.loads(blocks[f"{no}_{k}"])[station]["U"]
  raw = decode_samples(item["d"]).astype(float)
  for g0, g1 in item.get("g", []):
    raw[g0:g1] = 0.0
  v = filtered(raw, th["rate"], opts.get("band", PICK_BAND)) * item["s"]
  hp = meta.get("haptic", HAPTIC)
  if "start" in opts:
    return row["time"], cut_segment(v, th["rate"], th["t0"] - (opts["start"] + LEAD), None, length, hp, p_mark=False)
  ph = row["phases"][station]
  s = ph["s"] - ph["p"] if ph.get("s") is not None else None
  return row["time"], cut_segment(v, th["rate"], th["t0"] - ph["p"], s, length, hp)

# 波形の周波数を、時間を変えずに shift Hz だけ上げる(解析信号に exp(i2πft) を掛けた実部)
def freq_shift(x, shift, rate=WAVE_RATE):
  t = np.arange(len(x)) / rate
  return np.real(hilbert(x) * np.exp(2j * np.pi * shift * t))

# 波形を、いちばん大きい所を 32767 にした 16 ビットの整数の base64 と、そのいちばん大きい所 [nm/s] にする
def encode_wave(x):
  peak = float(np.abs(x).max())
  pcm = np.round(x / peak * 32767).astype("<i2")
  return base64.b64encode(pcm.tobytes()).decode("ascii"), peak


PAGE_HTML = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>振動スピーカーの試験</title>
<style>
:root { color-scheme: light dark; --bg: #fff; --ink: #1c2126; --muted: #68727d; --panel: #f4f5f7; --line: #dde1e5; --accent: #1565c0; --wave: #2e7d32; --cursor: #d32f2f; }
@media (prefers-color-scheme: dark) { :root { --bg: #14171a; --ink: #e8ecef; --muted: #9aa5af; --panel: #1f2428; --line: #2e353b; --accent: #6cb0f5; --wave: #66bb6a; --cursor: #ff6b6b; } }
body { margin: 0 auto; max-width: 720px; padding: 16px; background: var(--bg); color: var(--ink); font: 16px/1.6 -apple-system, "Hiragino Sans", "Noto Sans JP", sans-serif; }
h1 { font-size: 22px; margin: 0 0 8px; }
h2 { font-size: 17px; margin: 20px 0 6px; }
.note { color: var(--muted); font-size: 14px; margin: 4px 0; }
.warn { background: var(--panel); border-left: 4px solid var(--cursor); border-radius: 10px; padding: 10px 12px; font-size: 15px; }
.grid { display: flex; flex-wrap: wrap; gap: 8px; }
button { font: inherit; font-weight: 600; padding: 10px 14px; border: 1px solid var(--accent); border-radius: 10px; background: transparent; color: var(--accent); }
button[aria-pressed="true"] { background: var(--accent); color: var(--bg); }
#stop { border-color: var(--cursor); color: var(--cursor); }
#now { position: sticky; top: 0; z-index: 1; background: var(--bg); padding: 8px 0; border-bottom: 1px solid var(--line); display: flex; gap: 12px; align-items: center; }
#nowText { flex: 1; font-weight: 600; }
.wave { margin: 10px 0 16px; }
.wave canvas { width: 100%; height: 90px; display: block; background: var(--panel); border-radius: 8px; }
.seg { display: inline-flex; gap: 0; margin: 4px 0 8px; }
.seg button { border-radius: 0; padding: 6px 12px; font-size: 14px; }
.seg { flex-wrap: wrap; }
.seg button + button { border-left: 0; }
.seg button:first-child { border-radius: 8px 0 0 8px; }
.seg button:last-child { border-radius: 0 8px 8px 0; }
</style>
</head>
<body>
<h1>振動スピーカーの試験</h1>
<p>iPhone のイヤホン端子(変換アダプタ)からアンプを通して振動スピーカーに流し、どの高さの音から体に伝わるか、どの音量がよいかを確かめるページです。</p>
<p class="warn">はじめはアンプの音量のつまみを絞っておき、鳴らしながら少しずつ上げてください。iPhone の音量は大きめにしておき、強さはアンプで合わせます。Bluetooth は音が遅れるので、有線でつないでください。</p>
<div id="now"><span id="nowText">止まっています</span><button id="stop" type="button">■ 止める</button></div>

<h2>1. 一定の高さの音(4 秒ずつ)</h2>
<p class="note">低い音から順に鳴らし、手で感じられるいちばん低い高さを探します。振動スピーカー BST-2 が出せるのはおよそ 10〜80 Hz で、板に付けないときは 45 Hz 付近がいちばん強く揺れます。どの音も同じ大きさの信号です。</p>
<div class="grid" id="tones"></div>

<h2>2. ゆっくり上がっていく音(5 → 80 Hz、30 秒)</h2>
<p class="note">揺れを感じ始めた高さ、いちばん強い高さ、板やまわりがビリビリ鳴る高さを、上の表示で読み取ります。</p>
<div class="grid"><button type="button" id="sweep">▶ 5 → 80 Hz</button></div>

<h2>3. とぎれとぎれの音(20 Hz、0.5 秒ごと、10 秒)</h2>
<p class="note">揺れの始まりと終わりが、どのくらいはっきり伝わるかを確かめます(地震の P波・S波の始まりを感じられるか)。</p>
<div class="grid"><button type="button" id="pulse">▶ 20 Hz をとぎれとぎれに</button></div>

<h2>4. 地震・発破・花火・列車の揺れ(上下動)</h2>
<p class="note">満点地震計で記録した揺れ(P波の 2 秒前から 12〜40 秒分)を、9 通りの鳴らし方で流します。有珠山の地震は S-P 時間(P波から S波まで)が 0.7 秒と短いので、P波と S波を分けて感じるには、少し遠い地震(渡島地方東部・苫小牧沖)を使います。少し遠い地震の P・S の線は、震源からの見込みです。花火と列車は 2〜80 Hz(ほかは 2〜30 Hz)の揺れで、高い揺れが多いので「もとの速さ」でも感じられるかを試します。</p>
<ul class="note">
<li><b>もとの速さ</b>: 速度の波形をそのまま。揺れのほとんどが 15 Hz より下なので、振動スピーカーではほとんど感じられません(試した結果)</li>
<li><b>2 倍速・4 倍速・8 倍速</b>: 速めて流すと、揺れの高さも 2・4・8 倍になります。4 倍速と 8 倍速では、感じやすい 20〜80 Hz に入ります(2 倍速はほとんどが 15 Hz より下に残る)。高さの比はもとのまま残るので、地震と発破の高さの違いがいちばんよく残ります。波形の形は残りますが、時間は 1/2・1/4・1/8 に縮みます</li>
<li><b>40 Hz の強さ</b>: いちばん感じやすい 40 Hz の音を、揺れの強さの曲線(iPhone の振動と同じ計算)で強めたり弱めたりします。もとの速さのまま、揺れの始まりと強弱が伝わります。揺れの高さの違いは伝わりません</li>
<li><b>高さ +5 Hz・+10 Hz</b>: もとの速さのまま、高さを少しだけ上げます。列車(10〜20 Hz が中心)を、感じやすい 20 Hz より上に寄せます</li>
<li><b>高さ +30 Hz</b>: もとの速さのまま、揺れの高さだけを 30 Hz 上げます(5 Hz の揺れは 35 Hz、10 Hz は 40 Hz)。地震と発破の高さの違いも少し残ります</li>
<li><b>2 倍速 +20 Hz</b>: 2 倍速にして、さらに高さを 20 Hz 上げます(5 Hz の揺れは 30 Hz、10 Hz は 40 Hz)。時間は 1/2。高さの違いは 4 倍速と +30 Hz の間くらい残ります</li>
</ul>
<div>鳴らし方: <span class="seg" id="modes"></span></div>
<div>大きさ: <span class="seg"><button type="button" data-scale="each" aria-pressed="true">それぞれ最大</button><button type="button" data-scale="real" aria-pressed="false">本当の大きさの比</button></span></div>
<div id="waves"></div>
<p class="note">「本当の大きさの比」は、いちばん大きい揺れを最大にし、ほかはその比で小さく鳴らします。波形は満点地震計の記録です。</p>

<script>
"use strict";
const DATA = __DATA__;
const RATE = 8000, AMP = 0.7, FADE = 0.05;
const $ = id => document.getElementById(id);
const audio = new Audio();
let current = null, raf = 0, scale = "each", mode = "x1";
const MODES = [["x1", "もとの速さ"], ["x2", "2 倍速"], ["x4", "4 倍速"], ["x8", "8 倍速"], ["am", `${DATA.carrier} Hz の強さ`],
  ...DATA.shifts.map(([speed, add], i) => [`s${i}`, speed > 1 ? `${speed} 倍速 +${add} Hz` : `高さ +${add} Hz`])];
const shiftOf = m => m[0] === "s" ? Number(m.slice(1)) : -1;
const speedOf = m => m[0] === "x" ? Number(m.slice(1)) : shiftOf(m) >= 0 ? DATA.shifts[shiftOf(m)][0] : 1;

// 値(-1〜1)の並びを、始めと終わりを弱めた 16 ビットの WAV にする
function wavBlob(x) {
  const n = x.length, buf = new ArrayBuffer(44 + n * 2), dv = new DataView(buf), f = Math.round(FADE * RATE);
  const str = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
  str(0, "RIFF"); dv.setUint32(4, 36 + n * 2, true); str(8, "WAVEfmt "); dv.setUint32(16, 16, true);
  dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, RATE, true); dv.setUint32(28, RATE * 2, true);
  dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); str(36, "data"); dv.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) {
    const g = Math.min(1, i / f, (n - 1 - i) / f);
    dv.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, x[i] * g)) * 32767), true);
  }
  return new Blob([buf], { type: "audio/wav" });
}
function tone(freq, sec) {
  const x = new Float32Array(Math.round(sec * RATE));
  for (let i = 0; i < x.length; i++) x[i] = AMP * Math.sin(2 * Math.PI * freq * i / RATE);
  return x;
}
// 周波数が f0 から f1 へ、一定の割合で(対数で)上がっていく音
const SWEEP = { f0: 5, f1: 80, sec: 30 };
function sweep() {
  const { f0, f1, sec } = SWEEP, k = Math.log(f1 / f0), x = new Float32Array(Math.round(sec * RATE));
  for (let i = 0; i < x.length; i++) { const t = i / RATE; x[i] = AMP * Math.sin(2 * Math.PI * f0 * sec / k * (Math.exp(t * k / sec) - 1)); }
  return x;
}
function pulses() {
  const x = tone(20, 10);
  for (let i = 0; i < x.length; i++) if (Math.floor(i / RATE / 0.5) % 2 === 1) x[i] = 0;
  return x;
}
// ページに入れた波形(WAVE_RATE、いちばん大きい所が 32767)を、RATE の -AMP〜AMP にする(帯域を制限した補間)。speed 倍の速さで読む
// 補間は、帯域を制限した補間(窓をかけた sinc、前後 8 点)。直線でつなぐと、1000 Hz の前後に元に無い音ができて、
// もとの速さの花火のように揺れそのものが耳に聞こえにくい音では、それが高い雑音として聞こえた(2026-12-10)
function waveSamples(pcm, gain, speed) {
  const bytes = Uint8Array.from(atob(pcm), c => c.charCodeAt(0)), src = new Int16Array(bytes.buffer), m = src.length, HALF = 8;
  const r = DATA.waveRate / RATE * speed, n = Math.floor((m - 1) / r), x = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const p = i * r, k = Math.floor(p);
    let sum = 0;
    for (let j = k - HALF + 1; j <= k + HALF; j++) {
      if (j < 0 || j >= m) continue;
      const d = p - j, win = 0.5 + 0.5 * Math.cos(Math.PI * d / HALF);
      sum += src[j] * (d === 0 ? 1 : Math.sin(Math.PI * d) / (Math.PI * d)) * win;
    }
    x[i] = AMP * gain * sum / 32767;
  }
  return x;
}
// CARRIER Hz の音を、強さの曲線(lv.t0 秒から lv.dt 秒ごとの 0〜1)で強めたり弱めたりする
function amSamples(lv, length) {
  const n = Math.round(length * RATE), x = new Float32Array(n), v = lv.v;
  for (let i = 0; i < n; i++) {
    const t = i / RATE, p = (t - lv.t0) / lv.dt, j = Math.floor(p);
    const a = j < 0 ? v[0] : j >= v.length - 1 ? v[v.length - 1] : v[j] + (v[j + 1] - v[j]) * (p - j);
    x[i] = AMP * a * Math.sin(2 * Math.PI * DATA.carrier * t);
  }
  return x;
}
const maxPeak = Math.max(...DATA.waves.map(w => w.peak));
const maxShift = DATA.shifts.map((_, i) => Math.max(...DATA.waves.map(w => w.shifts[i].peak)));
function waveSound(w) {
  if (mode === "am") return amSamples(scale === "real" ? w.lvReal : w.lvEach, w.length);
  const i = shiftOf(mode);
  if (i >= 0) return waveSamples(w.shifts[i].pcm, scale === "real" ? w.shifts[i].peak / maxShift[i] : 1, speedOf(mode));
  return waveSamples(w.pcm, scale === "real" ? w.peak / maxPeak : 1, speedOf(mode));
}

function play(name, samples, onFrame) {
  stop();
  current = { name, onFrame };
  audio.src = URL.createObjectURL(wavBlob(samples));
  audio.play().catch(e => { $("nowText").textContent = "鳴らせませんでした: " + e.message; });
  const loop = () => {
    if (!current) return;
    const t = audio.currentTime;
    $("nowText").textContent = `▶ ${name}` + (onFrame ? onFrame(t) : ` ${t.toFixed(1)} 秒`);
    raf = requestAnimationFrame(loop);
  };
  loop();
}
function stop() {
  audio.pause();
  if (audio.src) URL.revokeObjectURL(audio.src);
  audio.removeAttribute("src");
  cancelAnimationFrame(raf);
  current = null;
  $("nowText").textContent = "止まっています";
  drawAll(-1);
}
audio.addEventListener("ended", stop);
$("stop").addEventListener("click", stop);

for (const f of DATA.tones) {
  const b = document.createElement("button");
  b.type = "button"; b.textContent = `${f} Hz`;
  b.addEventListener("click", () => play(`${f} Hz`, tone(f, 4)));
  $("tones").appendChild(b);
}
$("sweep").addEventListener("click", () => play("5 → 80 Hz", sweep(),
  t => `  いま ${(SWEEP.f0 * Math.pow(SWEEP.f1 / SWEEP.f0, Math.min(t, SWEEP.sec) / SWEEP.sec)).toFixed(1)} Hz(${t.toFixed(1)} 秒)`));
$("pulse").addEventListener("click", () => play("20 Hz をとぎれとぎれに", pulses()));

// 波形の図(再生中は今の位置に線)
function drawWave(k, t) {
  const w = DATA.waves[k], c = document.querySelector(`#w${k} canvas`), dpr = devicePixelRatio || 1;
  const W = c.clientWidth, H = c.clientHeight;
  c.width = W * dpr; c.height = H * dpr;
  const g = c.getContext("2d"), css = getComputedStyle(document.documentElement);
  g.scale(dpr, dpr);
  g.fillStyle = css.getPropertyValue("--wave");
  if (mode === "am") {     // 強さの曲線
    const lv = scale === "real" ? w.lvReal : w.lvEach, n = lv.v.length;
    for (let i = 0; i < n; i++) {
      const h = lv.v[i] * (H / 2 - 4);
      g.fillRect((lv.t0 + i * lv.dt) / w.length * W, H / 2 - h, Math.max(1, lv.dt / w.length * W), h * 2);
    }
  } else {
    const gain = scale === "real" ? w.peak / maxPeak : 1, n = w.env.length;
    for (let i = 0; i < n; i++) {
      const h = w.env[i] * gain * (H / 2 - 4);
      g.fillRect(i / n * W, H / 2 - h, Math.max(1, W / n), h * 2);
    }
  }
  g.fillStyle = css.getPropertyValue("--muted"); g.font = "12px sans-serif";
  for (const [key, s] of Object.entries(w.marks)) {
    if (s == null) continue;
    const x = s / w.length * W;
    g.fillRect(x, 0, 1, H); g.fillText(key, x + 3, 12);
  }
  if (t >= 0) { g.fillStyle = css.getPropertyValue("--cursor"); g.fillRect(t / w.length * W - 1, 0, 2, H); }
}
function drawAll(t, only) { DATA.waves.forEach((w, k) => drawWave(k, only === k ? t : -1)); }
DATA.waves.forEach((w, k) => {
  const d = document.createElement("div");
  d.className = "wave"; d.id = `w${k}`;
  d.innerHTML = `<div class="grid"><button type="button">▶ ${w.name}</button></div><p class="note">${w.time}・いちばん大きい所 ${(w.peak / 1000).toFixed(0)} µm/s</p><canvas></canvas>`;
  d.querySelector("button").addEventListener("click", () => {
    const speed = speedOf(mode), label = MODES.find(m => m[0] === mode)[1];
    play(`${w.name}(${label})`, waveSound(w), t => { drawAll(t * speed, k); return ` ${(t * speed).toFixed(1)} 秒`; });
  });
  $("waves").appendChild(d);
});
for (const [id, label] of MODES) {
  const b = document.createElement("button");
  b.type = "button"; b.textContent = label; b.dataset.mode = id; b.setAttribute("aria-pressed", id === mode);
  b.addEventListener("click", () => {
    mode = id;
    for (const o of document.querySelectorAll("[data-mode]")) o.setAttribute("aria-pressed", o === b);
    stop();
  });
  $("modes").appendChild(b);
}
for (const b of document.querySelectorAll("[data-scale]")) {
  b.addEventListener("click", () => {
    scale = b.dataset.scale;
    for (const o of document.querySelectorAll("[data-scale]")) o.setAttribute("aria-pressed", o === b);
    drawAll(-1);
  });
}
addEventListener("resize", () => drawAll(-1));
drawAll(-1);
</script>
</body>
</html>
"""


def build(page=PAGE, wave_list=WAVES, compare=COMPARE):
  sources = {}
  def source(kind):
    if kind not in sources:
      sources[kind] = load_page(page) if kind == "quake" else load_compare(compare)
    return sources[kind]
  cut = {"quake": quake_segment, "compare": compare_segment}
  segs = [(name, length, *cut[kind](*source(kind), key, station, length, *opts)) for kind, key, station, name, length, *opts in wave_list]
  common = max(seg["envPeak"] for *_, seg in segs)
  waves = []
  for name, length, time, seg in segs:
    x = seg["x"]
    pcm, peak = encode_wave(x)
    shifts = [dict(zip(("pcm", "peak"), encode_wave(freq_shift(x, add / speed)))) for speed, add in SHIFTS]
    frames = np.abs(x[:len(x) // 50 * 50]).reshape(-1, 50).max(axis=1) / peak   # 図のための 0.05 秒ごとの最大
    waves.append({"name": name, "time": time, "length": length, "pcm": pcm, "peak": round(peak, 1),
                  "shifts": [{"pcm": d["pcm"], "peak": round(d["peak"], 1)} for d in shifts],
                  "lvEach": seg["level"](), "lvReal": seg["level"](common),
                  "env": [round(float(v), 3) for v in frames], "marks": seg["marks"]})
  data = {"waveRate": WAVE_RATE, "tones": TONES, "carrier": CARRIER, "shifts": SHIFTS, "waves": waves}
  return PAGE_HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


def main(argv=None):
  ap = argparse.ArgumentParser(description="振動スピーカーの試験の音のページを書き出す")
  ap.add_argument("--page", default=str(PAGE), help="波形のページ(quake_wave_view.py が書いたもの)")
  ap.add_argument("--compare", default=str(COMPARE), help="揺れを比べるページ(shake_compare.py が書いたもの)")
  ap.add_argument("-o", "--out", default=str(OUT))
  args = ap.parse_args(argv)
  out = Path(args.out)
  out.parent.mkdir(parents=True, exist_ok=True)
  out.write_text(build(args.page, compare=args.compare), encoding="utf-8")
  print(f"{out} を書きました({out.stat().st_size / 1000:.0f} KB)")


if __name__ == "__main__":
  main()
