# shake_kiosk.py
# 揺れを体で感じる展示のページ(iPad mini 用。TODO 62)
#   iPad のイヤホン端子からアンプ(NS-01G Pro)を通して振動スピーカーに流し、ボタンを押すと揺れが 1 回鳴る。
#   耳の音(振動と同じ速さで高さを +100 Hz 上げたもの)を、振動と混ぜて振動スピーカー 1 つで鳴らす(既定)か、
#   左に耳の音・右に振動を分けて出す(小さなスピーカーを足したとき)。どちらも ear_test.py で試して決めた(2026-12-14)
#   音だけ(振動スピーカーを使わないとき): これまでの聴き方で、速めて鳴らす(地震・発破は 20 倍速、遠くの地震は 40 倍速、
#   列車・花火は 10 倍速。花火のほかは ear_test.py の「速めて(参考)」と同じ)
#   ボタンの組: ぜんぶ(6 つ。中学生以上向けの言葉)/こども(4 つ。発破と貨物列車を除く。ひらがなの言葉)
#   クイズ(どの揺れかな？): はじめの画面の下の横長のボタンで、いまの組の中からひとつ(前の問題とは別)を名前を出さずに鳴らし、
#   どれだったかを揺れのボタンで答える(もういちど聴ける。鳴っている間に分かったら「答える」でとちゅうで答えられる。
#   鳴り終わってひとりでに答えの画面になったときは、誤って押さないように 1.2 秒だけ答えのボタンを押せなくする)。あたりか、こたえと、その揺れの説明を出す。係の人の設定で出さないこともできる(quiz=0)
#   鳴っている間の画面: なにも出さない(「からだで かんじてみよう」と残りの時間だけ)/ゆれる絵(家と地面の絵が揺れの強さで揺れる)
#   係の人の設定: ページのアドレス(?out=mix&set=kids&view=shake&gain=1)か、左上の隅を 3 秒押して開く設定の画面
#     out ... mix(混ぜる)・lr(左: 耳 / 右: 振動)・vib(振動だけ)・ear(音だけ。速めて聴く)、set ... all・kids、view ... calm・shake、gain ... 耳の音の大きさ、
#     quiz ... 1(クイズのボタンを出す)・0
#   オフライン: ページの横に Service Worker(<ページの名前>_sw.js)を書き、一度開いたあとはネットにつながなくても開けるようにする
#   (展示のページは kiosk フォルダの index.html と index_sw.js。同じフォルダの試作のページ(phone_shake.py の phone.html)とぶつからないように、
#   Service Worker の受け持つ範囲はそのページだけ(index.html はフォルダ、ほかは自分のファイル。長いほうが優先される)にし、取っておきの名前もページごとに分ける)
#   (https のサーバーか localhost のときだけ働く)。ページを作り直すと Service Worker の版も変わり、次につながったときに新しいページに入れ替わる。
#   ページはいつもサーバーに確かめて取る(ブラウザの HTTP のキャッシュの古いページを使わない)。ホーム画面のアイコンから開いたページは
#   前の画面から再開して読み直さないことがあるので、係の人の設定に「ページを読み直す」を置く
#   波形は満点の記録だけを使う。有珠山の地震・発破は波形のページ、列車・花火は揺れを比べるページ(speaker_test.py と同じ)、
#   遠くの地震(青森県東方沖 2025-12-08、洞爺湖町 震度 4)は daily_zips から読む
#   花火は、2026-06-27 の最後の 5 分(20:59:50〜21:05:30。連発・最後の大玉・終わりの合図の 3 発と、
#   そのあとの余韻の静かな 2 秒(10 倍速で))を daily_zips から読む。
#   比べるページのテーマ 6 と同じフィルタ D(20〜40 Hz)で、10 倍速。速めた 20〜40 Hz は振動スピーカーでは感じられないので、
#   振動は 1 発ごとの強さで 40 Hz の音を鳴らす。最後の大玉を弱めて(tame)、前の連発も感じられるようにする
# 使い方: ../venv/bin/python3 scripts/shake_kiosk.py [-o batch_plots/quiz/kiosk/index.html]
import argparse
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter1d
from scipy.signal import hilbert, resample_poly

import speaker_test as sp
from haptic_export import PAGE, load_page
from quake_wave_view import decode_samples

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "batch_plots/quiz/kiosk/index.html"
EAR_SHIFT = 100.0    # 耳の音を、振動と同じ速さにしたあとで上げる幅 [Hz]
# 遠くの地震: 青森県東方沖 2025-12-08 23:15(洞爺湖町 震度 4)。三松の P波の時刻(上下動 2〜30 Hz が雑音の 5 倍を超えた所。JST)
FAR_P = datetime(2025, 12, 8, 23, 15, 40, 950000)
# 展示の揺れ: id, 読む所, 振動の (速さ, 上げる幅 [Hz], 音だけで速めて聴くときの速さ), こども向けの組に入れるか, 絵, 名前, ひとこと, 鳴ったあとの説明
#   読む所: ("quake", 地震の番号, 拠点, P波の何秒前から, 長さ) ... 波形のページ
#           ("compare", (テーマ, 段), 拠点, {"start": 段の基準から何秒, "band": 帯域}, 長さ) ... 揺れを比べるページ
#           ("win", P波の時刻, 拠点, P波の何秒前から, 長さ) ... daily_zips(P波の何秒前からを {"lead", "band", "tame"} にもできる)
#           ("show", (始め, 終わり), 拠点, {"band", "carrier", "tame"}, 0) ... daily_zips の長い記録を速めて(show_cut)
#           ("func", 関数, None, None, 長さ) ... 関数が (時刻の文字列, WAVE_RATE の波形) を返す(phone_shake.py の iPhone の記録)
#   有珠山の地震・発破は 1 回で終わるので、切り出しを 12 秒から 20 秒にのばす(4 倍速で 5 秒)。
#   発破は、三松は前後の雑音(車など)が大きいので、立ち上がりのはっきりした北大にする
# 有珠山の絵: 🌋 だと噴火しているように見えるので、煙の無いふつうの山(頂上が低くでこぼこした有珠山と、手前の洞爺湖)を描く
USU_ICON = ('<svg viewBox="0 0 120 84" aria-hidden="true">'
            '<path d="M4 70 C22 62 34 44 44 30 L50 24 L56 27 L62 20 L69 25 L76 24 C86 38 98 60 116 70 Z" fill="#6f9a57"/>'
            '<path d="M44 30 L50 24 L56 27 L62 20 L69 25 L76 24 C73 31 66 34 60 33 C54 34 48 34 44 30 Z" fill="#9b8b73"/>'
            '<path d="M24 58 C34 54 40 48 46 40 M92 58 C84 52 80 46 76 38" stroke="#5a8446" stroke-width="2" fill="none"/>'
            '<path d="M0 70 H120 V84 H0 Z" fill="#6aa7d8"/>'
            '<path d="M14 76 H40 M62 79 H96" stroke="#d7ebf8" stroke-width="2" stroke-linecap="round"/></svg>')
# 貨物列車の絵: 🚃 だと客車に見え、パンタグラフもある(室蘭本線のこの区間は電化されていない)ので、ディーゼル機関車(DF200 のように赤と灰色の
#   塗り分け・前後の運転台・横のルーバー・2 軸の台車 3 つ)がコンテナの貨車を引く絵を描く
FREIGHT_ICON = ('<svg viewBox="0 18 120 60" style="width:1.8em;height:0.9em" aria-hidden="true">'
                '<path d="M0 65.7 H120" stroke="#8a7a66" stroke-width="2"/>'
                '<path d="M2 58 V41 L7 31 H65 L70 41 V58 Z" fill="#9b9ea3"/>'
                '<path d="M2 52 V41 L7 31 H40 L26 52 Z" fill="#d8402f"/>'
                '<path d="M58 31 H65 L70 41 V52 H50 Z" fill="#d8402f"/>'
                '<path d="M7 31 H65" stroke="#c7c9cc" stroke-width="2"/>'
                '<path d="M3.5 40 L7.5 33 H13 V40 Z" fill="#2f3540"/>'
                '<path d="M68.5 40 L64.5 33 H59 V40 Z" fill="#2f3540"/>'
                '<rect x="15" y="34" width="5" height="6" fill="#2f3540"/>'
                '<g fill="#3c3f44"><rect x="30" y="35" width="7" height="11"/><rect x="39" y="35" width="7" height="11"/><rect x="48" y="35" width="6" height="11"/></g>'
                '<path d="M30 38 H54 M30 41 H54 M30 44 H54" stroke="#6b6f75" stroke-width="0.8"/>'
                '<rect x="2" y="52" width="68" height="6" fill="#b9bcc0"/>'
                '<circle cx="4.5" cy="49" r="1.4" fill="#ffd25a"/>'
                '<rect x="2" y="58" width="68" height="3" fill="#4a4a4a"/>'
                '<g fill="#2b2b2b"><circle cx="11.6" cy="62.8" r="1.9"/><circle cx="16.4" cy="62.8" r="1.9"/><circle cx="33.6" cy="62.8" r="1.9"/><circle cx="38.4" cy="62.8" r="1.9"/><circle cx="55.6" cy="62.8" r="1.9"/><circle cx="60.4" cy="62.8" r="1.9"/><circle cx="81.6" cy="62.8" r="1.9"/><circle cx="86.4" cy="62.8" r="1.9"/><circle cx="105.6" cy="62.8" r="1.9"/><circle cx="110.4" cy="62.8" r="1.9"/></g>'
                '<rect x="70" y="58" width="4" height="2" fill="#555"/>'
                '<rect x="73" y="57" width="46" height="4" fill="#4a4a4a"/>'
                '<rect x="74" y="40" width="21" height="17" fill="#6aa24a"/>'
                '<rect x="97" y="40" width="21" height="17" fill="#4a7fc1"/>'
                '<path d="M80 42 V55 M85 42 V55 M90 42 V55" stroke="#4f8236" stroke-width="1.4"/>'
                '<path d="M103 42 V55 M108 42 V55 M113 42 V55" stroke="#3a6699" stroke-width="1.4"/>'
                '</svg>')
# 特急の絵: 🚄 だと新幹線に見えるので、この区間を走るディーゼルの特急(北斗。銀色の車体・高い運転台の斜めの窓・前の黄色い扉・
#   下の紫の帯と前の紫の斜めの線)を 2 両描く
EXPRESS_ICON = ('<svg viewBox="0 18 120 60" style="width:1.8em;height:0.9em" aria-hidden="true">'
                '<path d="M0 65.7 H120" stroke="#8a7a66" stroke-width="2"/>'
                '<path d="M2 61 V47 L7 40 L17 30 H70 V61 Z" fill="#d9dcdf" stroke="#a9aeb4" stroke-width="1"/>'
                '<path d="M7 40 L17 30.5 H23 V40 Z" fill="#2f3540"/>'
                '<path d="M2 61 V47 L7 40 H9.5 V61 Z" fill="#f0cf1e"/>'
                '<rect x="3.5" y="45" width="4" height="5" fill="#2f3540"/>'
                '<rect x="26" y="36" width="40" height="6" fill="#3a4048"/>'
                '<path d="M28 36 V42 M36 36 V42 M44 36 V42 M52 36 V42 M60 36 V42" stroke="#d9dcdf" stroke-width="1.2"/>'
                '<path d="M14 61 L24 50 H70 V53.5 H26 L18.5 61 Z" fill="#6a3aa8"/>'
                '<rect x="2" y="56" width="68" height="5" fill="#6a3aa8"/>'
                '<circle cx="12" cy="49" r="1.5" fill="#ffd25a"/>'
                '<path d="M17 30 H70" stroke="#c4c7cb" stroke-width="1.6"/>'
                '<rect x="70" y="34" width="4" height="24" fill="#555"/>'
                '<rect x="74" y="30" width="46" height="31" fill="#d9dcdf" stroke="#a9aeb4" stroke-width="1"/>'
                '<path d="M74 30 H120" stroke="#c4c7cb" stroke-width="1.6"/>'
                '<rect x="78" y="36" width="42" height="6" fill="#3a4048"/>'
                '<path d="M86 36 V42 M94 36 V42 M102 36 V42 M110 36 V42" stroke="#d9dcdf" stroke-width="1.2"/>'
                '<rect x="74" y="50" width="46" height="3.5" fill="#6a3aa8"/>'
                '<rect x="74" y="56" width="46" height="5" fill="#6a3aa8"/>'
                '<g fill="#2b2b2b"><circle cx="15.6" cy="62.8" r="1.9"/><circle cx="20.4" cy="62.8" r="1.9"/><circle cx="53.6" cy="62.8" r="1.9"/><circle cx="58.4" cy="62.8" r="1.9"/><circle cx="85.6" cy="62.8" r="1.9"/><circle cx="90.4" cy="62.8" r="1.9"/></g>'
                '</svg>')
KIOSK = [
  ("usu", ("quake", 17, "Mimatsu", 4.0, 20.0), (4, 0.0, 20), True, USU_ICON, "うすざんの じしん",
   "うすざんの したで おきた ちいさな じしん", "ちかくで おきた じしんは、ガタッと きて すぐに おさまるよ。"),
  ("far", ("win", FAR_P, "Mimatsu", 5.0, 85.0), (2, 20.0, 40), True, "🌏", "とおくの じしん",
   "あおもりけんの おきで おきた おおきな じしん", "さいしょに コトコト、すこし してから ユサユサ。とおくの じしんは、ゆれが ながく つづくよ。"
   "(2025ねん12がつ8にち。とうやこちょうは しんど4)"),
  ("blast", ("quake", 20, "Hokudai", 4.0, 20.0), (4, 0.0, 20), False, "💥", "はっぱ",
   "いしきりばで いわを くだく ばくはつ", "いしきりばの ばくはつでも、じしんと にた ゆれが じめんを つたわるよ。"),
  ("express", ("compare", (3, 0), "Bamba", {"start": -8.5, "band": (2.0, 80.0)}, 24.0), (1, 10.0, 10), True, EXPRESS_ICON, "とっきゅう",
   "とうやの えきを とおる とっきゅう", "ガタン ゴトン。しゃりんが とおる たびに、きまった リズムで ゆれるよ。"),
  ("freight", ("compare", (3, 4), "Bamba", {"start": -10.0, "band": (2.0, 80.0)}, 40.0), (1, 10.0, 10), False, FREIGHT_ICON, "かもつれっしゃ",
   "にもつを はこぶ ながい れっしゃ", "ながい れっしゃは、ゆれも ながく つづくよ。"),
  ("fireworks", ("show", (datetime(2026, 6, 27, 20, 59, 50), datetime(2026, 6, 27, 21, 5, 30)), "Hokudai",
                 {"tame": {"power": 0.5, "knee": 3.0, "gate": 3.0, "floor": 0.1}}, 0), (10, 0.0, 10), True, "🎆", "はなび",
   "とうやこの はなび", "はなびの おとが そらを つたわって、じめんを ゆらすよ。れんぱつの あと、さいごに おおきな はなび。"
   "おわりの あいずの はなびも あるよ。"),
]
# 「ぜんぶ」の組(中学生以上向け)の言葉: id → (名前, ひとこと(2 行目に日付など), 鳴ったあとの説明)。「こども」の組は KIOSK のひらがなの言葉
ADULT = {
  "usu": ("有珠山の地震", "有珠山の下で起きた小さな地震\nM1.2・2026年5月20日",
          "震源が近いので P波と S波がほぼ続けて届き、ガツンと揺れてすぐにおさまります。実際は人が感じないほど小さな揺れを、強めて 4 倍速にしています。"),
  "far": ("遠くの地震", "青森県東方沖の地震\n2025年12月8日・洞爺湖町で震度4",
          "はじめに P波で小さく揺れ、約 25 秒後に S波で大きく揺れます。震源が遠いほど P波と S波の間が長くなり、揺れも長く続きます(2 倍速)。"),
  "blast": ("発破", "採石場で石を切り出す発破\n2026年6月23日",
            "人工の振動でも、地震と同じように P波・S波が地面を伝わります。地震計では、地震と見分けにくいことがあります(4 倍速)。"),
  "express": ("JR の特急", "洞爺駅の近くを通る特急\n2026年1月7日",
              "車輪がレールの継ぎ目などを通るたびに揺れるので、規則的なリズムが感じられます(実際の速さ)。"),
  "freight": ("JR の貨物列車", "長い編成の貨物列車\n2026年1月15日",
              "編成が長く重いので、揺れが長く続きます(実際の速さ)。"),
  "fireworks": ("洞爺湖の花火", "洞爺湖で打ちあがる花火の最後の 5 分\n2026年6月27日",
                "花火の音(空気の振動)が湖を越えて届き、地面を揺らして地震計に記録されます。連発のあと最後に大玉が上がり、"
                "終わりの合図の花火が続きます。花火の音の高い揺れ(20〜40 Hz)だけを取り出し、大玉を弱めて 10 倍速にしています。"),
}


# 波形のページの地震 no の拠点を、P波の lead 秒前から length 秒(WAVE_RATE)。戻り値 ... (時刻の文字列, 波形)
def quake_cut(meta, blocks, no, station, lead, length):
  ev = next(e for e in meta["events"] if e["no"] == no)
  item = json.loads(blocks[str(no)])[station]["U"]
  rate = meta["rate"]
  v = sp.filtered(decode_samples(item["d"]), rate) * item["s"]
  i0 = int(round((ev["picks"][station]["p"] - lead - ev["t0"]) * rate))
  return ev["time"][:19], v[i0:i0 + int(round(length * rate))], rate

# daily_zips から、拠点の上下動を P波(p_time)の lead 秒前から length 秒(2〜30 Hz)
def win_cut(load, p_time, station, lead, length, band=None):
  pad = 30.0
  st = load(p_time - timedelta(seconds=lead + pad), p_time + timedelta(seconds=length + pad))
  tr = next(t for t in st if t.stats.station == station and t.stats.channel.endswith("U"))
  rate = tr.stats.sampling_rate
  x = np.ma.filled(np.ma.asarray(tr.data, dtype=float), 0.0)
  v = sp.filtered(x - np.median(x), rate, band or sp.PICK_BAND)
  start = datetime.fromisoformat(str(tr.stats.starttime)[:26].rstrip("Z"))
  i0 = int(round(((p_time - start).total_seconds() - lead) * rate))
  return p_time.strftime("%Y-%m-%d %H:%M:%S"), v[i0:i0 + int(round(length * rate))], rate

# 強い所を弱め、弱い所(雑音)をさらに小さくして、小さな揺れも感じられるようにする(花火の最後の大きな 1 発を弱めて、前の連発を感じさせる)
#   揺れの大きさ e(0.05 秒の包絡線)が雑音(中央値)の knee 倍を超える所は、(e / (knee × 雑音))^(power - 1) を掛ける(power 1 で
#   そのまま、0.5 で超えた分が平方根)。雑音の gate 倍より小さい所は、雑音の所で floor 倍になるように小さくする。
#   掛ける数は 0.2 秒の中のいちばん小さいものにして(立ち上がりの前から下げる)、0.05 秒でならす
#   noise ... 雑音の大きさ(e と同じ単位)。省くと e の中央値(揺れが長く続く記録では、別に測って渡す)
def tame(x, rate, knee=3.0, power=0.5, gate=2.0, floor=0.3, noise=None):
  w = max(1, int(0.05 * rate))
  e = uniform_filter1d(maximum_filter1d(np.abs(hilbert(x)), w), w)
  noise = float(np.median(e)) if noise is None else noise
  r = e / (knee * noise)
  g = np.where(r > 1, np.maximum(r, 1.0) ** (power - 1), 1.0)
  g *= np.clip(floor + (1 - floor) * (e / noise - 1) / (gate - 1), floor, 1.0)
  g = uniform_filter1d(minimum_filter1d(g, int(0.2 * rate)), w)
  return x * g

# 花火大会の 1 日ぶんのように長い記録(daily_zips の t0〜t1)を、速めて聴く・感じるようにする。戻り値 ... (時刻の文字列, 振動, 耳の音, rate)
#   耳の音 ... band(揺れを比べるページのフィルタ D: 20〜40 Hz)をかけ、tame で強い所を弱めた波形。speed 倍で鳴らすと 400〜1600 Hz の音になる
#   振動 ... 速めると振動スピーカーでは感じない高さになるので、耳の音の揺れの大きさ(0.1 秒の包絡線)で、
#            speed 倍で鳴らしたときに carrier Hz になる波の強さを変える(1 発ごとに「ドン」と感じる)
#   長いので、rate(100 Hz)に下げてページに入れる
def show_cut(load, t0, t1, station, opt):
  rate = opt.get("rate", 100)
  st = load(t0, t1 + timedelta(seconds=60))
  tr = next(t for t in st if t.stats.station == station and t.stats.channel.endswith("U"))
  r0 = int(tr.stats.sampling_rate)
  x = np.ma.filled(np.ma.asarray(tr.data, dtype=float), 0.0)
  start = datetime.fromisoformat(str(tr.stats.starttime)[:26].rstrip("Z"))
  i0 = int(round((t0 - start).total_seconds() * r0))
  v = sp.filtered(x - np.median(x), r0, opt.get("band", (20.0, 40.0)))[i0:i0 + int(round((t1 - t0).total_seconds() * r0))]
  ear = resample_poly(v, rate, r0)
  if "tame" in opt:
    ear = tame(ear, rate, **opt["tame"])
  w = max(1, int(0.1 * rate))
  env = uniform_filter1d(maximum_filter1d(np.abs(hilbert(ear)), w), w)
  t = np.arange(len(ear)) / rate
  vib = env * np.sin(2 * np.pi * opt.get("carrier", 40.0) / opt["speed"] * t)
  return t0.strftime("%Y-%m-%d %H:%M:%S"), vib, ear, rate

def default_load(t0, t1):
  from quake_wave_view import load_stream
  return load_stream(t0, t1)


# 展示の揺れ(kiosk)を切り出して、ページに入れる形(waveRate・frame・waves)にする。kiosk_haptic.py も使う
def kiosk_data(page=PAGE, compare=sp.COMPARE, load=default_load, kiosk=None):
  kiosk = KIOSK if kiosk is None else kiosk
  sources = {}
  def source(kind):
    if kind not in sources:
      sources[kind] = load_page(page) if kind == "quake" else sp.load_compare(compare)
    return sources[kind]
  waves = []
  for wid, src, (vspeed, vadd, ref), kids, icon, name, sub, after in kiosk:
    kind, key, station, opt, length = src
    if kind == "show":
      time, xv, xe, rate = show_cut(load, key[0], key[1], station, {**opt, "speed": vspeed})
      fr = int(round(0.05 * rate))
      frames = np.abs(xv[:len(xv) // fr * fr]).reshape(-1, fr).max(axis=1)
      ear = sp.encode_wave(xe)[0]
      an, asub, aafter = ADULT.get(wid, (name, sub, after))
      waves.append({"id": wid, "kids": kids, "icon": icon, "name": name, "sub": sub, "after": after, "time": time,
                    "all": {"name": an, "sub": asub, "after": aafter}, "rate": rate,
                    "length": len(xe) / rate, "speed": vspeed, "ref": ref, "vib": sp.encode_wave(xv)[0], "ear": ear, "plain": ear,
                    "env": [round(float(a), 3) for a in frames / frames.max()]})
      continue
    if kind == "quake":
      time, v, rate = quake_cut(*source(kind), key, station, opt, length)
      x = resample_poly(v, sp.WAVE_RATE, rate)
    elif kind == "func":     # 切り出しをする関数(key)が (時刻の文字列, WAVE_RATE の波形) を返す(phone_shake.py の iPhone の記録など)
      time, x = key()
    elif kind == "win":
      o = opt if isinstance(opt, dict) else {"lead": opt}
      time, v, rate = win_cut(load, key, station, o["lead"], length, o.get("band"))
      x = resample_poly(v, sp.WAVE_RATE, int(rate))
    else:
      time, seg = sp.compare_segment(*source(kind), key, station, length, opt)
      x = seg["x"]
    if len(x) < int(0.98 * length * sp.WAVE_RATE):
      raise ValueError(f"{name}: 波形が短すぎます({len(x) / sp.WAVE_RATE:.1f} 秒 < {length} 秒)")
    if isinstance(opt, dict) and "tame" in opt:
      x = tame(x, sp.WAVE_RATE, **opt["tame"])
    enc = lambda shift: sp.encode_wave(sp.freq_shift(x, shift / vspeed) if shift else x)[0]
    frames = np.abs(x[:len(x) // 50 * 50]).reshape(-1, 50).max(axis=1)     # 0.05 秒ごとの揺れの大きさ(ゆれる絵に使う)
    an, asub, aafter = ADULT.get(wid, (name, sub, after))
    waves.append({"id": wid, "kids": kids, "icon": icon, "name": name, "sub": sub, "after": after, "time": time,
                  "all": {"name": an, "sub": asub, "after": aafter},
                  "length": length, "speed": vspeed, "ref": ref, "vib": enc(vadd), "ear": enc(EAR_SHIFT),
                  "plain": enc(0) if vadd else None,     # 音だけで速めて聴く波形(振動の波形が高さを上げていないときはそれを使う)
                  "env": [round(float(a), 3) for a in frames / frames.max()]})
  return {"waveRate": sp.WAVE_RATE, "frame": 50 / sp.WAVE_RATE, "waves": waves}


def build(page=PAGE, compare=sp.COMPARE, load=default_load, kiosk=None, sw=OUT.stem + "_sw.js"):
  data = kiosk_data(page, compare, load, kiosk)
  stem = sw[:-len("_sw.js")]
  scope = "./" if stem == "index" else f"./{stem}.html"     # Service Worker の受け持つ範囲(そのページだけ)
  return PAGE_HTML.replace("__SW__", json.dumps(sw)).replace("__SCOPE__", json.dumps(scope)).replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


# Service Worker: ページを取っておき、つながらないとき(3 秒待っても返事がないときも)は取っておいたページを出す。
#   アドレスの ?out=... は無視して同じページを出す。version はページの中身から作り、ページを作り直すと古い取っておきを消す
def service_worker(page_name, version):
  return SW_JS.replace("__PAGE__", json.dumps(page_name)).replace("__VERSION__", json.dumps(version))


SW_JS = r"""// 揺れを体で感じる展示のページを、オフラインでも開けるようにする(shake_kiosk.py が書いたもの)
// 取っておきの名前はページごとに分ける(同じフォルダのほかのページの取っておきを消さないように)。前の名前(shake-kiosk-<版>)は消す
const PAGE = __PAGE__, PREFIX = "shake-kiosk-" + PAGE.replace(/\.html$/, "") + "-", CACHE = PREFIX + __VERSION__;
// ブラウザの HTTP のキャッシュに古いページが残っていても使わないように、いつもサーバーに確かめて取る(cache: "reload" / "no-cache")
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.add(new Request(PAGE, { cache: "reload" }))).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => (k.startsWith(PREFIX) && k !== CACHE) || /^shake-kiosk-[0-9a-f]+$/.test(k)).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  // index.html はフォルダのアドレス(…/kiosk/)でも開く
  if (e.request.method !== "GET" || !(url.pathname.endsWith("/" + PAGE) || (PAGE === "index.html" && url.pathname.endsWith("/")))) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const res = await Promise.race([fetch(e.request.url, { cache: "no-cache", credentials: "same-origin" }), new Promise((_, ng) => setTimeout(() => ng(new Error("timeout")), 3000))]);
      if (res.ok) { await cache.put(PAGE, res.clone()); return res; }
      throw new Error(res.status);
    } catch (err) {
      const hit = await cache.match(PAGE);
      if (hit) return hit;
      throw err;
    }
  })());
});
"""


PAGE_HTML = r"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="ゆれを かんじよう">
<title>ゆれを からだで かんじてみよう</title>
<style>
* { box-sizing: border-box; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
html, body { margin: 0; height: 100%; background: #fdf8ee; color: #2b2b2b; font-family: -apple-system, "Hiragino Maru Gothic ProN", "Hiragino Sans", sans-serif;
  touch-action: manipulation; overflow: hidden; }
.screen { position: absolute; inset: 0; display: none; flex-direction: column; align-items: center; justify-content: center; padding: 24px; }
.screen.on { display: flex; }
h1 { font-size: clamp(28px, 4.6vw, 46px); margin: 0 0 4px; letter-spacing: 0.05em; }
.lead { font-size: clamp(16px, 2.2vw, 22px); margin: 0 0 22px; color: #555; }
#grid, #choices { display: grid; gap: 18px; width: 100%; max-width: 1080px; }
.n6 { grid-template-columns: repeat(3, 1fr); } .n4 { grid-template-columns: repeat(2, 1fr); } #grid.n4, #choices.n4 { max-width: 860px; }
.card { border: none; border-radius: 26px; background: #fff; box-shadow: 0 4px 0 #e2d6bd, 0 6px 18px rgba(0,0,0,0.08);
  padding: 18px 12px 16px; display: flex; flex-direction: column; align-items: center; gap: 6px; font: inherit; color: inherit; }
.card:active { transform: translateY(3px); box-shadow: 0 1px 0 #e2d6bd; }
.card .ic { font-size: clamp(56px, 9vw, 92px); line-height: 1.1; }
.ic svg, #playIcon svg, #afterIcon svg { width: 1.3em; height: 0.92em; vertical-align: middle; }
.card .nm { font-size: clamp(22px, 3vw, 32px); font-weight: 700; }
.card .sb { font-size: clamp(13px, 1.6vw, 17px); color: #666; white-space: pre-line; text-align: center; line-height: 1.45; }
#grid.n4 .card .ic { font-size: clamp(72px, 12vw, 120px); }
.foot { font-size: 14px; color: #888; margin-top: 18px; }
#playIcon { font-size: 80px; } #playName { font-size: clamp(28px, 4vw, 40px); font-weight: 700; margin: 6px 0 2px; }
#cue { font-size: clamp(34px, 6vw, 64px); font-weight: 700; color: #c4471d; margin: 18px 0; }
#scene { width: min(70vw, 560px); height: auto; display: none; }
.shake #scene { display: block; } .shake #cue { font-size: clamp(24px, 3.4vw, 36px); margin: 6px 0; }
#bar { width: min(80vw, 760px); height: 14px; border-radius: 7px; background: #eadfc8; overflow: hidden; margin: 18px 0; }
#bar > div { height: 100%; width: 0; background: #e08a2c; }
.big { font: inherit; font-size: 24px; font-weight: 700; padding: 14px 40px; border-radius: 40px; border: none; background: #4a7fc1; color: #fff; }
.big.gray { background: #999; }
#afterText { font-size: clamp(22px, 3.2vw, 34px); line-height: 1.7; max-width: 900px; text-align: center; margin: 8px 0 26px; }
#corner { position: absolute; left: 0; top: 0; width: 70px; height: 70px; z-index: 5; }
#admin { background: rgba(253, 248, 238, 0.98); z-index: 10; justify-content: flex-start; overflow-y: auto; }
#admin h2 { font-size: 20px; margin: 18px 0 8px; } #admin .row { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; }
#admin .opt { font: inherit; font-size: 17px; padding: 10px 16px; border-radius: 12px; border: 1px solid #aaa; background: #fff; }
#admin .opt[aria-pressed="true"] { background: #1d6fd6; color: #fff; border-color: #1d6fd6; }
#admin p { font-size: 14px; color: #555; max-width: 760px; line-height: 1.6; margin: 6px 0; }
#msg { font-size: 16px; color: #b00; min-height: 1.4em; }
#loading { position: fixed; inset: 0; z-index: 20; display: none; flex-direction: column; align-items: center; justify-content: center; gap: 14px;
  background: rgba(253, 248, 238, 0.94); font-size: 26px; font-weight: 700; }
#loading.on { display: flex; }
.spin { width: 56px; height: 56px; border-radius: 50%; border: 6px solid #eadfc8; border-top-color: #e08a2c; animation: spin 0.9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
#quizBtn { margin-top: 16px; width: 100%; max-width: 1080px; padding: 12px; flex-direction: row; justify-content: center; gap: 14px;
  background: #fff4d6; box-shadow: 0 4px 0 #e8cf8a, 0 6px 18px rgba(0,0,0,0.08); }
#quizBtn .ic { font-size: clamp(30px, 4vw, 44px); } #quizBtn .nm { font-size: clamp(22px, 3vw, 30px); }
#menu.kids4 #quizBtn { max-width: 860px; }
/* クイズのボタンを出すときは、iPad mini の横向き(744 px)に収まるように揺れのボタンを少し小さくする */
#menu.qon .lead { margin-bottom: 14px; } #menu.qon #grid { gap: 14px; } #menu.qon .card { padding: 12px 10px 12px; }
#menu.qon .card .ic { font-size: clamp(48px, 7.2vw, 78px); } #menu.qon #grid.n4 .card .ic { font-size: clamp(60px, 9.5vw, 96px); }
#menu.qon #quizBtn { padding: 8px; margin-top: 14px; } #menu.qon #quizBtn .ic { font-size: clamp(28px, 3.4vw, 36px); }
#menu.qon .foot { margin-top: 12px; } #msg:empty { display: none; }
/* こどもの組(ひらがなを空白で区切った言葉)は、空白の所だけで折り返す */
body.kids #afterText, body.kids .card .sb, body.kids #afterHead { word-break: keep-all; }
#askHead { font-size: clamp(28px, 4.4vw, 44px); font-weight: 700; margin: 0 0 18px; }
#choices .card { padding: 12px 10px; } #choices .card .ic { font-size: clamp(44px, 7vw, 72px); }
#choices.n4 .card .ic { font-size: clamp(56px, 9vw, 92px); }
#askBox { width: 100%; display: flex; flex-direction: column; align-items: center; transition: opacity 0.3s; }
#askBox.hold { pointer-events: none; opacity: 0.45; }
.btns { display: flex; gap: 16px; margin-top: 22px; }
#afterHead { font-size: clamp(30px, 5vw, 52px); font-weight: 700; margin: 0 0 6px; min-height: 0; }
#afterHead.ok { color: #c4471d; } #afterHead.ng { color: #4a7fc1; }
</style>
</head>
<body>
<div id="corner"></div>
<div id="loading"><div class="spin"></div><div>ページを読み直しています…</div><div style="font-size:16px;color:#666">しばらくお待ちください</div></div>
<section class="screen on" id="menu">
  <h1 id="title">ゆれを からだで かんじてみよう</h1>
  <p class="lead" id="lead">えを おして、いたに てを おいてね</p>
  <div id="grid"></div>
  <button class="card" id="quizBtn" type="button"><span class="ic">❓</span><span class="nm" id="quizName"></span></button>
  <p class="foot" id="foot">ゆれは かんじやすいように、つよく・はやく して あるよ。うすざんの まわりの「まんてん じしんけい」の きろくです。</p>
  <p id="msg"></p>
</section>
<section class="screen" id="play">
  <div id="playIcon"></div>
  <div id="playName"></div>
  <svg id="scene" viewBox="0 0 400 260" aria-hidden="true">
    <rect x="0" y="0" width="400" height="260" fill="#dff0fb"/>
    <g id="world">
      <rect x="-40" y="190" width="480" height="90" fill="#8bbf5a"/>
      <rect x="-40" y="190" width="480" height="8" fill="#6f9e45"/>
      <g id="house">
        <rect x="140" y="110" width="120" height="82" fill="#f6e3b4" stroke="#7a5a2e" stroke-width="4"/>
        <polygon points="128,114 200,58 272,114" fill="#d0583a" stroke="#7a5a2e" stroke-width="4" stroke-linejoin="round"/>
        <rect x="186" y="146" width="28" height="46" fill="#9a6b3a"/>
        <rect x="154" y="128" width="22" height="20" fill="#bfe3f5" stroke="#7a5a2e" stroke-width="3"/>
        <rect x="224" y="128" width="22" height="20" fill="#bfe3f5" stroke="#7a5a2e" stroke-width="3"/>
      </g>
      <g fill="#4e8a3a"><circle cx="70" cy="160" r="26"/><rect x="66" y="170" width="8" height="24" fill="#7a5a2e"/>
        <circle cx="335" cy="165" r="20"/><rect x="331" y="172" width="8" height="20" fill="#7a5a2e"/></g>
    </g>
  </svg>
  <div id="cue">からだで かんじてみよう</div>
  <div id="bar"><div></div></div>
  <div class="btns" style="margin-top:0"><button class="big" id="answerBtn" type="button"></button><button class="big gray" id="stopBtn" type="button">やめる</button></div>
</section>
<section class="screen" id="ask">
  <div id="askHead"></div>
  <div id="askBox"><div id="choices"></div>
  <div class="btns"><button class="big" id="againBtn" type="button"></button><button class="big gray" id="quitBtn" type="button"></button></div></div>
</section>
<section class="screen" id="after">
  <div id="afterHead"></div>
  <div id="afterIcon" style="font-size:72px"></div>
  <div id="afterText"></div>
  <div class="btns"><button class="big" id="nextBtn" type="button"></button><button class="big" id="backBtn" type="button"></button></div>
</section>
<section class="screen" id="admin">
  <h1 style="font-size:26px">係の人の設定</h1>
  <h2>出し方</h2><div class="row" id="optOut"></div>
  <p>混ぜる ... 振動と耳の音を混ぜて、振動スピーカー 1 つで鳴らします。左右に分ける ... アンプの右に振動スピーカー、左に小さなスピーカーをつなぎます。<br>音だけ ... 振動スピーカーを使わず、ふつうのスピーカーで、速めて聴きます(地震・発破は 20 倍速、遠くの地震は 40 倍速、列車・花火は 10 倍速)。耳の音の大きさは使いません。</p>
  <h2>耳の音の大きさ</h2><div class="row" id="optGain"></div>
  <h2>ボタン</h2><div class="row" id="optSet"></div>
  <h2>鳴っている間の画面</h2><div class="row" id="optView"></div>
  <h2>クイズのボタン</h2><div class="row" id="optQuiz"></div>
  <p>クイズ ... どれかの揺れがひとつ鳴り、どの揺れだったかをボタンで答えます(いまのボタンの組の中から選ぶ)。</p>
  <h2>ためしに鳴らす</h2><div class="row"><button class="opt" id="testBtn" type="button">うすざんの じしんを鳴らす</button></div>
  <h2>ページを新しくする</h2><div class="row"><button class="opt" id="reloadBtn" type="button">ページを読み直す</button></div>
  <p>サーバーのページを作り直したときに押します(ネットにつながっているとき)。ホーム画面のアイコンから開いたページは、閉じても前の画面のまま再開することがあり、そのままでは新しくなりません。つながっていないときは、取っておいたページのまま開きます。</p>
  <p id="offline"></p>
  <p>設定はページのアドレスに入ります(例: <code id="urlNow"></code>)。この設定のアドレスでホーム画面に追加しておくと、そのアイコンから同じ設定で開けます。<br>
  展示の間は「アクセスガイド」(設定 → アクセシビリティ → アクセスガイド)で、このページから出られないようにしてください。自動ロックは「なし」にしておきます。<br>
  音量は、アンプのつまみを振動に合わせて決め、iPad の音量は最大にしておきます。</p>
  <div class="row" style="margin-top:14px"><button class="big" id="closeAdmin" type="button">とじる</button></div>
</section>
<script>
const DATA = __DATA__;
const RATE = 16000, AMP = 0.7, HALF = 8, AFTER_SEC = 20;
const OPTS = {
  out: [["mix", "混ぜる(振動スピーカー 1 つ)"], ["lr", "左: 耳 / 右: 振動"], ["vib", "振動だけ"], ["ear", "音だけ(速めて聴く)"]],
  gain: [["1", "そのまま"], ["0.5", "1/2"], ["0.25", "1/4"], ["0.12", "1/8"]],
  set: [["all", "ぜんぶ(6 つ)"], ["kids", "こども(4 つ)"]],
  view: [["calm", "なにも出さない"], ["shake", "ゆれる絵"]],
  quiz: [["1", "出す"], ["0", "出さない"]],
};
// 画面の言葉: こども(ひらがな)/ぜんぶ(中学生以上向け)
const WORDS = {
  kids: { title: "ゆれを からだで かんじてみよう", lead: "えを おして、いたに てを おいてね", cue: "からだで かんじてみよう",
    foot: "ゆれは かんじやすいように、つよく・はやく して あるよ。うすざんの まわりの「まんてん じしんけい」の きろくです。",
    quiz: "どの ゆれかな？ クイズ", qname: "どの ゆれかな？", answer: "こたえる", ask: "どれだと おもう？", again: "もういちど", quit: "やめる",
    ok: "あたり！", ng: "ざんねん！ こたえは「%」", next: "つぎの もんだい", back: "もどる" },
  all: { title: "揺れを体で感じてみよう", lead: "ボタンを押して、板に手を置いてください", cue: "体で感じてみよう",
    foot: "有珠山のまわりの「満点地震計」の記録です。体で感じやすいように、揺れを強め、地震・発破・花火は速めています。",
    quiz: "どの揺れかな？ クイズ", qname: "どの揺れかな？", answer: "答える", ask: "どれだと思いますか？", again: "もう一度", quit: "やめる",
    ok: "正解！", ng: "残念！ 正解は「%」", next: "次の問題", back: "もどる" },
};
const words = () => WORDS[cfg.set];
const txt = w => cfg.set === "kids" ? w : w.all;     // 揺れごとの名前・ひとこと・説明
const q = new URLSearchParams(location.search);
const pick = (k, d) => OPTS[k].some(o => o[0] === q.get(k)) ? q.get(k) : d;
const cfg = { out: pick("out", "mix"), gain: pick("gain", "1"), set: pick("set", "all"), view: pick("view", "calm"), quiz: pick("quiz", "1") };
const el = new Audio(); let url = "", raf = 0, cur = null, afterTimer = 0;
let quiz = null, lastQuiz = "";     // クイズで鳴らしている揺れ(答えるまで名前を出さない)と、前の問題の答え
const ASK_SEC = 60, HOLD_MS = 1200;     // 答えの画面で、鳴り終わってから押せるようになるまで [ms]
let holdTimer = 0;
const cache = new Map();

function decode(pcm) { const b = Uint8Array.from(atob(pcm), c => c.charCodeAt(0)); return new Int16Array(b.buffer); }
// 帯域を制限した補間(窓をかけた sinc)で、speed 倍の速さの RATE の波形にする(いちばん大きい所を 1 に)
function resample(src, speed, rate) {
  const m = src.length, r = (rate || DATA.waveRate) / RATE * speed, n = Math.floor((m - 1) / r), x = new Float32Array(n);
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
// 鳴らす音(出し方・耳の大きさごとに作って取っておく)
function sound(w) {
  const key = `${w.id}|${cfg.out}|${cfg.gain}`;
  if (cache.has(key)) return cache.get(key);
  if (cfg.out === "ear") {
    const e = resample(decode(w.plain || w.vib), w.ref, w.rate), u = URL.createObjectURL(stereoWav(e, e));
    cache.set(key, u);
    return u;
  }
  const v = resample(decode(w.vib), w.speed, w.rate);
  let blob;
  if (cfg.out === "vib") blob = stereoWav(v, v);
  else {
    const e = resample(decode(w.ear), w.speed, w.rate), g = +cfg.gain;
    for (let k = 0; k < e.length; k++) e[k] *= g;
    if (cfg.out === "lr") blob = stereoWav(e, v);
    else {     // 混ぜる: 振動 + 耳。いちばん大きい所を 1 にする
      const n = Math.min(v.length, e.length), m = new Float32Array(n);
      let pk = 0;
      for (let k = 0; k < n; k++) { m[k] = v[k] + e[k]; pk = Math.max(pk, Math.abs(m[k])); }
      if (pk > 0) for (let k = 0; k < n; k++) m[k] /= pk;
      blob = stereoWav(m, m);
    }
  }
  const u = URL.createObjectURL(blob);
  cache.set(key, u);
  return u;
}
function clearCache() { for (const u of cache.values()) URL.revokeObjectURL(u); cache.clear(); }
// 読みこんだあと、手の空いた時に音を作っておく(押してすぐ鳴るように)
function warm() {
  const todo = waves().filter(w => !cache.has(`${w.id}|${cfg.out}|${cfg.gain}`));
  if (todo.length) setTimeout(() => { sound(todo[0]); warm(); }, 50);
}
const waves = () => DATA.waves.filter(w => cfg.set === "all" || w.kids);

// 絵: 絵文字はそのまま、有珠山だけはこのページの中の SVG
function setIcon(e, icon) { if (icon.startsWith("<svg")) e.innerHTML = icon; else e.textContent = icon; }
function show(id) { for (const s of document.querySelectorAll(".screen")) s.classList.toggle("on", s.id === id); }
// 揺れのボタンを並べる(はじめの画面と、クイズの答えの画面)
function cards(grid, list, onClick, sub) {
  grid.className = "n" + (list.length > 4 ? 6 : 4); grid.innerHTML = "";
  for (const w of list) {
    const b = document.createElement("button"); b.type = "button"; b.className = "card";
    b.innerHTML = `<span class="ic"></span><span class="nm"></span>` + (sub ? `<span class="sb"></span>` : "");
    setIcon(b.querySelector(".ic"), w.icon); b.querySelector(".nm").textContent = txt(w).name;
    if (sub) b.querySelector(".sb").textContent = txt(w).sub;
    b.addEventListener("click", () => onClick(w));
    grid.append(b);
  }
}
function menu() {
  quiz = null;
  const list = waves();
  cards(document.getElementById("grid"), list, play, true);
  document.getElementById("quizBtn").style.display = cfg.quiz === "1" ? "" : "none";
  document.getElementById("menu").classList.toggle("kids4", list.length <= 4);
  document.getElementById("menu").classList.toggle("qon", cfg.quiz === "1");
  document.body.classList.toggle("kids", cfg.set === "kids");
  document.getElementById("play").classList.toggle("shake", cfg.view === "shake");
  const t = words();
  for (const k of ["title", "lead", "foot", "cue"]) document.getElementById(k).textContent = t[k];
  document.getElementById("quizName").textContent = t.quiz;
  document.title = t.title;
  show("menu");
}
function stopSound() { el.pause(); cancelAnimationFrame(raf); cur = null; move(0); }
function back() { clearTimeout(afterTimer); stopSound(); menu(); }
async function play(w) {
  stopSound(); clearTimeout(afterTimer);
  el.src = SILENCE; el.play().catch(() => {});     // iPad で、準備のあとに鳴らせるように、押したその場で無音を鳴らしておく
  setIcon(document.getElementById("playIcon"), quiz ? "❓" : w.icon);
  document.getElementById("playName").textContent = quiz ? words().qname : txt(w).name;
  const ab = document.getElementById("answerBtn");     // クイズで、とちゅうで分かったときに答える
  ab.style.display = quiz ? "" : "none"; ab.textContent = words().answer;
  document.querySelector("#bar > div").style.width = "0";
  show("play");
  await new Promise(r => requestAnimationFrame(() => setTimeout(r, 0)));
  el.src = sound(w); cur = w;
  try { await el.play(); } catch (e) {
    if (cur !== w || e.name === "AbortError") return;     // 鳴り始める前に「やめる」などで止めたとき
    document.getElementById("msg").textContent = "鳴らせませんでした: " + e.message; back(); return;
  }
  const tick = () => {
    if (cur !== w) return;
    const t = el.currentTime, d = el.duration || 1;
    document.querySelector("#bar > div").style.width = `${Math.min(100, t / d * 100)}%`;
    if (cfg.view === "shake") {
      const a = w.env[Math.min(w.env.length - 1, Math.floor(t * (cfg.out === "ear" ? w.ref : w.speed) / DATA.frame))] || 0;
      move(Math.pow(a, 0.6));
    }
    if (el.ended) { done(w); return; }
    raf = requestAnimationFrame(tick);
  };
  tick();
}
// ゆれる絵: 強さ a(0〜1)で、地面と家を上下左右に少しずつ動かす
function move(a) {
  const dx = (Math.random() * 2 - 1) * 14 * a, dy = (Math.random() * 2 - 1) * 10 * a, r = (Math.random() * 2 - 1) * 2.5 * a;
  document.getElementById("world").setAttribute("transform", `translate(${dx.toFixed(1)} ${dy.toFixed(1)})`);
  document.getElementById("house").setAttribute("transform", `rotate(${r.toFixed(2)} 200 192)`);
}
function done(w) {
  stopSound();
  if (quiz) { ask(true); return; }
  after(w, "", "");
}
// 鳴ったあとの説明。クイズのときは、あたりか、こたえを上に出し、「つぎの もんだい」も出す
function after(w, head, cls) {
  const h = document.getElementById("afterHead"); h.textContent = head; h.className = cls;
  setIcon(document.getElementById("afterIcon"), w.icon);
  document.getElementById("afterText").textContent = txt(w).after;
  document.getElementById("nextBtn").style.display = cls ? "" : "none";
  document.getElementById("nextBtn").textContent = words().next; document.getElementById("backBtn").textContent = words().back;
  show("after");
  afterTimer = setTimeout(back, AFTER_SEC * 1000);
}
// クイズ: いまの組の中から、前の問題と違う揺れをひとつ選んで鳴らす
function startQuiz() {
  const list = waves(), pool = list.length > 1 ? list.filter(w => w.id !== lastQuiz) : list;
  quiz = pool[Math.floor(Math.random() * pool.length)]; lastQuiz = quiz.id;
  play(quiz);
}
// 鳴り終わってひとりでに出たとき(auto)は、「答える」を押そうとした指が答えのボタンに当たらないように、少しの間 押せなくする
function ask(auto) {
  const t = words(), box = document.getElementById("askBox");
  document.getElementById("askHead").textContent = t.ask;
  document.getElementById("againBtn").textContent = t.again; document.getElementById("quitBtn").textContent = t.quit;
  cards(document.getElementById("choices"), waves(), answer, false);
  clearTimeout(holdTimer);
  box.classList.toggle("hold", !!auto);
  if (auto) holdTimer = setTimeout(() => box.classList.remove("hold"), HOLD_MS);
  show("ask");
  afterTimer = setTimeout(back, ASK_SEC * 1000);
}
function answer(w) {
  clearTimeout(afterTimer);
  const a = quiz, ok = w.id === a.id;
  quiz = null;
  after(a, ok ? words().ok : words().ng.replace("%", txt(a).name), ok ? "ok" : "ng");
}
document.getElementById("stopBtn").addEventListener("click", back);
document.getElementById("backBtn").addEventListener("click", back);
document.getElementById("quizBtn").addEventListener("click", startQuiz);
document.getElementById("nextBtn").addEventListener("click", () => { clearTimeout(afterTimer); startQuiz(); });
document.getElementById("againBtn").addEventListener("click", () => { clearTimeout(afterTimer); play(quiz); });
document.getElementById("quitBtn").addEventListener("click", back);
document.getElementById("answerBtn").addEventListener("click", () => { if (quiz) { stopSound(); ask(); } });

// 係の人の設定: 左上の隅を 3 秒押すと開く
let pressTimer = 0;
const corner = document.getElementById("corner");
corner.addEventListener("pointerdown", e => { e.preventDefault(); pressTimer = setTimeout(openAdmin, 3000); });
for (const ev of ["pointerup", "pointercancel", "pointerleave"]) corner.addEventListener(ev, () => clearTimeout(pressTimer));
function setUrl() {
  const p = new URLSearchParams(cfg);
  history.replaceState(null, "", "?" + p.toString());
  document.getElementById("urlNow").textContent = "?" + p.toString();
}
function opts(id, key) {
  const box = document.getElementById(id); box.innerHTML = "";
  for (const [v, label] of OPTS[key]) {
    const b = document.createElement("button"); b.type = "button"; b.className = "opt"; b.textContent = label;
    b.setAttribute("aria-pressed", cfg[key] === v);
    b.addEventListener("click", () => {
      cfg[key] = v; for (const o of box.children) o.setAttribute("aria-pressed", o === b);
      if (key === "out" || key === "gain") clearCache();
      setUrl();
    });
    box.append(b);
  }
}
function openAdmin() {
  back();
  opts("optOut", "out"); opts("optGain", "gain"); opts("optSet", "set"); opts("optView", "view"); opts("optQuiz", "quiz"); setUrl();
  document.getElementById("offline").textContent = navigator.serviceWorker && navigator.serviceWorker.controller
    ? "オフライン: このページは取っておいてあるので、ネットにつながらなくても開けます。"
    : "オフライン: まだ取っておいてありません(https のサーバーで一度開いたあと、もう一度開くと取っておかれます)。";
  show("admin");
}
document.getElementById("closeAdmin").addEventListener("click", () => { menu(); warm(); });
document.getElementById("testBtn").addEventListener("click", () => play(DATA.waves[0]));
// 読み直す: ページが大きく(約 1.7 MB)しばらくかかるので、押したことが分かるように、すぐにボタンと画面に「読み直しています」を出す
document.getElementById("reloadBtn").addEventListener("click", e => {
  e.currentTarget.disabled = true; e.currentTarget.textContent = "読み直しています…";
  document.getElementById("loading").classList.add("on");
  requestAnimationFrame(() => requestAnimationFrame(() => location.reload()));
});
// オフラインでも開けるようにする(https か localhost のとき)
if ("serviceWorker" in navigator && isSecureContext) navigator.serviceWorker.register(__SW__, { scope: __SCOPE__ }).catch(() => {});
menu();
warm();
</script>
</body>
</html>
"""


def main(argv=None):
  ap = argparse.ArgumentParser(description="揺れを体で感じる展示のページ(iPad 用)を書き出す")
  ap.add_argument("--page", default=str(PAGE), help="波形のページ(quake_wave_view.py が書いたもの)")
  ap.add_argument("--compare", default=str(sp.COMPARE), help="揺れを比べるページ(shake_compare.py が書いたもの)")
  ap.add_argument("-o", "--out", default=str(OUT))
  args = ap.parse_args(argv)
  out = Path(args.out)
  out.parent.mkdir(parents=True, exist_ok=True)
  sw = out.parent / (out.stem + "_sw.js")
  text = build(args.page, args.compare, sw=sw.name)
  out.write_text(text, encoding="utf-8")
  sw.write_text(service_worker(out.name, hashlib.sha1(text.encode()).hexdigest()[:10]), encoding="utf-8")
  print(f"{out} を書きました({out.stat().st_size / 1000:.0f} KB)。オフライン用: {sw.name}(ページと同じ所に上げる)")


if __name__ == "__main__":
  main()
