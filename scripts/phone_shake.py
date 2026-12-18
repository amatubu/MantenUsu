# phone_shake.py
# 床に置いた iPhone(iSeismometer)が記録した地震の揺れを、揺れを体で感じる教材に使う試作(TODO 58)
#   1. 展示のページ(shake_kiosk.py)の試作: 有珠山の地震・遠くの地震(青森)に、iPhone の 2 つの地震を足した 4 つのボタンのページ。
#      S−P 時間が約 1 秒(有珠山)・16 秒(浦河沖)・25 秒(青森県東方沖)・60 秒(北海道東方沖)と並び、遠いほど P波と S波の間が長いことを感じる
#   2. iPhone の振動のファイル(AHAP。haptic_export.py と同じ形で、HapticSync で鳴らす)と、それを配るページ(index.html)
#   記録: experiment/iseismometer_events/ の CSV(iSeismometer のセッションが書き出したもの。発生からの秒・北・東・上の加速度 m/s²、100 Hz)
#   iPhone は上下動の雑音が大きく(P波は雑音の 1.6 倍ほど)、水平動のほうがはっきり写る(P波で雑音の 3〜4 倍、S波で 20〜30 倍)ので、
#   水平の 2 成分に 1〜10 Hz をかけ、S波で揺れのいちばん大きい向きに直した 1 本を使う。P波の前の記録で雑音の大きさを測り、
#   展示は tame(雑音の所を小さくし、強い所を弱める)、振動のファイルは雑音を引いて平方根にして、P波の小さな揺れも感じられるようにする
#   記録の場所は出さない(「床に置いた iPhone」とだけ書く)
# 使い方: ../venv/bin/python3 scripts/phone_shake.py [--kiosk batch_plots/quiz/kiosk/phone.html] [--haptic batch_plots/haptic_phone]
import argparse
import hashlib
import html
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import butter, hilbert, resample_poly, sosfiltfilt

import shake_kiosk as sk
import speaker_test as sp
from haptic_export import FADE, HAPTICSYNC_URL, SHARPNESS, ahap, step_events

ROOT = Path(__file__).resolve().parent.parent
EVENTS_DIR = ROOT / "experiment/iseismometer_events"
KIOSK_OUT = ROOT / "batch_plots/quiz/kiosk/phone.html"
HAPTIC_OUT = ROOT / "batch_plots/haptic_phone"
RATE = 100           # CSV のサンプリング周波数 [Hz]
BAND = (1.0, 10.0)
# iPhone の地震: id, CSV, P波・S波(発生からの秒。記録から読んだもの。iPhone の時計で 1〜3 秒ずれることがある), P波の何秒前から, 長さ [秒],
#   こどもの言葉(名前, ひとこと, 鳴ったあとの説明), 中学生以上の言葉(同じ)
PHONE = [
  ("urakawa", "20261211_urakawa_M5.0.csv", 22.5, 38.5, 5.0, 51.0,
   ("うらかわの おきの じしん", "ゆかに おいた スマホが きろくした ゆれ",
    "さいしょに コトコト、16びょう たってから ユサユサ。しんげんまで やく 130キロ。(2026ねん12がつ11にち。そうべつちょうは しんど3)"),
   ("浦河沖の地震", "床に置いた iPhone が記録した地震\nM5.0・深さ 85 km・2026年12月11日",
    "震源まで約 130 km。P波の約 16 秒後に S波が届きます。iPhone の加速度計の記録から、揺れのいちばん大きい水平の向きの 1〜10 Hz を"
    "取り出し、雑音を小さくして 2 倍速にしています(壮瞥町で震度3)。")),
  ("east", "20261218_hokkaido_east_M7.1.csv", 77.0, 138.0, 5.0, 100.0,
   ("とても とおくの じしん", "ほっかいどうの ひがしの おきの おおきな じしん",
    "コトコトが 1ぷん つづいてから ユサユサ。とても とおくの おおきな じしんは、ゆれが とても ながく つづくよ。"
    "(2026ねん12がつ18にち。とうやこちょうは しんど2)"),
   ("北海道東方沖の地震", "床に置いた iPhone が記録した地震\nM7.4・2026年12月18日",
    "震源まで約 580 km。P波の小さな揺れが約 1 分続いてから S波が届き、そのあとも長く揺れます。iPhone の加速度計の記録から、"
    "揺れのいちばん大きい水平の向きの 1〜10 Hz を取り出し、雑音を小さくして 2 倍速にしています(洞爺湖町で震度2)。")),
]
VIB = (2, 20.0, 40)  # 振動は 2 倍速で +20 Hz(遠くの地震と同じ)、音だけのときは 40 倍速
TAME = {"knee": 3.0, "power": 0.75, "gate": 2.0, "floor": 0.2}


# CSV を読む。戻り値 ... (発生時刻, 発生からの秒, [北, 東, 上])
def read_csv(path):
  lines = Path(path).read_text(encoding="utf-8").splitlines()
  origin = datetime.fromisoformat(re.search(r"発生 (\S+ \S+?)\(", lines[1]).group(1))
  d = np.loadtxt(lines[3:], delimiter=",")
  return origin, d[:, 0], d[:, 1:4].T

# 水平の 2 成分に BAND をかけ、S波から 20 秒で揺れのいちばん大きい向きに直す。戻り値 ... (その向きの波形, 水平の揺れの大きさ, 北から東へ測った向き [度])
def horizontal(t, north, east, s):
  sos = butter(4, BAND, "bandpass", fs=RATE, output="sos")
  n, e = sosfiltfilt(sos, north), sosfiltfilt(sos, east)
  sel = (t >= s) & (t < s + 20)
  w, v = np.linalg.eigh(np.cov(n[sel], e[sel]))
  a, b = v[:, w.argmax()]
  return a * n + b * e, np.hypot(n, e), float(np.degrees(np.arctan2(b, a)) % 180)

def envelope(x, sec):
  w = max(1, int(sec * RATE))
  return uniform_filter1d(maximum_filter1d(np.abs(x), w), w)

# 展示のページに入れる波形(WAVE_RATE)。P波の lead 秒前から length 秒。雑音は P波の前(2 秒前まで)で測る
def kiosk_cut(path, p, s, lead, length):
  origin, t, (north, east, _) = read_csv(path)
  x, _, _ = horizontal(t, north, east, s)
  x = resample_poly(x, sp.WAVE_RATE, RATE)
  tw = t[0] + np.arange(len(x)) / sp.WAVE_RATE
  w = max(1, int(0.05 * sp.WAVE_RATE))
  noise = float(np.median(uniform_filter1d(maximum_filter1d(np.abs(hilbert(x)), w), w)[(tw > t[0] + 2) & (tw < p - 2)]))
  x = sk.tame(x, sp.WAVE_RATE, noise=noise, **TAME)
  i0 = int(round((p - lead - t[0]) * sp.WAVE_RATE))
  return origin.strftime("%Y-%m-%d %H:%M:%S"), x[i0:i0 + int(round(length * sp.WAVE_RATE))]

# 振動のファイルの強さ(0〜1)。水平の揺れの大きさ(0.1 秒)から雑音を引いて最大で割り、平方根にする(P波の小さな揺れも感じるように)
#   戻り値 ... (区間の先頭からの時刻, 強さ)
def levels(path, p, s, lead, length):
  _, t, (north, east, _) = read_csv(path)
  _, mag, _ = horizontal(t, north, east, s)
  e = envelope(mag, 0.1)
  noise = float(np.median(e[t < p - 2]))
  sel = (t >= p - lead) & (t <= p - lead + length)
  times = t[sel] - (p - lead)
  v = np.clip((e[sel] - noise) / (e[sel].max() - noise), 0, 1) ** 0.5
  return times, v * np.clip((length - times) / FADE, 0, 1)


def kiosk_list(events_dir=EVENTS_DIR):
  base = {k[0]: k for k in sk.KIOSK}
  phone = {}
  for wid, csv, p, s, lead, length, kids, adult in PHONE:
    path = Path(events_dir) / csv
    sk.ADULT[wid] = adult
    phone[wid] = (wid, ("func", lambda path=path, p=p, s=s, lead=lead, length=length: kiosk_cut(path, p, s, lead, length),
                        None, None, length), VIB, True, "📱", *kids)
  return [base["usu"], phone["urakawa"], base["far"], phone["east"]]     # S−P 時間の短い順

# 画面の言葉を、満点と iPhone の記録が混ざる 4 つのページに合わせる(下の注意書きと、係の人の設定の組の数)
FOOT = {
  "ゆれは かんじやすいように、つよく・はやく して あるよ。うすざんの まわりの「まんてん じしんけい」の きろくです。":
    "ゆれは かんじやすいように、つよく・はやく して あるよ。📱は ゆかに おいた スマホ、ほかは うすざんの まわりの「まんてん じしんけい」の きろくです。",
  "有珠山のまわりの「満点地震計」の記録です。体で感じやすいように、揺れを強め、地震・発破・花火は速めています。":
    "📱は床に置いた iPhone、ほかは有珠山のまわりの「満点地震計」の記録です。体で感じやすいように、揺れを強め、速めています。",
  '["all", "ぜんぶ(6 つ)"], ["kids", "こども(4 つ)"]': '["all", "ぜんぶ(4 つ)"], ["kids", "こども(4 つ)"]',
  # ブラウザのタブ(ページのタイトル)で展示のページと見分けられるように、頭に 📱 を付ける(画面の見出しはそのまま)
  "document.title = t.title;": 'document.title = "📱 " + t.title;',
  "<title>ゆれを からだで かんじてみよう</title>": "<title>📱 ゆれを からだで かんじてみよう</title>",
  '<meta name="apple-mobile-web-app-title" content="ゆれを かんじよう">': '<meta name="apple-mobile-web-app-title" content="📱 ゆれ">',
}

def phone_words(text):
  for a, b in FOOT.items():
    if a not in text:
      raise ValueError(f"展示のページに言葉が見つかりません: {a}")
    text = text.replace(a, b)
  return text

PHONE_PAGE = ("スマホが記録した地震を振動で感じる",
              "床に置いた iPhone の加速度計(地震計のアプリ)が記録した地震の揺れを、iPhone の振動で感じるためのファイルです。"
              "P波の小さな揺れから S波の大きな揺れまでを、もとの速さで再生します。",
              "どれも P波の 5 秒前から始まり、強さは地震ごとにいちばん大きい揺れを最大にしています(小さな揺れも感じられるように、強弱の差を縮めています)。")

# 振動のファイルを配るページ。rows ... [(名前, ひとこと, ファイル名の先頭), ...]、page ... (タイトル, はじめの説明, 注意書き)
def index_html(rows, page=PHONE_PAGE):
  title, intro, note = page
  esc = html.escape
  items = "".join(f'<section><h2>{esc(name)}</h2><p class="meta">{esc(sub)}</p><p class="links">'
                  + "".join(f'<a href="{esc(stem)}_{k}.ahap" download>{n}</a>' for k, n in (("kukkiri", "くっきり"), ("yawaraka", "やわらか")))
                  + "</p></section>" for name, sub, stem in rows)
  return f'''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<style>
:root {{ color-scheme: light dark; --bg: #fff; --ink: #1c2126; --muted: #68727d; --panel: #f4f5f7; --line: #dde1e5; --accent: #1565c0; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #14171a; --ink: #e8ecef; --muted: #9aa5af; --panel: #1f2428; --line: #2e353b; --accent: #6cb0f5; }} }}
body {{ margin: 0 auto; max-width: 720px; padding: 16px; background: var(--bg); color: var(--ink); font: 16px/1.6 -apple-system, "Hiragino Sans", "Noto Sans JP", sans-serif; }}
h1 {{ font-size: 22px; margin: 0 0 8px; }} h2 {{ font-size: 17px; margin: 0; }} a {{ color: var(--accent); }}
.how {{ background: var(--panel); border-radius: 12px; padding: 12px 16px; margin: 12px 0 20px; }}
.how ol {{ margin: 6px 0; padding-left: 1.4em; }}
.note, .meta {{ color: var(--muted); font-size: 14px; margin: 4px 0; white-space: pre-line; }}
section {{ border-top: 1px solid var(--line); padding: 12px 0; }}
.links {{ display: flex; gap: 8px; }}
.links a {{ display: inline-block; padding: 6px 12px; border: 1px solid var(--accent); border-radius: 8px; text-decoration: none; font-size: 15px; }}
</style>
</head>
<body>
<h1>{esc(title)}</h1>
<p>{esc(intro)}</p>
<div class="how">
<b>鳴らしかた(iPhone)</b>
<ol>
<li>App Store で <a href="{HAPTICSYNC_URL}">HapticSync - Vibration Studio</a>(無料)を入れる</li>
<li>下の一覧で「くっきり」か「やわらか」を押し、ファイルを「ファイル」App に保存する</li>
<li>HapticSync を開き、読み込み(インポート)で保存したファイルを選んで ▶ を押す</li>
</ol>
<p class="note">「くっきり」は鋭い振動、「やわらか」は鈍い振動です。{esc(note)}Android の端末では鳴らせません。HapticSync は、この教材とは関係のない方が作ったアプリです。</p>
</div>
{items}
</body>
</html>
'''

def write_haptic(out, events_dir=EVENTS_DIR):
  out = Path(out)
  out.mkdir(parents=True, exist_ok=True)
  rows = []
  for wid, csv, p, s, lead, length, kids, (name, sub, _) in PHONE:
    path = Path(events_dir) / csv
    origin, _, _ = read_csv(path)
    times, vals = levels(path, p, s, lead, length)
    stem = origin.strftime("%Y%m%d_%H%M%S") + "_iphone_" + wid
    desc = f"{name}(床に置いた iPhone・水平動 1〜10 Hz)。P は {lead:.0f} 秒、S は {s - p + lead:.0f} 秒"
    for kind, sharp in SHARPNESS.items():
      pattern = step_events(times, vals, length, sharpness=sharp)
      (out / f"{stem}_{kind}.ahap").write_text(json.dumps(ahap(pattern, desc), ensure_ascii=False, indent=1), encoding="utf-8")
    rows.append((name, sub, stem))
    print(f"{stem}: 振動 {len(pattern)} 個、{length:.0f} 秒")
  (out / "index.html").write_text(index_html(rows), encoding="utf-8")
  print(f"{len(rows)} 件と一覧(index.html)を {out} に書きました")


def main(argv=None):
  ap = argparse.ArgumentParser(description="床に置いた iPhone の地震の記録を、揺れを体で感じる教材にする(試作)")
  ap.add_argument("--events", default=str(EVENTS_DIR), help="iPhone の地震の CSV のフォルダ")
  ap.add_argument("--kiosk", default=str(KIOSK_OUT), help="展示のページの試作の書き出し先")
  ap.add_argument("--haptic", default=str(HAPTIC_OUT), help="振動のファイル(AHAP)の書き出し先")
  args = ap.parse_args(argv)
  out = Path(args.kiosk)
  out.parent.mkdir(parents=True, exist_ok=True)
  sw = out.parent / (out.stem + "_sw.js")
  text = phone_words(sk.build(kiosk=kiosk_list(args.events), sw=sw.name))
  out.write_text(text, encoding="utf-8")
  sw.write_text(sk.service_worker(out.name, hashlib.sha1(text.encode()).hexdigest()[:10]), encoding="utf-8")
  print(f"{out} を書きました({out.stat().st_size / 1000:.0f} KB)。オフライン用: {sw.name}")
  write_haptic(args.haptic, args.events)


if __name__ == "__main__":
  main()
