# speaker_test.py
# 振動スピーカー(体感用のトランスデューサー)の試験の音のページ(TODO 60)
#   iPhone などのイヤホン端子からアンプを通して振動スピーカーに流し、どの周波数から体に伝わるか、どの音量がよいかを確かめる。
#   ページ(ファイル1つ)の中で WAV を作り、audio 要素で鳴らす(iPhone の消音モードでも鳴る。Web Audio は消音モードで鳴らない)
#   ・一定の高さの音(5〜80 Hz、各 4 秒) ・ゆっくり上がっていく音(5→80 Hz、30 秒。今の周波数を表示)
#   ・とぎれとぎれの音(20 Hz を 0.5 秒ごと) ・もとの速さの波形(有珠山の地震・発破の上下動、2〜30 Hz。段ごとの最大か、本当の大きさの比)
#   どの音も、いちばん大きい所を音の上限の 0.7 倍(約 −3 dB)にそろえ、始めと終わりを 0.05 秒で弱める(「ボン」という音を防ぐ)。
#   波形は 2 Hz より下(ゆっくりした揺れ)を切ってある(板を大きく動かすだけで体に伝わらず、スピーカーに無理をさせるため)
#   波形は波形のページ batch_plots/quakes/locate/usu_quakes_waves.html(quake_wave_view.py)から読む。満点の記録だけを使う
# 使い方: ../venv/bin/python3 scripts/speaker_test.py [-o batch_plots/quiz/speaker_test.html]
import argparse
import base64
import json
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from haptic_export import PAGE, load_page
from quake_wave_view import browser_filtered, decode_samples

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "batch_plots/quiz/speaker_test.html"
WAVE_RATE = 1000     # ページに入れる波形のサンプリング周波数(250 Hz から上げておく。ページでは 8000 Hz の WAV にする)
LEAD, LENGTH = 2.0, 12.0
# ページに入れる波形: (地震の番号, 拠点, 表示の名前)
WAVES = [(17, "Mimatsu", "有珠山の地震 M1.2(三松)"),
         (20, "Mimatsu", "発破(三松)"),
         (20, "Bamba", "発破(馬場。発破の場所にいちばん近い)")]
TONES = [5, 8, 10, 15, 20, 30, 45, 60, 80]


# 拠点の上下動を、P波の LEAD 秒前から LENGTH 秒、ページと同じフィルタ(2〜30 Hz)で切り出し、WAVE_RATE にした速度 [nm/s]
def wave_segment(meta, blocks, no, station):
  ev = next(e for e in meta["events"] if e["no"] == no)
  item = json.loads(blocks[str(no)])[station]["U"]
  rate = meta["rate"]
  v = browser_filtered(decode_samples(item["d"])) * item["s"]
  pick = ev["picks"][station]
  start = pick["p"] - LEAD
  i0 = int(round((start - ev["t0"]) * rate))
  seg = v[i0:i0 + int(round(LENGTH * rate))]
  out = resample_poly(seg, WAVE_RATE, rate)
  marks = {"P": LEAD, "S": pick["s"] - start if pick.get("s") is not None else None}
  return ev, out, marks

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
.seg button:first-child { border-radius: 8px 0 0 8px; }
.seg button:last-child { border-radius: 0 8px 8px 0; border-left: 0; }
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

<h2>4. もとの速さの波形(上下動、2〜30 Hz)</h2>
<p class="note">満点地震計で記録した揺れを、もとの速さでそのまま流します。P波の 2 秒前から 12 秒分です。速度の波形の形のまま、板が上下に行ったり来たりします。</p>
<div>大きさ: <span class="seg"><button type="button" data-scale="each" aria-pressed="true">それぞれ最大</button><button type="button" data-scale="real" aria-pressed="false">本当の大きさの比</button></span></div>
<div id="waves"></div>
<p class="note">「本当の大きさの比」は、いちばん大きい揺れを最大にし、ほかはその比で小さく鳴らします。波形は満点地震計の記録です。</p>

<script>
"use strict";
const DATA = __DATA__;
const RATE = 8000, AMP = 0.7, FADE = 0.05;
const $ = id => document.getElementById(id);
const audio = new Audio();
let current = null, raf = 0, scale = "each";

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
// ページに入れた波形(WAVE_RATE、いちばん大きい所が 32767)を、RATE の -AMP〜AMP にする(直線でつなぐ)
function waveSamples(w, gain) {
  const bytes = Uint8Array.from(atob(w.pcm), c => c.charCodeAt(0)), src = new Int16Array(bytes.buffer);
  const n = Math.round(src.length * RATE / DATA.waveRate), x = new Float32Array(n), r = DATA.waveRate / RATE;
  for (let i = 0; i < n; i++) {
    const p = i * r, j = Math.floor(p), a = p - j, s0 = src[j] || 0, s1 = src[Math.min(j + 1, src.length - 1)] || 0;
    x[i] = AMP * gain * (s0 + (s1 - s0) * a) / 32767;
  }
  return x;
}
const maxPeak = Math.max(...DATA.waves.map(w => w.peak));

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
  const gain = scale === "real" ? w.peak / maxPeak : 1, n = w.env.length;
  g.fillStyle = css.getPropertyValue("--wave");
  for (let i = 0; i < n; i++) {
    const h = w.env[i] * gain * (H / 2 - 4);
    g.fillRect(i / n * W, H / 2 - h, Math.max(1, W / n), h * 2);
  }
  g.fillStyle = css.getPropertyValue("--muted"); g.font = "12px sans-serif";
  for (const [key, s] of Object.entries(w.marks)) {
    if (s == null) continue;
    const x = s / DATA.length * W;
    g.fillRect(x, 0, 1, H); g.fillText(key, x + 3, 12);
  }
  if (t >= 0) { g.fillStyle = css.getPropertyValue("--cursor"); g.fillRect(t / DATA.length * W - 1, 0, 2, H); }
}
function drawAll(t, only) { DATA.waves.forEach((w, k) => drawWave(k, only === k ? t : -1)); }
DATA.waves.forEach((w, k) => {
  const d = document.createElement("div");
  d.className = "wave"; d.id = `w${k}`;
  d.innerHTML = `<div class="grid"><button type="button">▶ ${w.name}</button></div><p class="note">${w.time}・いちばん大きい所 ${(w.peak / 1000).toFixed(0)} µm/s</p><canvas></canvas>`;
  d.querySelector("button").addEventListener("click", () => {
    const gain = scale === "real" ? w.peak / maxPeak : 1;
    play(w.name, waveSamples(w, gain), t => { drawAll(t, k); return ` ${t.toFixed(1)} 秒`; });
  });
  $("waves").appendChild(d);
});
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


def build(page=PAGE, wave_list=WAVES):
  meta, blocks = load_page(page)
  waves = []
  for no, station, name in wave_list:
    ev, x, marks = wave_segment(meta, blocks, no, station)
    pcm, peak = encode_wave(x)
    frames = np.abs(x[:len(x) // 50 * 50]).reshape(-1, 50).max(axis=1) / peak   # 図のための 0.05 秒ごとの最大
    waves.append({"name": name, "time": ev["time"][:19], "pcm": pcm, "peak": round(peak, 1),
                  "env": [round(float(v), 3) for v in frames], "marks": marks})
  data = {"waveRate": WAVE_RATE, "length": LENGTH, "tones": TONES, "waves": waves}
  return PAGE_HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


def main(argv=None):
  ap = argparse.ArgumentParser(description="振動スピーカーの試験の音のページを書き出す")
  ap.add_argument("--page", default=str(PAGE), help="波形のページ(quake_wave_view.py が書いたもの)")
  ap.add_argument("-o", "--out", default=str(OUT))
  args = ap.parse_args(argv)
  out = Path(args.out)
  out.parent.mkdir(parents=True, exist_ok=True)
  out.write_text(build(args.page), encoding="utf-8")
  print(f"{out} を書きました({out.stat().st_size / 1000:.0f} KB)")


if __name__ == "__main__":
  main()
