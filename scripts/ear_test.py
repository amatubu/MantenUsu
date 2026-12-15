# ear_test.py
# 耳で聴く音の試験のページ(イベント用の展示の案。TODO 60 の続き)
#   展示では、アンプの右を振動スピーカー、左を小さなスピーカーにして、揺れと音を同時に出したい。
#   耳で聴く音を 20〜40 倍速にすると、振動(もとの速さ〜4 倍速)と長さが合わないので、耳の音も振動と同じ速さにし、
#   高さだけを +100・+200・+400 Hz ずらして聞こえるようにする(時間は振動とぴったり合う)。どのくらいずらすと自然に聞こえるかを試す。
#   比べるために、速めて聴く音(地震は 40 倍速など。長さは合わない)も鳴らせる。
#   出し方: 耳だけ(左右とも耳の音。iPhone のスピーカーで試す)/左が耳・右が振動(アンプの右に振動スピーカー、左に小さなスピーカー)/
#   振動だけ(左右とも振動の音)/振動と耳を混ぜる(左右とも同じ。振動スピーカー 1 つで、揺れを感じながら、振動スピーカーを付けた
#   机や板から出る耳の音も聴く)。アンプ(NS-01G Pro)の音量は左右いっしょなので、耳の音の大きさはページで合わせる
#   波形は振動スピーカーの試験のページ(speaker_test.py)と同じ所から同じように切り出す(満点の記録だけ)
#   振動の鳴らし方は、試験で決めたもの(地震・発破は 4 倍速、遠くの地震は 2 倍速 +20 Hz、列車はもとの速さ +10 Hz、花火はもとの速さ)
# 使い方: ../venv/bin/python3 scripts/ear_test.py [-o batch_plots/quiz/ear_test.html]
import argparse
import json
from pathlib import Path

import numpy as np

import speaker_test as sp
from haptic_export import PAGE, load_page

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "batch_plots/quiz/ear_test.html"
# (speaker_test.WAVES の番号, 振動の (速さ, 上げる幅 [Hz]), 速めて聴くときの速さ[, 切り出しを変えるとき {"start": 秒, "length": 秒}])
#   特急は揺れ始めまでを短く(約 9 秒 → 約 3 秒)、花火は始めの静かな所を長く(2 秒前から → 4 秒前から)
EAR_WAVES = [(0, (4, 0.0), 20), (1, (4, 0.0), 20), (4, (2, 20.0), 40),
             (6, (1, 10.0), 10, {"start": -8.5, "length": 24.0}), (7, (1, 10.0), 10), (5, (1, 0.0), 4, {"start": -4.0, "length": 14.0})]
EAR_SHIFTS = [0, 100, 200, 400]     # 耳の音の、振動と同じ速さにしたあとで上げる幅 [Hz](0 はそのまま)


def build(page=PAGE, compare=sp.COMPARE):
  sources = {}
  def source(kind):
    if kind not in sources:
      sources[kind] = load_page(page) if kind == "quake" else sp.load_compare(compare)
    return sources[kind]
  cut = {"quake": sp.quake_segment, "compare": sp.compare_segment}
  waves = []
  for idx, (vspeed, vadd), ref, *change in EAR_WAVES:
    kind, key, station, name, length, *opts = sp.WAVES[idx]
    if change:
      opts = [dict(opts[0] if opts else {}, **{k: v for k, v in change[0].items() if k != "length"})]
      length = change[0].get("length", length)
    time, seg = cut[kind](*source(kind), key, station, length, *opts)
    x = seg["x"]
    enc = lambda shift: sp.encode_wave(sp.freq_shift(x, shift / vspeed) if shift else x)[0]
    frames = np.abs(x[:len(x) // 50 * 50]).reshape(-1, 50).max(axis=1)
    waves.append({"name": name, "time": time, "length": length, "vib": {"speed": vspeed, "add": vadd, "pcm": enc(vadd)},
                  "ear": [enc(s) for s in EAR_SHIFTS], "ref": ref,
                  "env": [round(float(v), 3) for v in frames / frames.max()], "marks": seg["marks"]})
  data = {"waveRate": sp.WAVE_RATE, "shifts": EAR_SHIFTS, "waves": waves}
  return PAGE_HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


PAGE_HTML = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>耳で聴く音の試験</title>
<style>
body { font-family: -apple-system, "Hiragino Sans", sans-serif; margin: 0 auto; max-width: 820px; padding: 12px 16px 40px; color: #222; }
h1 { font-size: 20px; margin: 8px 0; } h2 { font-size: 16px; margin: 18px 0 6px; }
.note { font-size: 14px; line-height: 1.6; color: #444; }
.seg { display: flex; flex-wrap: wrap; gap: 6px; }
button { font-size: 15px; padding: 10px 12px; border-radius: 10px; border: 1px solid #aaa; background: #fff; }
button[aria-pressed="true"] { background: #1d6fd6; color: #fff; border-color: #1d6fd6; }
.wave { display: block; width: 100%; text-align: left; margin: 8px 0 2px; }
.sub { font-size: 12px; color: #666; margin: 0 0 4px; }
canvas { width: 100%; height: 70px; background: #f4f4f2; border-radius: 8px; display: block; }
#status { position: sticky; top: 0; background: #fff; padding: 6px 0; font-size: 14px; display: flex; gap: 10px; align-items: center; z-index: 1; }
</style>
</head>
<body>
<h1>耳で聴く音の試験</h1>
<p class="note">展示で、アンプの右に振動スピーカー、左に小さなスピーカーをつなぎ、揺れと音を同時に出すための試験です。耳の音を速めると振動と長さが合わないので、振動と同じ速さのまま高さだけを上げて、聞こえるようにします。どのくらい上げると自然に聞こえるかを比べてください。「速めて(参考)」は、これまでの聴き方です(長さは振動と合いません)。</p>
<div id="status"><span id="msg">止まっています</span><button id="stop" type="button">■ 止める</button></div>
<h2>耳の音</h2>
<div class="seg" id="earSeg"></div>
<h2>出し方</h2>
<div class="seg" id="outSeg"></div>
<p class="note" id="outNote"></p>
<h2>耳の音の大きさ(左右に分ける・混ぜるとき)</h2>
<div class="seg" id="gainSeg"></div>
<p class="note">アンプの音量のつまみは左右いっしょに動くので、振動に合わせてつまみを決め、耳の音の大きさはここで合わせます。</p>
<h2>揺れ</h2>
<div id="list"></div>
<script>
const DATA = __DATA__;
const RATE = 16000, AMP = 0.7, HALF = 8;
const OUTS = [["ear", "耳だけ(左右とも)"], ["lr", "左: 耳 / 右: 振動"], ["mix", "振動と耳を混ぜる"], ["vib", "振動だけ(左右とも)"]];
const OUT_NOTES = { ear: "iPhone のスピーカーやイヤホンで、耳の音だけを聴きます。",
  lr: "アンプの右に振動スピーカー、左に小さなスピーカーをつないで、揺れと音を同時に出します。",
  mix: "振動と耳の音を混ぜて、左右とも同じ音にします。振動スピーカー 1 つで、揺れを感じながら、振動スピーカーを付けた机や板から出る耳の音も聴きます。",
  vib: "振動スピーカーの音だけです(左右とも同じ)。" };
let ear = 1, out = "mix", earGain = 1, cur = null;
const el = new Audio(); let url = "", raf = 0;

function decode(pcm) { const b = Uint8Array.from(atob(pcm), c => c.charCodeAt(0)); return new Int16Array(b.buffer); }
// 帯域を制限した補間(窓をかけた sinc)で、speed 倍の速さの RATE の波形にする(いちばん大きい所を 1 に)
function resample(src, speed) {
  const m = src.length, r = DATA.waveRate / RATE * speed, n = Math.floor((m - 1) / r), x = new Float32Array(n);
  let pk = 0;
  for (let i = 0; i < n; i++) {
    const p = i * r, k = Math.floor(p); let s = 0;
    for (let j = k - HALF + 1; j <= k + HALF; j++) {
      if (j < 0 || j >= m) continue;
      const d = p - j; s += src[j] * (d === 0 ? 1 : Math.sin(Math.PI * d) / (Math.PI * d)) * (0.5 + 0.5 * Math.cos(Math.PI * d / HALF));
    }
    x[i] = s; pk = Math.max(pk, Math.abs(s));
  }
  if (pk > 0) for (let i = 0; i < n; i++) x[i] /= pk;
  return x;
}
function stereoWav(L, R) {
  const n = Math.min(L.length, R.length), buf = new ArrayBuffer(44 + 4 * n), v = new DataView(buf), fade = Math.floor(0.05 * RATE);
  const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); v.setUint32(4, 36 + 4 * n, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 2, true); v.setUint32(24, RATE, true); v.setUint32(28, RATE * 4, true);
  v.setUint16(32, 4, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, 4 * n, true);
  for (let i = 0; i < n; i++) {
    const g = AMP * Math.min(1, i / fade, (n - 1 - i) / fade);
    v.setInt16(44 + 4 * i, Math.round(L[i] * g * 32767), true); v.setInt16(46 + 4 * i, Math.round(R[i] * g * 32767), true);
  }
  return new Blob([buf], { type: "audio/wav" });
}
const SILENCE = URL.createObjectURL(stereoWav(new Float32Array(1600), new Float32Array(1600)));
const isRef = () => ear === DATA.shifts.length;
function sound(w) {
  const vib = () => resample(decode(w.vib.pcm), w.vib.speed);
  const earS = () => isRef() ? resample(decode(w.ear[0]), w.ref) : resample(decode(w.ear[ear]), w.vib.speed);
  if (out === "vib") { const v = vib(); return { blob: stereoWav(v, v), speed: w.vib.speed }; }
  const e = earS(), speed = isRef() ? w.ref : w.vib.speed;
  if (out === "ear" || isRef()) return { blob: stereoWav(e, e), speed };
  for (let k = 0; k < e.length; k++) e[k] *= earGain;
  const v = vib();
  if (out === "lr") return { blob: stereoWav(e, v), speed };
  // 混ぜる: 振動 + 耳(耳の大きさをかけたもの)。いちばん大きい所を 1 にする
  const n = Math.min(v.length, e.length), m = new Float32Array(n);
  let pk = 0;
  for (let k = 0; k < n; k++) { m[k] = v[k] + e[k]; pk = Math.max(pk, Math.abs(m[k])); }
  if (pk > 0) for (let k = 0; k < n; k++) m[k] /= pk;
  return { blob: stereoWav(m, m), speed };
}
function earLabel(w) {
  if (isRef()) return `耳: ${w.ref} 倍速`;
  const s = DATA.shifts[ear];
  return `耳: ${w.vib.speed === 1 ? "もとの速さ" : w.vib.speed + " 倍速"}${s ? ` +${s} Hz` : ""}`;
}
function vibLabel(w) { return `振動: ${w.vib.speed === 1 ? "もとの速さ" : w.vib.speed + " 倍速"}${w.vib.add ? ` +${w.vib.add} Hz` : ""}`; }
function stop() {
  el.pause(); cancelAnimationFrame(raf); if (url) URL.revokeObjectURL(url); url = "";
  const was = cur; cur = null; if (was !== null) draw(was, -1);
  document.getElementById("msg").textContent = "止まっています";
}
async function play(i) {
  if (cur === i) { stop(); return; }
  stop();
  const w = DATA.waves[i], msg = document.getElementById("msg");
  msg.textContent = "音を準備しています…";
  el.src = SILENCE; el.play().catch(() => {});     // iPhone で、準備のあとに鳴らせるように、押したその場で無音を鳴らしておく
  await new Promise(r => requestAnimationFrame(() => setTimeout(r, 0)));
  const s = sound(w);
  url = URL.createObjectURL(s.blob); el.src = url; cur = i;
  try { await el.play(); } catch (e) { msg.textContent = "鳴らせませんでした: " + e.message; cur = null; return; }
  msg.textContent = `${w.name}  ${out === "vib" ? vibLabel(w) : out === "ear" || isRef() ? earLabel(w) : vibLabel(w) + " / " + earLabel(w)}`;
  const tick = () => { if (cur !== i) return; draw(i, el.currentTime * s.speed); if (!el.paused) raf = requestAnimationFrame(tick); else stop(); };
  tick();
}
function draw(i, t) {
  const w = DATA.waves[i], c = document.getElementById("c" + i), d = devicePixelRatio || 1;
  c.width = c.clientWidth * d; c.height = c.clientHeight * d;
  const g = c.getContext("2d"), W = c.width, H = c.height, n = w.env.length;
  g.fillStyle = "#2e8b57";
  for (let k = 0; k < n; k++) { const h = w.env[k] * (H / 2 - 4); g.fillRect(k / n * W, H / 2 - h, Math.max(1, W / n), 2 * h); }
  g.font = `${11 * d}px sans-serif`;
  for (const [lab, col] of [["P", "#1d6fd6"], ["S", "#d0502a"]]) {
    if (w.marks[lab] == null) continue;
    const x = w.marks[lab] / w.length * W; g.fillStyle = col; g.fillRect(x, 0, d, H); g.fillText(lab, x + 3 * d, 12 * d);
  }
  if (t >= 0) { g.fillStyle = "#e0302a"; g.fillRect(t / w.length * W - d, 0, 2 * d, H); }
}
function seg(id, items, get, set) {
  const box = document.getElementById(id);
  items.forEach(([v, label]) => {
    const b = document.createElement("button"); b.type = "button"; b.textContent = label;
    b.addEventListener("click", () => { stop(); set(v); for (const o of box.children) o.setAttribute("aria-pressed", o === b); update(); });
    b.setAttribute("aria-pressed", get() === v); box.append(b);
  });
}
function update() {
  document.getElementById("outNote").textContent = OUT_NOTES[out] + (isRef() && (out === "lr" || out === "mix") ? "「速めて(参考)」は長さが合わないので、耳の音だけを左右から出します。" : "");
  DATA.waves.forEach((w, i) => { document.getElementById("s" + i).textContent = `${w.time}・${w.length} 秒・${vibLabel(w)}・${earLabel(w)}`; });
}
seg("earSeg", [...DATA.shifts.map((s, i) => [i, s ? `+${s} Hz` : "そのまま"]), [DATA.shifts.length, "速めて(参考)"]], () => ear, v => ear = v);
seg("outSeg", OUTS, () => out, v => out = v);
seg("gainSeg", [[1, "そのまま"], [0.5, "1/2"], [0.25, "1/4"], [0.12, "1/8"]], () => earGain, v => earGain = v);
const list = document.getElementById("list");
DATA.waves.forEach((w, i) => {
  const b = document.createElement("button"); b.type = "button"; b.className = "wave"; b.textContent = "▶ " + w.name;
  b.addEventListener("click", () => play(i));
  const p = document.createElement("p"); p.className = "sub"; p.id = "s" + i;
  const c = document.createElement("canvas"); c.id = "c" + i;
  list.append(b, p, c);
});
document.getElementById("stop").addEventListener("click", stop);
update();
DATA.waves.forEach((_, i) => draw(i, -1));
addEventListener("resize", () => DATA.waves.forEach((_, i) => draw(i, -1)));
</script>
</body>
</html>
"""


def main(argv=None):
  ap = argparse.ArgumentParser(description="耳で聴く音の試験のページを書き出す")
  ap.add_argument("--page", default=str(PAGE), help="波形のページ(quake_wave_view.py が書いたもの)")
  ap.add_argument("--compare", default=str(sp.COMPARE), help="揺れを比べるページ(shake_compare.py が書いたもの)")
  ap.add_argument("-o", "--out", default=str(OUT))
  args = ap.parse_args(argv)
  out = Path(args.out)
  out.parent.mkdir(parents=True, exist_ok=True)
  out.write_text(build(args.page, args.compare), encoding="utf-8")
  print(f"{out} を書きました({out.stat().st_size / 1000:.0f} KB)")


if __name__ == "__main__":
  main()
