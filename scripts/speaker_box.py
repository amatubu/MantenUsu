# speaker_box.py
# FOSTEX P1000K(10 cm フルレンジ)を、前の板の内側から付ける小さな閉じた箱(3D プリント用。TODO 62 の耳の音のスピーカー)
#   前の窓の格子は、地震の波形 1 本の形の太い桟にする(有珠山の地震 M1.2 の北大の上下動。揺れ始めの 1.5 秒前から 12.5 秒を窓の幅
#   いっぱいに。静かな所から急に大きくなり、おさまっていく形。上下の振れは 0.85 乗で少しだけ縮め、1.5 mm ごとの最大と最小を交互に
#   つないだ線にする)。記録紙のような格子(縦の線は揺れ始めから 2 秒ごと、横の線は 15 mm ごと。格子の厚さいっぱい。浮く所が無いように)
#   で支える。波形は前の面に色を変えて刷る(AMS のモディファイア)
#   形は立方体に近く、3 つの寸法を少しずつ変える(箱の中の響きが重ならないように)
#   部品は 2 つ: 箱(前の板・格子・まわりの壁が 1 つ。前を下にして刷る)と、後ろのふた(差し込む縁つき)
#   ユニットは後ろの口から入れ、前の板の裏(浅いくぼみで位置を合わせる)に 4×8 のタッピングネジで留める(ネジは表に出ない)
#   ふたは、縁を箱の口に差し込み、箱の側面から 4 本のタッピングネジで留める。ケーブルはふたの穴から出す
#   寸法はユニットの取扱説明書(外形 107 mm 角、取り付け穴 4-φ5 が φ116 の円の上、コーンの縁 φ93.2、奥行き 48.2 mm)
#   中の容量は約 1.85 L(ふたの縁とユニットの分を引いた見込み)。耳の音(100 Hz より上)には十分
# 使い方: python3 scripts/speaker_box.py(batch_plots/speaker_box/ に STL 2 つと図を書く)。形を変えるときは、下の数字を変える
import math
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, Manifold, OpType

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "batch_plots/speaker_box"
IN_W, IN_H = 135.0, 125.0   # 中の幅・高さ(ユニットの 107 mm 角が口から入る)
WALL = 4.0          # まわりの壁
OUT_W, OUT_H = IN_W + 2 * WALL, IN_H + 2 * WALL
GRILLE = 3.0        # 前の格子の厚さ(子どもが押しても曲がらないように)
BAFFLE = 8.0        # 前の板の厚さ(格子の後ろ)
FRONT = GRILLE + BAFFLE
DEPTH = 120.0       # 中の奥行き(前の板の裏から、ふたの面まで)
BACK = FRONT + DEPTH
WINDOW = 95.0       # 前の窓(コーンの縁 φ93.2 より少し大きく)
POCKET = 108.0      # ユニットの枠を受けるくぼみ(107 mm 角 + すき間)
POCKET_D = 1.0
PCD = 116.0         # ユニットの取り付け穴の円
PILOT = 3.4         # 4 mm のタッピングネジの下穴
PILOT_D = 6.0       # 下穴の深さ(格子の側に 2 mm 残す)
STATION = "Hokudai" # 波形の拠点(揺れ始めが急で、そのあとおさまっていく形がいちばんはっきりしている)
WAVE_LEAD, WAVE_LEN = 1.5, 12.5   # 揺れ始めの何秒前から、何秒を窓の幅に入れるか
MARGIN = 2.0        # 窓の左右の端から、波形の初めと終わりまで
SWING_MM = 34.0     # いちばん大きい振れ [mm](窓の半径 47.5 mm。円の外は切れる)
POWER = 0.85        # 上下の振れを何乗で縮めるか(1 で本当の比。少しだけ縮めて、おさまっていく所も見せる)
NOISE = 0.03        # これより小さい振れ(最大に対する割合)は 0 にする(揺れ始めの前の雑音)
LINE = 2.2          # 波形の桟の太さ
BIN = 1.5           # 波形を何 mm ごとの最大・最小にするか(細かすぎると刷れない)
INLAY_W = 0.45      # 色を変えて刷る細かい波形の線の太さ(AMS 用のモディファイアの STL。ノズル 0.4 mm で 1 本の線)
INLAY_T = 0.4       # その厚さ(前の面から。前を下にして刷るので、初めの 2 層)
INLAY_BIN = 1.5     # 色の波形を何 mm ごとの最大・最小にするか。BIN と同じなら桟のまん中の線(桟の形は変わらない)。
                    # BIN より細かく(0.9 など)すると、色の線が桟からはみ出さないように桟を太らせるので、桟がつながって帯のようになる
RIM = 0.35          # 細かくしたときに、色の線のまわりに残す桟のふち
GRID_Y = 15.0       # 裏の記録紙のような格子の横の線の間隔 [mm](縦の線は 2 秒ごと)。太さ 1.4 mm、格子の厚さいっぱい
COMPARE = HERE.parent / "batch_plots/quiz/compare.html"
LID = 5.0           # ふたの板の厚さ
LIP_H, LIP_T = 12.0, 6.0     # ふたの差し込む縁の高さ・厚さ
FIT = 0.2           # 差し込みのすき間(片側)
SIDE_HOLE = 4.5     # 側面のネジの通し穴
CABLE = 6.0         # ケーブルの穴
SEG = 128


def box(x0, y0, z0, x1, y1, z1):
  return Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def cyl(d, z0, z1, x=0.0, y=0.0):
  return Manifold.cylinder(z1 - z0, d / 2, d / 2, SEG).translate([x, y, z0])


def xcyl(d, x0, x1, y, z):   # x の向きの円柱
  return Manifold.cylinder(x1 - x0, d / 2, d / 2, 48).rotate([0, 90, 0]).translate([x0, y, z])


def ycyl(d, y0, y1, x, z):   # y の向きの円柱
  return Manifold.cylinder(y1 - y0, d / 2, d / 2, 48).rotate([-90, 0, 0]).translate([x, y0, z])


SCREW_Z = BACK - LIP_H / 2     # 側面のネジの高さ(縁のまん中)


# 波形の線([(x, y)...]、x・y は mm。窓の中心が 0)と、時間の目盛り(揺れ始めからの秒ごとの x)。有珠山の地震 M1.2(2026-05-20)の
# 北大の上下動(比べるページのテーマ 2 の最初の段。2〜30 Hz)。揺れ始めの WAVE_LEAD 秒前から WAVE_LEN 秒を、窓の幅いっぱいに。
# bin mm ごとの最大と最小を交互につなぐ
def wave_line(bin=BIN):
  import json
  import speaker_test as sp
  from quake_wave_view import decode_samples
  meta, blocks = sp.load_compare(COMPARE)
  th = next(t for t in meta["themes"] if t["no"] == 2)
  rate = th["rate"]
  v = sp.filtered(decode_samples(json.loads(blocks["2_0"])[STATION]["U"]["d"]).astype(float), rate, (2.0, 30.0))
  on = int(np.argmax(np.abs(v) > 0.1 * np.abs(v).max()))
  seg = v[on - int(WAVE_LEAD * rate):on + int((WAVE_LEN - WAVE_LEAD) * rate)]
  a = np.abs(seg / np.abs(seg).max())
  x = np.sign(seg) * (np.maximum(a - NOISE, 0) / (1 - NOISE)) ** POWER
  n_end = len(x) // 8
  x[-n_end:] *= np.cos(np.linspace(0, np.pi / 2, n_end)) ** 2      # 終わりの 1/8 を絞り、右端の線へなめらかにつなぐ
  width = WINDOW - 2 * MARGIN
  nb = int(width / bin)
  edges = np.linspace(0, len(x), nb + 1).astype(int)
  ys = [(x[e0:e1].max() if j % 2 == 0 else x[e0:e1].min()) for j, (e0, e1) in enumerate(zip(edges[:-1], edges[1:]))]
  xs = -width / 2 + (np.arange(nb) + 0.5) * width / nb
  pts = [(-WINDOW / 2 - 2, 0.0)] + [(xx, SWING_MM * yy) for xx, yy in zip(xs, ys)] + [(WINDOW / 2 + 2, 0.0)]
  sec = width / WAVE_LEN
  ticks = [-width / 2 + (WAVE_LEAD + k) * sec for k in range(-int(WAVE_LEAD), int(WAVE_LEN - WAVE_LEAD) + 1)]
  if bin == BIN:
    print(f"{STATION}: {WAVE_LEN:.0f} 秒を {width:.0f} mm に({sec:.1f} mm/秒)。揺れ始めは x = {-width / 2 + WAVE_LEAD * sec:.1f} mm")
  return pts, ticks


def thick_line(pts, w):   # 折れ線を太さ w の帯にする
  r, ang = w / 2, np.linspace(0, 2 * np.pi, 10, endpoint=False)
  ring = np.column_stack([np.cos(ang), np.sin(ang)]) * r
  caps = [CrossSection.hull_points(np.vstack([ring + p0, ring + p1]).tolist()) for p0, p1 in zip(pts[:-1], pts[1:])]
  return CrossSection.batch_boolean(caps, OpType.Add)


def inlay_shape():   # 色を変えて刷る細かい波形(窓の中だけ)
  return thick_line(np.array(wave_line(INLAY_BIN)[0]), INLAY_W) ^ CrossSection.circle(WINDOW / 2 - 0.3, SEG)


def make_inlay():    # AMS のモディファイアの STL(前の面から INLAY_T の厚さ)
  return Manifold.extrude(inlay_shape(), INLAY_T)


def make_body():
  hw, hh = OUT_W / 2, OUT_H / 2
  b = box(-hw, -hh, 0, hw, hh, BACK)
  b -= box(-IN_W / 2, -IN_H / 2, FRONT, IN_W / 2, IN_H / 2, BACK + 1)          # 中
  b -= box(-POCKET / 2, -POCKET / 2, FRONT - POCKET_D, POCKET / 2, POCKET / 2, FRONT + 0.01)   # 枠のくぼみ
  b -= cyl(WINDOW, -1, FRONT)                                                     # 窓
  # 格子: 地震の波形の形の桟(窓の円で切る)と、裏の縦の桟
  circle = CrossSection.circle(WINDOW / 2 + 0.5, SEG)
  pts, ticks = wave_line()
  bars = thick_line(np.array(pts), LINE)
  if INLAY_BIN != BIN:
    bars += thick_line(np.array(wave_line(INLAY_BIN)[0]), INLAY_W + 2 * RIM)
  bars ^= circle
  b += Manifold.extrude(bars, GRILLE)
  # 記録紙のような格子(前を下にして刷るので、浮く所が無いように格子の厚さいっぱい): 縦の線は揺れ始めから 2 秒ごと、横の線は GRID_Y ごと
  lines = [CrossSection.square([1.4, WINDOW + 2]).translate([x - 0.7, -WINDOW / 2 - 1]) for x in ticks[::2]]
  n = int(WINDOW / 2 / GRID_Y)
  lines += [CrossSection.square([WINDOW + 2, 1.4]).translate([-WINDOW / 2 - 1, k * GRID_Y - 0.7]) for k in range(-n, n + 1) if k]
  grid = CrossSection.batch_boolean(lines, OpType.Add) ^ circle
  b += Manifold.extrude(grid, GRILLE)
  # ユニットの下穴(前の板の裏から)
  r = PCD / 2 / math.sqrt(2)
  for sx in (-1, 1):
    for sy in (-1, 1):
      b -= cyl(PILOT, FRONT - POCKET_D - PILOT_D, FRONT, sx * r, sy * r)
  # ふたを留める側面の通し穴(4 面のまん中)
  b -= xcyl(SIDE_HOLE, -hw - 1, -IN_W / 2 + 1, 0, SCREW_Z) + xcyl(SIDE_HOLE, IN_W / 2 - 1, hw + 1, 0, SCREW_Z)
  b -= ycyl(SIDE_HOLE, -hh - 1, -IN_H / 2 + 1, 0, SCREW_Z) + ycyl(SIDE_HOLE, IN_H / 2 - 1, hh + 1, 0, SCREW_Z)
  return b


def make_lid():
  # 板を下(z=0)、差し込む縁を上にして刷る形。組むときは裏返して箱の口に差し込む
  hw, hh = OUT_W / 2, OUT_H / 2
  ow, oh = IN_W / 2 - FIT, IN_H / 2 - FIT
  iw, ih = ow - LIP_T, oh - LIP_T
  lid = box(-hw, -hh, 0, hw, hh, LID)
  lid += box(-ow, -oh, LID, ow, oh, LID + LIP_H) - box(-iw, -ih, LID - 1, iw, ih, LID + LIP_H + 1)
  z = LID + LIP_H / 2                                                            # 側面のネジの高さ(縁のまん中)
  lid -= xcyl(PILOT, -ow - 1, -iw + 1, 0, z) + xcyl(PILOT, iw - 1, ow + 1, 0, z)
  lid -= ycyl(PILOT, -oh - 1, -ih + 1, 0, z) + ycyl(PILOT, ih - 1, oh + 1, 0, z)
  lid -= cyl(CABLE, -1, LID + 1, 30, -30)                                        # ケーブルの穴
  return lid


def make_unit():   # 図のためのユニットのおおまかな形(前の板の裏から後ろへ)
  z = FRONT
  u = box(-53.5, -53.5, z, 53.5, 53.5, z + 1.8)
  u += Manifold.cylinder(24.0, 46.6, 32.5, SEG).translate([0, 0, z + 1.8])
  u += cyl(65, z + 25.8, z + 48.2)
  return u


def write_stl(m, path):
  mesh = m.to_mesh()
  v = np.asarray(mesh.vert_properties)[:, :3]
  t = np.asarray(mesh.tri_verts)
  tri = v[t]
  n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
  n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
  data = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
  data["n"], data["v"] = n, tri
  with open(path, "wb") as f:
    f.write(b"p1000k box".ljust(80, b" "))
    f.write(np.uint32(len(t)).tobytes())
    f.write(data.tobytes())


def polys(cs):
  return [np.asarray(q) for q in cs.to_polygons()]


def fill(ax, cs, color, edge="#333333"):
  from matplotlib.path import Path as MPath
  from matplotlib.patches import PathPatch
  ps = polys(cs)
  if not ps:
    return
  verts = np.concatenate([np.vstack([q, q[:1]]) for q in ps])
  codes = np.concatenate([[MPath.MOVETO] + [MPath.LINETO] * (len(q) - 1) + [MPath.CLOSEPOLY] for q in ps])
  ax.add_patch(PathPatch(MPath(verts, codes), facecolor=color, edgecolor=edge, lw=0.6))


def side_slice(m, x):   # x = 一定の面で切った断面(横軸 z、縦軸 y)
  return m.translate([-x, 0, 0]).rotate([0, 90, 0]).slice(0.0)


def figures(body, lid_on, unit, path):
  import matplotlib
  matplotlib.use("Agg")
  import matplotlib.pyplot as plt
  plt.rcParams["font.family"] = ["Hiragino Sans", "sans-serif"]
  fig, axs = plt.subplots(1, 3, figsize=(15, 5.6), dpi=130, gridspec_kw={"width_ratios": [1, 1, 1.45]})
  ax = axs[0]
  fill(ax, body.slice(GRILLE * 0.75), "#d9d4c7")
  fill(ax, body.slice(GRILLE * 0.25), "#d9d4c7")
  for q in polys(body.slice(FRONT - POCKET_D - 1.0)):
    ax.plot(*np.vstack([q, q[:1]]).T, color="#c0392b", lw=0.8, ls="--")
  fill(ax, inlay_shape(), "#1f4e9c", edge="none")
  ax.set_title("前から見た所(格子)\n赤の破線: 窓とユニットのネジ穴。青: 色を変える波形\n細い格子は記録紙の線(縦は 2 秒ごと)", fontsize=10)
  ax = axs[1]
  fill(ax, make_lid().slice(1.0), "#b9c7d9")
  fill(ax, make_lid().slice(LID + 1.0), "#8fa3bf")
  ax.set_title("ふた(内側から見た所)\n濃い色: 差し込む縁・小さな穴: ケーブル", fontsize=10)
  ax = axs[2]
  for m, c in ((body, "#d9d4c7"), (lid_on, "#b9c7d9"), (unit, "#666666")):
    cs = side_slice(m, 30.0)
    q = polys(cs)
    if q:
      fill(ax, CrossSection([np.column_stack([-a[:, 1], a[:, 0]]) for a in q]) if False else cs, c)
  ax.set_title("横から見た断面(x = 30 mm で切る。ネジ穴を通らない所)\n左が前(格子)、右が後ろ(ふた)。青い L 字がふた(縁は箱の口の内側に差し込む)", fontsize=10)
  for a in axs:
    a.set_aspect("equal"); a.autoscale_view(); a.margins(0.06)
    a.tick_params(labelsize=8)
  axs[2].set_xlabel("前からの距離 [mm]", fontsize=9)
  fig.tight_layout(); fig.savefig(path); plt.close(fig)


def main():
  body, lid, unit = make_body(), make_lid(), make_unit()
  OUT.mkdir(parents=True, exist_ok=True)
  write_stl(body, OUT / "p1000k_box_body.stl")
  write_stl(lid, OUT / "p1000k_box_lid.stl")
  inlay = make_inlay()
  write_stl(inlay, OUT / "p1000k_box_wave_color.stl")
  out = (inlay - body).volume()
  print(f"色の波形: {inlay.volume():.0f} mm3、桟からはみ出す分 {out:.3f} mm3")
  # 組んだ形(ふたは裏返して口に差し込む)
  lid_on = lid.rotate([180, 0, 0]).translate([0, 0, BACK + LID])
  figures(body, lid_on, unit, OUT / "p1000k_box.png")
  vol = (IN_W * IN_H * DEPTH - ((IN_W - 2 * FIT) * (IN_H - 2 * FIT) - (IN_W - 2 * FIT - 2 * LIP_T) * (IN_H - 2 * FIT - 2 * LIP_T)) * LIP_H) / 1e6
  print(f"外形 {OUT_W:.0f} × {OUT_H:.0f} × {BACK + LID:.0f} mm、中の容量 約 {vol:.2f} L(ユニットの分を引く前)")
  print("体積の確認:", f"箱 {body.volume() / 1000:.0f} cm3、ふた {lid.volume() / 1000:.0f} cm3")


if __name__ == "__main__":
  main()
