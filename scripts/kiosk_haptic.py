# kiosk_haptic.py
# 揺れを体で感じる展示(shake_kiosk.py)の 6 つの揺れを、iPhone の振動のファイル(AHAP)にする(TODO 58・62。試し用)
#   展示で振動スピーカーに流す波形(振動)から揺れの大きさの移り変わり(包絡線)を求め、展示と同じ速さ(有珠山の地震・発破 4 倍速、
#   遠くの地震 2 倍速、列車 そのまま、花火 10 倍速)で鳴らす強さの並びにする。iPhone の振動は高さが決まっていて強さだけが変わるので、
#   振動スピーカーのような揺れの高さ(列車のリズムの細かさなど)は出ない
#   強さ: 包絡線(0.3 秒の最大を 0.1 秒でならす。花火の振動の波は速める前で 4 Hz なので、その 1 周期より長く)から、
#   静かな所(下から 2 割の所)を引いて最大で割り、0.6 乗(小さな揺れも感じられるように)
#   書き出し: batch_plots/haptic_kiosk/<id>_kukkiri.ahap・_yawaraka.ahap と、鳴らし方のページ(index.html。phone_shake.py と同じ形)
# 使い方: ../venv/bin/python3 scripts/kiosk_haptic.py [-o batch_plots/haptic_kiosk]
import argparse
import base64
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d

import shake_kiosk as sk
from haptic_export import FADE, SHARPNESS, ahap, step_events
from phone_shake import index_html

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "batch_plots/haptic_kiosk"
GAMMA = 0.6
PAGE = ("満点地震計の揺れを振動で感じる",
        "揺れを体で感じる展示(振動スピーカー)の 6 つの揺れを、iPhone の振動で感じるためのファイルです。"
        "展示と同じ速さで再生します(有珠山の地震・発破は 4 倍速、遠くの地震は 2 倍速、列車はそのまま、花火は 10 倍速)。",
        "強さは揺れごとにいちばん大きい所を最大にしています(小さな揺れも感じられるように、強弱の差を縮めています)。"
        "iPhone の振動は強さだけが変わるので、振動スピーカーとは感じ方が違います。")


def pcm(s):
  return np.frombuffer(base64.b64decode(s), "<i2").astype(float) / 32767

# 展示の揺れ 1 つ(kiosk_data の waves の 1 つ)の強さ。戻り値 ... (鳴らすときの時刻, 強さ 0〜1, 鳴らす長さ [秒])
def levels(wave, wave_rate):
  rate = wave.get("rate", wave_rate)
  x = pcm(wave["vib"])
  e = uniform_filter1d(maximum_filter1d(np.abs(x), max(1, int(0.3 * rate))), max(1, int(0.1 * rate)))
  floor = float(np.percentile(e, 20))
  v = np.clip((e - floor) / (e.max() - floor), 0, 1) ** GAMMA
  length = len(x) / rate / wave["speed"]
  times = np.arange(len(x)) / rate / wave["speed"]
  return times, v * np.clip((length - times) / FADE, 0, 1), length

def write_haptic(data, out):
  out = Path(out)
  out.mkdir(parents=True, exist_ok=True)
  rows = []
  for w in data["waves"]:
    times, vals, length = levels(w, data["waveRate"])
    name, sub = w["all"]["name"], w["all"]["sub"].replace("\n", "・")
    speed = "そのままの速さ" if w["speed"] == 1 else f"{w['speed']} 倍速"
    desc = f"{name}({w['time']}。展示の振動と同じ {speed})"
    for kind, sharp in SHARPNESS.items():
      pattern = step_events(times, vals, length, sharpness=sharp)
      (out / f"{w['id']}_{kind}.ahap").write_text(json.dumps(ahap(pattern, desc), ensure_ascii=False, indent=1), encoding="utf-8")
    rows.append((name, f"{sub}\n{speed}・{length:.0f} 秒", w["id"]))
    print(f"{w['id']}: 振動 {len(pattern)} 個、{length:.1f} 秒")
  (out / "index.html").write_text(index_html(rows, PAGE), encoding="utf-8")
  print(f"{len(rows)} 件と一覧(index.html)を {out} に書きました")


def main(argv=None):
  ap = argparse.ArgumentParser(description="揺れを体で感じる展示の 6 つの揺れを、iPhone の振動のファイル(AHAP)にする")
  ap.add_argument("-o", "--out", default=str(OUT_DIR), help=f"書き出し先(既定 {OUT_DIR.relative_to(ROOT)})")
  args = ap.parse_args(argv)
  write_haptic(sk.kiosk_data(), args.out)


if __name__ == "__main__":
  main()
