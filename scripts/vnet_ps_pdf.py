# vnet_ps_pdf.py
# 防災科研の V-net のページの「連続波形画像 1時間プレビュー」の PostScript(「ポストスクリプト」のボタン)を PDF にする
#   ページの PNG(800×600)より細かい図で、波形を拡大して見たいときに使う(アプリの1時間スタックの画面のリンクとは別の道具)
#   PS の中身: 波形は 1 ビットの画像(6058×4192 ドット。ベクタではない)で、目盛り・文字だけが線と文字。
#   Ghostscript などは使わず、画像を取り出して、元と同じ目盛り(横: 秒、縦: 分)を付けて matplotlib で描き直す
#
# 使い方(プロジェクトのフォルダで):
#   ../venv/bin/python3 scripts/vnet_ps_pdf.py ~/Downloads/V.KBBY.U.2026121908.ps ~/Downloads/V.KBBY.U.2026121821.ps.zip
#     … ダウンロードした .ps・.ps.zip を PDF にする
#   ../venv/bin/python3 scripts/vnet_ps_pdf.py --station KBBY --time 2026121821 --hours 2 --comp UNE
#     … 観測点・日時(日本時間の YYYYMMDDHH)・時間数・成分を指定して、ダウンロードから PDF まで
#   観測点は external_stations.IMAGE_STATIONS のもの(N.USSV・N.USOV・N.USIV・V.USSW・V.USUA・V.KBBY・V.ATIK。
#   「V.」「N.」は省ける)。ダウンロードした ZIP は v-net/ps/ に置き、次からは使い回す(防災科研のデータなので Git の管理外)
#   PDF は batch_plots/vnet_ps/ に書く(--out で変えられる)。V-net の図は再配布できないので、教材には使わない
import argparse
import re
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

import app_paths
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from external_stations import IMAGE_STATIONS
from plot_common import setup_japanese_font

PS_URL = ("https://www.vnet.bosai.go.jp/strace/output.php?orgid={org}&netid={net}&stcd={code}"
          "&tm={t:%Y%m%d%H}&comp={comp}&ext=ps")
PS_DIR = app_paths.VNET_DIR / "ps"
OUT_DIR = app_paths.BATCH_PLOTS_DIR / "vnet_ps"
TIMEOUT = 60
# 続けてダウンロードするときの間 [秒](相手のサーバーに負担をかけないように)
WAIT_SECONDS = 1.0
# 元の図の座標(PS の単位): 枠の横 x = 10〜740 が 0〜60 秒。縦は 1 分ごと 7.158(5 分で 35.79)
FRAME_X = (10.0, 740.0)
PER_MINUTE = 35.79 / 5
# 左の分の文字の下端から、その分の目盛りの線までの高さ
LABEL_TO_TICK = 4.17


# .ps か .ps.zip を読んで、PS の中身(バイト列)を返す。ZIP は中の .ps だけを読む(書き出さない)
def read_ps(path):
  path = Path(path)
  data = path.read_bytes()
  if data[:2] == b"PK":
    with zipfile.ZipFile(path) as z:
      names = [n for n in z.namelist() if n.endswith(".ps")]
      if not names:
        raise ValueError(f"{path.name}: ZIP の中に .ps がありません")
      return z.read(names[0])
  return data


# PS の文字: [(x, y, 文字)]。文字は EUC-JP
def ps_texts(lines):
  out, pos = [], None
  for ln in lines:
    m = re.match(rb"\s*(-?[\d.]+)\s+(-?[\d.]+) m$", ln)
    if m:
      pos = (float(m.group(1)), float(m.group(2)))
    m = re.match(rb"\((.*)\) s$", ln)
    if m and pos:
      out.append((pos[0], pos[1], m.group(1).decode("euc_jp", "replace").strip()))
  return out


# PS から波形の画像と置き方を取り出す。戻り値 ... (画像(1 = 白)[行, 列], (x0, y0, 幅, 高さ)(PS の単位), 文字の一覧)
def parse_ps(data):
  lines = data.split(b"\n")
  try:
    i = lines.index(b"image")
  except ValueError:
    raise ValueError("波形の画像(image)が見つかりません。V-net の連続波形画像の PS ではないかもしれません")
  tx, ty = map(float, lines[i - 5].split()[:2])    # tl
  sw, sh = map(float, lines[i - 4].split()[:2])    # sc
  w, h, bits = map(int, lines[i - 3].split())
  if bits != 1:
    raise ValueError(f"1 ビットの画像ではありません({bits} ビット)")
  rb = (w + 7) // 8
  hexs = []
  for ln in lines[i + 1:]:
    ln = ln.strip()
    if not ln or not re.fullmatch(rb"[0-9a-fA-F]+", ln):
      break
    hexs.append(ln)
  raw = bytes.fromhex(b"".join(hexs)[:rb * h * 2].decode())
  if len(raw) < rb * h:
    raise ValueError("波形の画像が途中で切れています")
  img = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(h, rb), axis=1)[:, :w]
  return img, (tx, ty, sw, sh), ps_texts(lines)


# PS(バイト列)を PDF にする。name ... 図の名前(ファイル名に使う)。戻り値 ... 書いた PDF のパス
def ps_to_pdf(data, name, out_dir=OUT_DIR):
  img, (tx, ty, sw, sh), texts = parse_ps(data)
  title = next((s for _x, _y, s in texts if re.match(r"[VN]\.", s)), name)
  org = next((s for x, y, s in texts if x < 20 and y > 480 and not re.match(r"[VN]\.", s)), "")
  scale = next((s for _x, _y, s in texts if "nm/s" in s), "")
  zero = [y for x, y, s in texts if x < 0 and s.strip() == "0"]
  minute0 = (zero[0] if zero else 448.03) + LABEL_TO_TICK
  sec = lambda x: (x - FRAME_X[0]) / (FRAME_X[1] - FRAME_X[0]) * 60.0
  minute = lambda y: (minute0 - y) / PER_MINUTE
  extent = [sec(tx), sec(tx + sw), minute(ty), minute(ty + sh)]

  fig, ax = plt.subplots(figsize=(16.5, 11.7))   # A3 の横
  ax.imshow(img, cmap="gray", vmin=0, vmax=1, extent=extent, aspect="auto", interpolation="none")
  ax.set_xlim(0, 60)
  ax.set_ylim(60, -1)
  ax.set_xticks(range(0, 61, 5))
  ax.set_yticks(range(0, 60, 5))
  ax.set_xlabel("秒")
  ax.set_ylabel("分")
  ax.tick_params(top=True, labeltop=True, right=True, labelright=True)
  note = f"、縦の物差し: 1 分の間隔 ≈ {scale}" if scale else ""
  ax.set_title(f"{title}    ({org}{note})", fontsize=14)
  fig.text(0.99, 0.01, "防災科学技術研究所 作成の図(V-net の連続波形画像)を PDF に変換", ha="right", fontsize=9)
  fig.tight_layout()
  out_dir = Path(out_dir)
  out_dir.mkdir(parents=True, exist_ok=True)
  out = out_dir / f"{name}.pdf"
  fig.savefig(out, dpi=400)
  plt.close(fig)
  return out


# 観測点の名前(V.KBBY・KBBY など)から IMAGE_STATIONS の行を引く
def find_station(name):
  key = name.upper()
  for row in IMAGE_STATIONS:
    if key in (row[0].upper(), row[0].split(".", 1)[1].upper()):
      return row
  names = "・".join(r[0] for r in IMAGE_STATIONS)
  raise SystemExit(f"観測点が見つかりません: {name}(使えるもの: {names})")


_last_fetch = [-1e9]   # 前にダウンロードした時刻(time.monotonic)


# 1 時間ぶんの PS(ZIP)を v-net/ps/ にダウンロードする(あれば使い回す)。戻り値 ... ZIP のパス
def download(code, org, net, t, comp, ps_dir=PS_DIR):
  ps_dir = Path(ps_dir)
  path = ps_dir / f"{code}.{comp}.{t:%Y%m%d%H}.ps.zip"
  if path.exists() and path.stat().st_size > 0:
    return path, False
  ps_dir.mkdir(parents=True, exist_ok=True)
  wait = _last_fetch[0] + WAIT_SECONDS - time.monotonic()
  if wait > 0:
    time.sleep(wait)
  _last_fetch[0] = time.monotonic()
  url = PS_URL.format(org=org, net=net, code=code, t=t, comp=comp)
  req = urllib.request.Request(url, headers={"User-Agent": "UsuMantenViewer"})
  with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
    data = res.read()
  if data[:2] != b"PK" and b"%!PS" not in data[:20]:
    raise ValueError("PS が返ってきませんでした(まだ図ができていない時間か、観測点・日時の指定が違うかもしれません)")
  tmp = path.with_suffix(".tmp")
  tmp.write_bytes(data)
  tmp.replace(path)
  return path, True


# 名前(拡張子を除く)。V.KBBY.U.2026121908.ps.zip → V.KBBY.U.2026121908
def stem(path):
  name = Path(path).name
  for ext in (".zip", ".ps"):
    if name.endswith(ext):
      name = name[:-len(ext)]
  return name


def main(argv=None):
  parser = argparse.ArgumentParser(description="V-net の連続波形画像の PostScript を PDF にする")
  parser.add_argument("files", nargs="*", help="ダウンロードした .ps・.ps.zip")
  parser.add_argument("--station", help="観測点(例: KBBY、V.USUA、N.USSV)。--time といっしょに使う")
  parser.add_argument("--time", help="始めの時(日本時間の YYYYMMDDHH。例: 2026121821)")
  parser.add_argument("--hours", type=int, default=1, help="何時間ぶん(既定 1)")
  parser.add_argument("--comp", default="U", help="成分(U・N・E。UNE のように並べると全部。既定 U)")
  parser.add_argument("--out", default=str(OUT_DIR), help=f"PDF を書くフォルダ(既定 {OUT_DIR})")
  args = parser.parse_args(argv)
  if not args.files and not (args.station and args.time):
    parser.error("ファイルか、--station と --time を指定してください")
  setup_japanese_font()

  sources = [(stem(f), f) for f in args.files]
  if args.station:
    code, org, net, _area, desc = find_station(args.station)
    try:
      t0 = datetime.strptime(args.time, "%Y%m%d%H")
    except ValueError:
      raise SystemExit(f"--time は YYYYMMDDHH で指定してください: {args.time}")
    comps = [c for c in args.comp.upper() if c in "UNE"]
    if not comps:
      raise SystemExit(f"--comp は U・N・E で指定してください: {args.comp}")
    print(f"{code}({desc})の {t0:%Y/%m/%d %H}時から {args.hours} 時間、成分 {'・'.join(comps)}")
    for k in range(args.hours):
      t = t0 + timedelta(hours=k)
      for comp in comps:
        try:
          path, fetched = download(code, org, net, t, comp)
          print(f"  {'ダウンロード' if fetched else '手元にある'}: {path.name}")
          sources.append((stem(path), path))
        except Exception as e:
          print(f"  [失敗] {code} {comp} {t:%Y/%m/%d %H}時: {e}", file=sys.stderr)

  ok = 0
  for name, path in sources:
    try:
      out = ps_to_pdf(read_ps(path), name, args.out)
      print(f"  PDF: {out}")
      ok += 1
    except Exception as e:
      print(f"  [失敗] {path}: {e}", file=sys.stderr)
  return 0 if ok == len(sources) else 1


if __name__ == "__main__":
  sys.exit(main())
