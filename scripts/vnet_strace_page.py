# vnet_strace_page.py
# 防災科研の V-net のページの「連続波形画像 1時間プレビュー」(1 時間ごと・1 段が 1 分の PNG)を、
# 有珠山の観測点と、比べるための樽前山の観測点について、一覧で並べて見る HTML(ファイル 1 つ)を書き出す
#   有珠山: 気象庁 V.USSW・V.USUA・V.KBBY・V.ATIK、防災科研 N.USSV・N.USOV・N.USIV(external_stations.IMAGE_STATIONS)
#   比べる: 気象庁 V.HSGR(樽前北西外輪)、防災科研 N.TMSV(樽前山支寒内)。有珠山から東へ約 45 km。
#     有珠山だけで揺れていれば有珠山の近くの地震、樽前山でも同じころに揺れていれば遠くの地震とみられる
#   気象庁の V.USHU(東有珠大平通)は傾斜計だけで、地震計の画像が無いので入れない
#   画像はページを開いたときに防災科研のサーバーから読む(このファイルには入れない。V-net の図は再配布できないので、教材には使わない)
#   ページでは、日付・時・成分を選ぶ。←・→ で 1 時間前・後、U・N・E で成分、「最新」(L)で画像が出ているいちばん新しい時間。画像を押すと防災科研のページ、「PS」は PostScript
#   (細かい図。vnet_ps_pdf.py で PDF にできる)。アドレスに ?t=2026121821&comp=U を付けると、その時間から開く
#   上の帯に気象庁のページへのリンク: 見ている日の震源リスト(daily_map/YYYYMMDD.html)、震度データベース(?ByPref=10 で北海道を選んだ状態。日付は渡せない)、最近の地震情報
#   使い方: ../venv/bin/python3 scripts/vnet_strace_page.py   → batch_plots/vnet_ps/strace.html
import argparse
import html
import json
from pathlib import Path

import app_paths
from external_stations import IMAGE_STATIONS

OUT = app_paths.BATCH_PLOTS_DIR / "vnet_ps" / "strace.html"
BASE = "https://www.vnet.bosai.go.jp/strace/"
# 比べる観測点: (WIN の観測点コード, 機関の番号, 網の番号, 地域の番号, 画面に出す説明)
COMPARE_STATIONS = [
  ("V.HSGR", "03", "02", "030207", "気象庁 樽前北西外輪"),
  ("N.TMSV", "01", "05", "030207", "防災科研 樽前山支寒内"),
]
# 有珠山の観測点の並べ順(気象庁、防災科研の順)
USU_ORDER = ["V.USSW", "V.USUA", "V.KBBY", "V.ATIK", "N.USSV", "N.USOV", "N.USIV"]


def station_groups():
  usu = {row[0]: row for row in IMAGE_STATIONS}
  rows = [usu[c] for c in USU_ORDER if c in usu] + [r for c, r in usu.items() if c not in USU_ORDER]
  pack = lambda r: {"code": r[0], "org": r[1], "net": r[2], "area": r[3], "name": r[4]}
  return [{"title": "有珠山", "stations": [pack(r) for r in rows]},
          {"title": "比べる: 樽前山(有珠山の東 約 45 km)", "stations": [pack(r) for r in COMPARE_STATIONS]}]


PAGE = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>V-net 連続波形画像の一覧(有珠山・樽前山)</title>
<style>
:root { color-scheme: light dark; --bg: #fff; --ink: #1c2126; --muted: #68727d; --panel: #f4f5f7; --line: #dde1e5; --accent: #1565c0; }
@media (prefers-color-scheme: dark) { :root { --bg: #14171a; --ink: #e8ecef; --muted: #9aa5af; --panel: #1f2428; --line: #2e353b; --accent: #6cb0f5; } }
body { margin: 0; padding: 12px 16px 24px; background: var(--bg); color: var(--ink); font: 15px/1.5 -apple-system, "Hiragino Sans", "Noto Sans JP", sans-serif; }
h1 { font-size: 19px; margin: 0 0 8px; }
.bar { position: sticky; top: 0; z-index: 2; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px; margin: 0 -10px 10px;
       background: var(--panel); border-bottom: 1px solid var(--line); border-radius: 0 0 10px 10px; }
.bar input, .bar select, .bar button { font: inherit; padding: 4px 8px; border: 1px solid var(--line); border-radius: 6px; background: var(--bg); color: var(--ink); }
.bar button { cursor: pointer; }
.bar button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
.bar .now { font-weight: 600; margin-left: 4px; }
.bar .gap { width: 10px; }
.bar .grp { display: inline-flex; flex-wrap: nowrap; align-items: center; gap: 8px; }
.bar .links { flex-basis: 100%; font-size: 13px; color: var(--muted); }
.bar .links a { color: var(--accent); }
h2 { font-size: 16px; margin: 14px 0 6px; }
.grid { display: grid; grid-template-columns: repeat(var(--cols, 3), minmax(0, 1fr)); gap: 10px; }
figure { margin: 0; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 6px; }
figure img[hidden] { display: none; }
figure img { display: block; width: 100%; height: auto; aspect-ratio: 4 / 3; background: #fff; border-radius: 4px; }
figcaption { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; margin-top: 4px; color: var(--muted); }
figcaption b { color: var(--ink); font-weight: 600; }
figcaption a { color: var(--accent); }
.pic { text-decoration: none; }
.missing { display: flex; align-items: center; justify-content: center; aspect-ratio: 4 / 3; color: var(--muted); font-size: 14px; }
.note { color: var(--muted); font-size: 13px; margin: 10px 0 0; }
/* スマートフォンなど幅が狭いときは、列の設定によらず縦 1 列に並べる */
/* 時間の操作と成分のボタンはそれぞれ 1 行に収め、見ている日時の表示(画像にも書いてある)は出さない */
@media (max-width: 700px) {
  .grid { grid-template-columns: 1fr; }
  .bar { gap: 6px; }
  .bar .grp { gap: 4px; }
  .bar .cols, .bar .now, .bar .gap, .bar .long { display: none; }
  .bar input, .bar select, .bar button { padding: 4px 6px; font-size: 14px; }
  .bar #date { min-width: 0; width: 8.6em; }
}
</style>
</head>
<body>
<h1>V-net 連続波形画像の一覧(有珠山・樽前山)</h1>
<div class="bar">
  <span class="grp">
    <input type="date" id="date" aria-label="日付">
    <select id="hour" aria-label="時"></select>
    <button id="prev" title="1 時間前(←)" aria-label="1 時間前">◀<span class="long"> 1 時間前</span></button>
    <button id="next" title="1 時間後(→)" aria-label="1 時間後"><span class="long">1 時間後 </span>▶</button>
    <button id="latest" title="画像が出ているいちばん新しい時間(L)">最新</button>
  </span>
  <span class="gap"></span>
  <span class="grp" id="comps"></span>
  <span class="gap"></span>
  <label class="cols">列 <select id="cols"><option>2</option><option selected>3</option><option>4</option></select></label>
  <span class="now" id="now"></span>
  <span class="links">気象庁: <a id="dailymap" target="_blank" rel="noopener">この日の震源リスト</a>
    (<a href="https://www.data.jma.go.jp/eqev/data/daily_map/index.html" target="_blank" rel="noopener">日付の一覧</a>)・
    <a href="https://www.data.jma.go.jp/eqdb/data/shindo/index.html?ByPref=10" target="_blank" rel="noopener">震度データベース(北海道)</a>・
    <a href="https://www.jma.go.jp/bosai/map.html#contents=earthquake_map" target="_blank" rel="noopener">最近の地震情報</a></span>
</div>
<div id="groups"></div>
<p class="note">画像は防災科学技術研究所の V-net のページ(連続波形画像 1時間プレビュー)から読み込んでいます。画像を押すとそのページ、「PS」は細かい図の PostScript(<code>scripts/vnet_ps_pdf.py</code> で PDF にできます)。
時刻は日本時間。1 段が 1 分(左が 0 秒、右が 60 秒)。気象庁の V.USHU(東有珠大平通)は傾斜計だけで、地震計の画像がありません。
キー: ← → 1 時間前・後、U・N・E 成分、L 最新。「最新」は、今の時間から 1 時間ずつさかのぼって、画像が出ているいちばん新しい時間を開きます(V-net の画像は、その時間が終わってから 1 時間ほどおくれて出ます)。<br>
気象庁の震源リストは数日おくれて出ます(まだの日は「ページが見つかりません」)。震度データベースは「北海道で震度 1 以上」の直近 1 週間で開きます(日付はアドレスで渡せないので、開いてから期間を選びます。こちらも数日おくれ)。
震度 1 以上の地震は「最近の地震情報」にすぐ出ます。<br>V-net の図は再配布できないので、教材には使いません。</p>
<script>
const GROUPS = __GROUPS__;
const BASE = "__BASE__";
const COMPS = [["U", "上下"], ["N", "南北"], ["E", "東西"]];
const pad = (n) => String(n).padStart(2, "0");
const state = { t: null, comp: "U" };
// 前に見た時間などを覚える(ブラウザが許さないときは覚えない)
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* 覚えられない */ } },
};

function tmString(d) { return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}${pad(d.getHours())}`; }
function parseTm(s) {
  const m = /^(\d{4})(\d{2})(\d{2})(\d{2})$/.exec(s || "");
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4]) : null;
}
// はじめの時間: アドレスの ?t=、前に見た時間、無ければ 2 時間前(図ができるまで少しかかるため)
function initial() {
  const q = new URLSearchParams(location.search);
  const saved = JSON.parse(store.get("vnetStrace") || "{}");
  const c = (q.get("comp") || saved.comp || "U").toUpperCase();
  state.comp = COMPS.some(([k]) => k === c) ? c : "U";
  state.t = parseTm(q.get("t")) || parseTm(saved.t) || new Date(Date.now() - 2 * 3600e3);
  state.t.setMinutes(0, 0, 0);
}
function url(st, ext) { return `${BASE}output.php?orgid=${st.org}&netid=${st.net}&stcd=${st.code}&tm=${tmString(state.t)}&comp=${state.comp}&ext=${ext}`; }
function viewUrl(st) { return `${BASE}view.php?orgid=${st.org}&netid=${st.net}&stcd=${st.code}&tm=${tmString(state.t)}&comp=${state.comp}&type=1H&area=${st.area}`; }

function build() {
  const root = document.getElementById("groups");
  for (const g of GROUPS) {
    const h = document.createElement("h2");
    h.textContent = g.title;
    const grid = document.createElement("div");
    grid.className = "grid";
    for (const st of g.stations) {
      const f = document.createElement("figure");
      f.innerHTML = `<a class="pic" target="_blank" rel="noopener"><img alt="${st.code} の連続波形画像" loading="lazy"></a>
        <figcaption><span><b>${st.code}</b> ${st.name}</span><a class="ps" title="PostScript(細かい図)">PS</a></figcaption>`;
      const img = f.querySelector("img");
      img.onerror = () => { if (!f.querySelector(".missing")) { img.hidden = true; const d = document.createElement("div"); d.className = "missing"; d.textContent = "この時間の画像はありません"; f.querySelector(".pic").append(d); } };
      img.onload = () => { img.hidden = false; f.querySelector(".missing")?.remove(); };
      st.el = f;
      grid.append(f);
    }
    root.append(h, grid);
  }
}
function render() {
  const t = state.t;
  document.getElementById("date").value = `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
  document.getElementById("hour").value = String(t.getHours());
  document.getElementById("now").textContent = `${t.getFullYear()}/${pad(t.getMonth() + 1)}/${pad(t.getDate())} ${pad(t.getHours())}時台・${COMPS.find(([k]) => k === state.comp)[1]}動(${state.comp})`;
  for (const b of document.querySelectorAll("#comps button")) b.classList.toggle("on", b.dataset.comp === state.comp);
  for (const g of GROUPS) for (const st of g.stations) {
    st.el.querySelector("img").src = url(st, "png");
    st.el.querySelector(".pic").href = viewUrl(st);
    st.el.querySelector(".ps").href = url(st, "ps");
  }
  document.getElementById("dailymap").href = `https://www.data.jma.go.jp/eqev/data/daily_map/${tmString(t).slice(0, 8)}.html`;
  const q = `?t=${tmString(t)}&comp=${state.comp}`;
  try { history.replaceState(null, "", q); } catch (e) { /* file:// などで変えられない */ }
  store.set("vnetStrace", JSON.stringify({ t: tmString(t), comp: state.comp }));
}
function move(hours) { state.t = new Date(state.t.getTime() + hours * 3600e3); render(); }
// 「最新」: 今の時間から 1 時間ずつさかのぼり、樽前山 HSGR の画像が読めたいちばん新しい時間を開く
// (図は、その時間が終わってから 1 時間ほどおくれて出る。HSGR が欠けていても 6 時間さかのぼったら止める)
function probe(st, t) {
  return new Promise((res) => {
    const img = new Image();
    img.onload = () => res(true);
    img.onerror = () => res(false);
    img.src = `${BASE}output.php?orgid=${st.org}&netid=${st.net}&stcd=${st.code}&tm=${tmString(t)}&comp=${state.comp}&ext=png&_=${Date.now()}`;
  });
}
async function latest() {
  const btn = document.getElementById("latest");
  if (btn.disabled) return;
  btn.disabled = true;
  btn.textContent = "さがし中…";
  const all = GROUPS.flatMap((g) => g.stations);
  const st = all.find((s) => s.code === "V.HSGR") || all[0];
  const t = new Date();
  t.setMinutes(0, 0, 0);
  let found = null;
  for (let h = 0; h <= 6 && !found; h++) {
    const c = new Date(t.getTime() - h * 3600e3);
    if (await probe(st, c)) found = c;
  }
  state.t = found || new Date(t.getTime() - 2 * 3600e3);
  btn.disabled = false;
  btn.textContent = "最新";
  render();
}

const hourSel = document.getElementById("hour");
for (let h = 0; h < 24; h++) hourSel.add(new Option(`${pad(h)}時`, String(h)));
const compBox = document.getElementById("comps");
for (const [k, name] of COMPS) {
  const b = document.createElement("button");
  b.dataset.comp = k;
  b.textContent = `${name}(${k})`;
  b.onclick = () => { state.comp = k; render(); };
  compBox.append(b);
}
document.getElementById("prev").onclick = () => move(-1);
document.getElementById("next").onclick = () => move(+1);
document.getElementById("latest").onclick = latest;
function fromInputs() {
  const v = document.getElementById("date").value;
  if (!v) return;
  const [y, m, d] = v.split("-").map(Number);
  state.t = new Date(y, m - 1, d, +hourSel.value);
  render();
}
document.getElementById("date").onchange = fromInputs;
hourSel.onchange = fromInputs;
const colSel = document.getElementById("cols");
colSel.value = store.get("vnetStraceCols") || "3";
const setCols = () => { document.documentElement.style.setProperty("--cols", colSel.value); store.set("vnetStraceCols", colSel.value); };
colSel.onchange = setCols;
document.addEventListener("keydown", (e) => {
  if (e.target.matches("input, select") || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "ArrowLeft") { move(-1); e.preventDefault(); }
  else if (e.key === "ArrowRight") { move(+1); e.preventDefault(); }
  else if (/^[une]$/i.test(e.key)) { state.comp = e.key.toUpperCase(); render(); }
  else if (/^l$/i.test(e.key)) latest();
});
initial();
build();
setCols();
render();
</script>
</body>
</html>
"""


def build(out=OUT):
  page = PAGE.replace("__GROUPS__", json.dumps(station_groups(), ensure_ascii=False)).replace("__BASE__", html.escape(BASE))
  out = Path(out)
  out.parent.mkdir(parents=True, exist_ok=True)
  out.write_text(page, encoding="utf-8")
  return out


if __name__ == "__main__":
  parser = argparse.ArgumentParser(description="V-net の連続波形画像を一覧で見る HTML を書き出す")
  parser.add_argument("--out", default=str(OUT), help=f"書き出す HTML(既定 {OUT})")
  print(build(parser.parse_args().out))
