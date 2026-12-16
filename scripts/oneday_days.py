# oneday_days.py
# 「1日の記録から揺れを探す」「ある有珠満点地震計の1日」の日を増やすための道具
#   find  ... 候補の日を探す(震源リストなどから点数を付ける。波形は読まない)
#   draft ... 決めた日の、揺れの一覧(クイズの答え)の下書きと、確かめるための図を作る(波形で見え方・終わりを決める)
#   build ... 紙の記録(shake_day.py)・「拡大して聴く」(shake_day_web.py)・1日のページ(shake_oneday.py)を作る
#
# 使い方(Mac は ../venv/bin/python3):
#   python3 scripts/oneday_days.py find [--from 2026-11-01] [--to 2026-11-30] [--new] [--fetch] [--top 20]
#     --new で前に調べた最後の日の次の日から。範囲の外の日は 候補の日.csv に残す(日付は 20261101 の形でもよい)
#     → batch_plots/quiz/oneday_days/候補の日.csv と、点数の高い日の表(画面)
#        --fetch ... 足りない気象庁の震源リスト(日ごと)と USGS の M6 以上の地震(月ごと)を取得してから探す
#   python3 scripts/oneday_days.py draft 2026-11-12
#     → etc/shake_day_20261112.csv(無いときだけ。あれば batch_plots/quiz/oneday_days/20261112/ に下書き)と、
#        batch_plots/quiz/oneday_days/20261112/ に揺れごとの図・確かめることの一覧(確かめること.txt)
#   (下書きの見え方・終わり・説明を確かめて直し、必要なら etc/oneday_<日>.csv(見どころ・出し方)を書く)
#   python3 scripts/oneday_days.py build 2026-11-12 [--skip-pdf]
#     → batch_plots/quiz/day/<日>(画面の版)・day_paper/<日>(紙の版)・oneday/<日> と、それぞれの日の一覧のページ
#
# 揺れの種類の決め方(下書き):
#   少し遠い地震・遠くの地震 ... 気象庁の震源リスト(震央距離 NEAR_KM より近いと「少し遠い」)
#   さらに遠い地震(海外) ... USGS の M5 以上で、気象庁の震源リストに無いもの
#   有珠山の地震・発破 ... 有珠山の震源リストと、パターンマッチングの検出
#   花火 ... 花火の分析(batch_plots/fireworks/program_days.csv)で打ち上げのあった日
#   それ以外に 3 拠点以上で大きくなった揺れは「確かめること」に出す(列車・車・工事などのことが多い。答えには入れない)

import argparse
import csv
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

import app_paths

SCRIPTS = Path(__file__).resolve().parent
OUT_DIR = app_paths.BATCH_PLOTS_DIR / "quiz" / "oneday_days"
USGS_DIR = app_paths.OUTPUT_DIR / "oneday_days"          # USGS の M6 以上の地震(月ごと)
PROGRAM_DAYS = app_paths.BATCH_PLOTS_DIR / "fireworks" / "program_days.csv"
CENTER = (42.55, 140.85)          # 4 拠点のまん中あたり(震央距離・到着の見込みの基準)
NEAR_KM = 200.0                   # これより近い気象庁の地震は「少し遠い地震」
# 見込みの揺れの大きさ(jma_match の log_amp)がこれ以上なら、見える地震・はっきり見える地震とみる(候補の日の点数)。
# 16 日分・509 の地震で、draft と同じ測り方の揺れ(ふだんの 5 倍・20 倍)と比べて決めた(2026-12-09)。
# 遠い(500 km 以上)M4.5 以上の地震は log_amp が小さく出るが、どれも見えた(8 つとも 8 倍以上)ので、大きさで決める
SEEN_LOG_AMP = -1.0
CLEAR_LOG_AMP = -0.3
FAR_KM, FAR_SEEN_M, FAR_CLEAR_M = 500.0, 4.5, 5.0
DRAFT_LOG_AMP = -1.6              # 下書きで波形を確かめる気象庁の地震の下限
WORLD_FIND_M = 6.0                # 候補の日の点数に入れる海外の地震の大きさの下限
FIREWORKS = ("20:45:00", "21:05:00")
FIREWORKS_SEASON = ((4, 28), (10, 31))
NEAR_WORLD_BAND = (0.5, 2.0)      # 30 度までの海外の地震を見る帯域(フィルタ A。shake_oneday.WORLD_NEAR と同じ)
RATE = 50                         # shake_day の波形の間引き [Hz]
ANSWER_RATIO = 5.0                # 揺れがふだんの何倍以上なら答えの下書きに入れるか(これより小さく 3 倍以上なら「確かめること」に出す)
WEAK_RATIO = 3.0


def parse_day(text):
  # 2026-12-01 と 20261201 のどちらでもよい
  return datetime.strptime(text.replace("-", "").replace("/", ""), "%Y%m%d")

def hms(sec):
  sec = int(round(sec))
  return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"

def answers_path(day):
  return app_paths.ETC_DIR / f"shake_day_{day:%Y%m%d}.csv"

def all_days(first, last):
  out, d = [], first
  while d <= last:
    out.append(d)
    d += timedelta(days=1)
  return out

def zip_days(first=None, last=None):
  import win_pipeline
  stems = sorted(p.stem for p in Path(app_paths.ZIPS_DIR).glob("**/*.zip") if not p.name.startswith("._"))
  days = sorted({datetime.strptime(s[-6:], "%y%m%d") for s in stems if s[-6:].isdigit()})
  days = [d for d in days if (first is None or d >= first) and (last is None or d <= last)]
  return win_pipeline.days_with_zips(app_paths.ZIPS_DIR, days)

# その日の記録がある拠点(ロガー)の数。1 日の 5/6 以上の分の WIN ファイルがある拠点を数える
def station_count(day):
  import zipfile
  path = Path(app_paths.ZIPS_DIR) / f"{day:%y%m%d}.zip"
  if not path.exists():
    hits = [p for p in Path(app_paths.ZIPS_DIR).glob(f"**/*{day:%y%m%d}.zip") if not p.name.startswith("._")]
    if not hits:
      return 0
    path = hits[0]
  with zipfile.ZipFile(path) as z:
    c = Counter(n.split("/")[0] for n in z.namelist() if n.endswith(".win"))
  return sum(1 for v in c.values() if v >= 1200)

# 花火の分析の判定(A・B など)。打ち上げの無い日・調べていない日は ""
def fireworks_days():
  out = {}
  if PROGRAM_DAYS.exists():
    with open(PROGRAM_DAYS, encoding="utf-8-sig") as f:
      for r in csv.DictReader(f):
        if r.get("判定") and r["判定"] not in ("-",):
          out[r["日"]] = r["判定"]
  return out

def in_season(day):
  return FIREWORKS_SEASON[0] <= (day.month, day.day) <= FIREWORKS_SEASON[1]


# --- 取得(足りないものだけ) ---

def fetch_jma(days):
  import time
  import jma_hypocenter as jh
  todo = [d for d in days if not jh.csv_path(d).exists() and d < datetime.now() - timedelta(days=1)]
  for i, d in enumerate(todo):
    text = jh.fetch_list(d)
    if text is not None:
      quakes, _ = jh.parse_list(text)
      jh.save_csv(jh.csv_path(d), quakes)
    print(f"  気象庁の震源リスト {d:%Y-%m-%d}({i + 1}/{len(todo)}){'' if text is not None else ' ページなし'}")
    time.sleep(jh.REQUEST_INTERVAL)

def usgs_month_path(month):
  return USGS_DIR / f"usgs_M{WORLD_FIND_M:g}_{month:%Y%m}.csv"

def fetch_usgs(days):
  import time
  import world_quakes as wq
  months = sorted({d.replace(day=1) for d in days} | {(d - timedelta(days=1)).replace(day=1) for d in days})
  this_month = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
  for m in months:
    path = usgs_month_path(m)
    if path.exists() and m < this_month:
      continue
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(wq.fetch_month(m, WORLD_FIND_M), encoding="utf-8")
    print(f"  USGS の M{WORLD_FIND_M:g} 以上 {m:%Y-%m}")
    time.sleep(wq.REQUEST_INTERVAL)

def usgs_quakes(days):
  import world_quakes as wq
  out = []
  for m in sorted({d.replace(day=1) for d in days} | {(d - timedelta(days=1)).replace(day=1) for d in days}):
    path = usgs_month_path(m)
    if path.exists():
      out += wq.parse_usgs(path.read_text(encoding="utf-8"))
  return out


# --- 有珠山の地震(パターンマッチングの検出の判定) ---

NOT_USU = ("有珠山付近ではない", "-")   # 判定にこれを含む検出は、有珠山の地震に数えない(「発破」を含むものは発破に数える)

def detection_judges():
  # 判定を書き込んだ xlsx から、(始め, 終わり, 判定) の並び。判定が空のものは入れない。
  # 後ろのものほど新しい判定(detections_*・review_* → usu_quakes_all_*(まとめた表)の順。同じ時刻は後ろの判定を使う)
  import openpyxl
  out = []
  paths = sorted(p for p in so_template_dir().glob("*.xlsx") if p.name.startswith(("detections_", "review_")))
  paths += sorted(so_template_dir().glob("usu_quakes_all_*.xlsx"), key=lambda p: p.stat().st_mtime)
  for path in paths:
    if path.name.startswith("~$"):
      continue
    ws = openpyxl.load_workbook(path, read_only=True).worksheets[0]
    rows = ws.iter_rows(values_only=True)
    head = list(next(rows))
    col = next((c for c in ("判定・種別", "判定") if c in head), None)
    if col is None:
      continue
    j = head.index(col)
    for r in rows:
      if not r[j]:
        continue
      if "開始" in head and isinstance(r[head.index("開始")], datetime):
        t0 = r[head.index("開始")]
        end = r[head.index("終了")] if "終了" in head else None
        t1 = datetime.combine(t0.date(), end) if end is not None and not isinstance(end, datetime) else (end or t0 + timedelta(seconds=25))
      elif "時刻(推定の発生時刻)" in head and isinstance(r[head.index("時刻(推定の発生時刻)")], datetime):
        t = r[head.index("時刻(推定の発生時刻)")]
        t0, t1 = t - timedelta(seconds=2), t + timedelta(seconds=2)
      else:
        continue
      out.append((t0, t1, str(r[j]).strip()))
  return out

def so_template_dir():
  import shake_oneday as so
  return so.TEMPLATE_DIR

def usu_detections(hypos, dets, judges):
  # 検出を (時刻, ひな形, 判定) にする。判定は 地震・発破(「発破?」も)・未確認(判定がまだ・判別困難)。
  # 震源リストの地震・発破と同じもの(10 秒以内)、判定が有珠山付近ではないものは除く。続けて同じ地震を拾ったものは 1 つにする
  listed = [h["origin"] for h in hypos.values()]
  out = []
  for t, key in dets:
    if any(abs((t - o).total_seconds()) <= 10 for o in listed):
      continue
    judge = next((j for a, b, j in reversed(judges) if a <= t <= b), "")
    if any(w in judge for w in NOT_USU):
      continue
    if out and (t - out[-1][0]).total_seconds() <= 10:
      continue
    out.append((t, key, "地震" if judge == "地震" else "発破" if "発破" in judge else "未確認"))
  return out

# --- 候補の日を探す ---

def load_candidates():
  # 前に書いた 候補の日.csv(無ければ空)
  path = OUT_DIR / "候補の日.csv"
  if not path.exists():
    return []
  with open(path, encoding="utf-8-sig", newline="") as f:
    return list(csv.DictReader(f))

def far_quake(q, m):
  return q["dist_km"] >= FAR_KM and (q["M"] or 0) >= m

def find(first, last, fetch, top, new=False):
  import jma_hypocenter as jh
  import jma_match
  import world_quakes as wq
  import shake_oneday as so
  old = load_candidates()
  if new and old:
    first = parse_day(max(r["日"] for r in old)) + timedelta(days=1)
    print(f"前に調べた最後の日 {first - timedelta(days=1):%Y-%m-%d} の次の日から探します")
  days = zip_days(first, last)
  if not days:
    print("記録(daily_zips)のある日がありません" + ("(前に調べた日より後の記録はまだありません)" if new and old else ""))
    return
  print(f"記録のある日: {len(days)} 日({days[0]:%Y-%m-%d}〜{days[-1]:%Y-%m-%d})")
  if fetch:
    fetch_jma(days)
    fetch_usgs(days)
  no_jma = [d for d in days if not jh.csv_path(d).exists()]
  if no_jma:
    print(f"  気象庁の震源リストが無い日: {len(no_jma)} 日(--fetch で取得。無い日は遠い地震を数えられない)")
  world = usgs_quakes(days)
  if not world:
    print("  USGS の地震の一覧がありません(--fetch で取得)。海外の地震は数えません")
  fw = fireworks_days()
  hypos = so.usu_hypocenters()
  dets = usu_detections(hypos, so.template_detections(), detection_judges())
  rows = []
  for day in days:
    nxt = day + timedelta(days=1)
    qs, _ = jma_match.load_catalog(day, nxt - timedelta(seconds=1), CENTER, days=[day]) if jh.csv_path(day).exists() else ([], [])
    qs = [q for q in qs if day <= q["p_time"] < nxt]
    seen = [q for q in qs if q["log_amp"] >= SEEN_LOG_AMP or far_quake(q, FAR_SEEN_M)]
    clear = [q for q in qs if q["log_amp"] >= CLEAR_LOG_AMP or far_quake(q, FAR_CLEAR_M)]
    near = [q for q in seen if q["dist_km"] < NEAR_KM]
    biggest = max(seen, key=lambda q: q["M"], default=None)
    places = Counter(q["震央地名"] for q in seen)
    seq_place, seq_n = places.most_common(1)[0] if places else ("", 0)
    # 海外: 最初の P波(Pdiff を除く)がその日に届く、気象庁の震源リストに無い地震
    abroad = []
    for q in world:
      if not (day - timedelta(hours=2) <= q["日時"] < nxt) or (q["M"] or 0) < WORLD_FIND_M or wq.in_jma_list(q):
        continue
      from obspy.geodetics import gps2dist_azimuth, kilometers2degrees
      deg = kilometers2degrees(gps2dist_azimuth(CENTER[0], CENTER[1], q["緯度"], q["経度"])[0] / 1000)
      p, _ = so.world_phases(round(deg, 2), round(q["深さ[km]"]))
      if np.isfinite(p) and day <= q["日時"] + timedelta(seconds=p) < nxt:
        abroad.append((q, deg))
    usu = [h for h in hypos.values() if h["origin"].date() == day.date() and not h["blast"]]
    usu_det = [t for t, _, j in dets if t.date() == day.date() and j == "地震"]
    usu_maybe = [t for t, _, j in dets if t.date() == day.date() and j == "未確認"]
    blasts = [h for h in hypos.values() if h["origin"].date() == day.date() and h["blast"]]
    blasts += [t for t, _, j in dets if t.date() == day.date() and j == "発破"]
    fire = fw.get(f"{day:%Y-%m-%d}", "") if in_season(day) else ""
    f0, f1 = day + timedelta(hours=20, minutes=44), day + timedelta(hours=21, minutes=6)   # 花火の間(前後 1 分の余裕)
    overlap = [q for q in qs if q["log_amp"] >= -1.0 and f0 <= q["p_time"] <= f1] if fire else []
    # 海外の地震は、大きいもの・近いものだけを見えそうとみる(M6 くらいで遠いと、まず見えない)
    big_abroad = [(q, deg) for q, deg in abroad if q["M"] >= 7.0 or (q["M"] >= 6.5 and deg < 60) or deg < 25]
    kinds = sum(bool(x) for x in (seen, big_abroad, usu or usu_det, blasts, fire))
    score = (2 * kinds + min(len(clear), 3) + min(len(seen), 6) * 0.5 + (2 if seq_n >= 4 else 0)
             + 2 * min(len(big_abroad), 2) + 0.5 * min(len(abroad) - len(big_abroad), 2)
             + (1 if near else 0) + (3 if overlap else 0))
    rows.append({
      "日": f"{day:%Y-%m-%d}", "曜日": "月火水木金土日"[day.weekday()], "点数": round(score, 1), "拠点の数": station_count(day),
      "作成済み": "済" if answers_path(day).exists() else "",
      "見える遠い地震": len(seen), "はっきり": len(clear), "少し遠い": len(near),
      "いちばん大きい": f"{biggest['震央地名']} M{biggest['M']:g}" if biggest else "",
      "続く地震": f"{seq_place} {seq_n} 回" if seq_n >= 3 else "",
      "海外": " / ".join(f"{q['震央地名']} M{q['M']:g}({deg:.0f}°{'・P波の影' if 100 <= deg <= 140 else ''}"
                        f"{'' if (q, deg) in big_abroad else '・弱いかも'})" for q, deg in abroad),
      "有珠山の地震": len(usu) + len(usu_det), "有珠山の未確認": len(usu_maybe), "発破": len(blasts), "花火": fire,
      "花火と地震": " / ".join(f"{q['p_time']:%H:%M} {q['震央地名']} M{q['M']:g}" for q in overlap),
      "気象庁のリスト": "" if jh.csv_path(day).exists() else "無い",
    })
  OUT_DIR.mkdir(parents=True, exist_ok=True)
  path = OUT_DIR / "候補の日.csv"
  # 前に調べた日のうち、今回の範囲の外の日は残す(作成済みの印だけ今の状態にする)
  done = {r["日"] for r in rows}
  kept = [r for r in old if r["日"] not in done]
  for r in kept:
    r["作成済み"] = "済" if answers_path(parse_day(r["日"])).exists() else ""
  with open(path, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]), extrasaction="ignore")
    w.writeheader()
    w.writerows(sorted(kept + rows, key=lambda r: r["日"]))
  note = f"。前に調べた {len(kept)} 日も残しています" if kept else ""
  print(f"\n点数の高い日(今回調べた {len(rows)} 日のうち、作成済みの日を除く。全部の日は {path}{note}):")
  shown = [r for r in sorted(rows, key=lambda r: -r["点数"]) if not r["作成済み"]][:top]
  for r in shown:
    parts = [f"遠い地震 {r['見える遠い地震']}(はっきり {r['はっきり']})"]
    if int(r["拠点の数"]) < 4:
      parts.insert(0, f"※記録のある拠点 {r['拠点の数']}")
    for key in ("いちばん大きい", "続く地震", "海外", "花火と地震"):
      if r[key]:
        parts.append(f"{key}: {r[key]}")
    if r["有珠山の地震"]:
      parts.append(f"有珠山の地震 {r['有珠山の地震']}")
    if r["有珠山の未確認"]:
      parts.append(f"有珠山の未確認の検出 {r['有珠山の未確認']}")
    if r["発破"]:
      parts.append("発破")
    if r["花火"]:
      parts.append(f"花火({r['花火']})")
    print(f"  {r['日']}({r['曜日']}) {r['点数']:>5}  " + "、".join(parts))


# --- 決めた日の下書き ---

def band_ratio(Y, t0, t1, pre=120.0):
  # 窓 [t0, t1] のいちばん大きな揺れ ÷ その前 pre 秒のふだんの揺れ(90 パーセンタイル)。拠点の中央値と、拠点ごと
  out = {}
  for nm, y in Y.items():
    a = y[int(max(t0 - pre, 0) * RATE):int(max(t0 - 5, 0) * RATE)]
    b = y[int(max(t0, 0) * RATE):int(min(t1, 86400) * RATE)]
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a) and len(b):
      na = np.percentile(np.abs(a), 90)
      out[nm] = float(np.max(np.abs(b)) / na) if na > 0 else np.nan
  vals = [v for v in out.values() if np.isfinite(v)]
  return (float(np.median(vals)) if vals else 0.0), out

def visibility(r):
  return "はっきり" if r >= 20 else "見える" if r >= 6 else "弱い"

def filtered(wf, band):
  import shake_oneday as so
  out = {}
  for nm, x in wf.items():
    g = ~np.isfinite(x)
    y = so.bandpass(np.where(g, 0.0, x), band)
    y[g] = np.nan
    out[nm] = y
  return out

# 3 拠点以上で、1〜10 Hz の 1 秒ごとの揺れが、まわり 10 分の中央値の thr 倍をこえた所: [(始まり, 終わり, {拠点: 倍率})]
# 揺れが見えなくなる時刻。1 秒ごとの揺れ(RMS)を拠点ごとに地震の前 60 秒のふだんの揺れで割り、拠点の中央値が
# いちばん大きい所のあと、QUIET_SEC 秒続けて END_RATIO 倍より小さくなった所を終わりにする(limit までに無ければ limit)。
# 7/08 の答えの一覧の終わり(人が決めたもの)と 10 秒ほどの差でそろう(2026-12-09)
END_RATIO = 2.0
QUIET_SEC = 10

def event_end(wf, stations, w0, w1, band, limit):
  import shake_oneday as so
  i0, i1 = int(w0 * RATE), int(max(limit, w1) * RATE)
  rat = []
  for nm in stations:
    a = max(i0 - 90 * RATE, 0)
    x = wf[nm][a:min(i1 + 30 * RATE, len(wf[nm]))]
    if not np.isfinite(x).any():
      continue
    y = so.bandpass(np.where(np.isfinite(x), x, 0.0), band)
    y[~np.isfinite(x)] = np.nan
    n = len(y) // RATE
    r = np.sqrt(np.nanmean(y[:n * RATE].reshape(n, RATE) ** 2, axis=1))
    k = (i0 - a) // RATE
    bg = np.nanmedian(r[max(k - 60, 0):k]) if k > 5 else np.nan
    if np.isfinite(bg) and bg > 0:
      rat.append(r[k:k + (i1 - i0) // RATE] / bg)
  if not rat:
    return w1
  m = np.nanmedian(np.vstack([v[:min(map(len, rat))] for v in rat]), axis=0)
  peak = int(np.nanargmax(m))
  low = m < END_RATIO
  for j in range(peak, len(m) - QUIET_SEC):
    if low[j:j + QUIET_SEC].all():
      return w0 + j
  return limit

def detections(Y, thr=6.0):
  from scipy import ndimage
  rat = {}
  for nm, y in Y.items():
    r = np.sqrt(np.nanmean(y[:len(y) // RATE * RATE].reshape(-1, RATE) ** 2, axis=1))
    bg = ndimage.median_filter(np.nan_to_num(r, nan=np.nanmedian(r)), size=600)
    rat[nm] = r / np.where(bg > 0, bg, np.nan)
  on = np.vstack([np.nan_to_num(v) > thr for v in rat.values()])
  on = ndimage.maximum_filter1d(on.astype(int), size=7, axis=1)
  lab, n = ndimage.label(on.sum(0) >= 3)
  out = []
  for i in range(1, n + 1):
    idx = np.nonzero(lab == i)[0]
    out.append((float(idx[0]), float(idx[-1] + 1), {nm: float(np.nanmax(v[idx[0]:idx[-1] + 1])) for nm, v in rat.items()}))
  return out

def draft(day, look=False):
  import jma_match
  import shake_day as sd
  import shake_oneday as so
  import station_names
  import world_quakes as wq
  from obspy.geodetics import gps2dist_azimuth, kilometers2degrees
  folder = OUT_DIR / f"{day:%Y%m%d}"
  folder.mkdir(parents=True, exist_ok=True)
  print(f"{day:%Y-%m-%d} の記録を読む(初めての日は数分かかる)")
  wf = sd.cached_waveforms(day, (0.05, 20.0))
  stations = list(wf)
  Y = filtered(wf, (0.5, 10.0))
  L = filtered(wf, (0.05, 0.5))
  A = filtered(wf, NEAR_WORLD_BAND)
  sec = lambda t: (t - day).total_seconds()
  events, checks, weak = [], [], []
  missing = [station_names.full(k) for k, x in wf.items() if np.isfinite(x).mean() < 0.5]
  if missing:
    checks.append(f"この日は {'・'.join(missing)} の記録がほとんど無い(4 拠点がそろっていない)")
  # 気象庁の震源リスト
  qs, missing = jma_match.load_catalog(day, day + timedelta(hours=23, minutes=59, seconds=59), CENTER, days=[day])
  if missing:
    checks.append("気象庁の震源リストがありません(find --fetch で取得)。遠い地震は入っていません")
  for q in sorted((q for q in qs if q["log_amp"] >= DRAFT_LOG_AMP or far_quake(q, FAR_SEEN_M)), key=lambda q: q["p_time"]):
    p, s = sec(q["p_time"]), sec(q["s_time"])
    if not 0 <= p < 86400:
      continue
    r, per = band_ratio(Y, p - 3, s + 30)
    if r < WEAK_RATIO:
      continue
    if r < ANSWER_RATIO:
      weak.append(f"{hms(p)} {q['震央地名']} M{q['M']:g}(震央距離 {q['dist_km']:.0f} km)ふだんの {r:.1f} 倍")
      continue
    prev = events[-1] if events else None
    if prev and prev["kind"] in ("遠くの地震", "少し遠い地震") and p < prev["end"]:
      prev["text"] += f"と、その約 {p - prev['start']:.0f} 秒後の {q['震央地名']} M{q['M']:g}"
      continue
    w1 = min(s + 60 * (1 + max(0.0, q["M"] - 3.0) ** 2), 86400.0)
    # 次の(大きさの近い)気象庁の地震の P波の前までで探す
    nxt = [sec(o["p_time"]) for o in qs if s < sec(o["p_time"]) and o["log_amp"] >= q["log_amp"] - 1.0]
    end = event_end(wf, stations, p, w1, (0.5, 10.0), min(nxt + [s + 2 * (w1 - s), 86400.0]) - 5)
    end = max(end, s + 10)
    depth = f"深さ {q['深さ[km]']:.0f} km、" if q["深さ[km]"] >= 1 else ""
    events.append({"kind": "少し遠い地震" if q["dist_km"] < NEAR_KM else "遠くの地震", "start": p, "end": end,
                   "text": f"{q['震央地名']} M{q['M']:g}({depth}震央距離 {q['dist_km']:.0f} km)", "vis": visibility(r),
                   "why": f"気象庁 発生 {q['日時']:%H:%M:%S}、P {hms(p)}・S {hms(s)}、揺れ {r:.0f} 倍"
                          f"(" + " ".join(f"{station_names.full(k)} {v:.0f}" for k, v in per.items()) + ")"})
  # 海外(USGS の M5 以上で、気象庁の震源リストに無いもの)
  try:
    world = [q for q in so.usgs_day(day) if (q["M"] or 0) >= so.WORLD_MIN_M and not wq.in_jma_list(q)]
  except OSError as e:
    world = []
    checks.append(f"USGS の地震の一覧を取得できませんでした({e})。海外の地震は入っていません")
  for q in world:
    deg = kilometers2degrees(gps2dist_azimuth(CENTER[0], CENTER[1], q["緯度"], q["経度"])[0] / 1000)
    # 近い所(千島列島・カムチャツカなど)は、気象庁の震源リストに無ければここで入れる。30 度までは、1日のページと同じ
    # NEAR_WORLD_BAND(A。脈動にも Bamba の高い揺れにも埋もれにくい)で見る
    near = deg <= 30
    p, ps = so.world_phases(round(deg, 2), round(q["深さ[km]"]))
    if not np.isfinite(p):
      continue
    tp = sec(q["日時"]) + p
    if not 0 <= tp < 86400:
      continue
    band = NEAR_WORLD_BAND if near else (0.05, 0.5)
    bname = f"{band[0]:g}〜{band[1]:g} Hz"
    if near:
      ts = sec(q["日時"]) + ps if np.isfinite(ps) else tp + 60
      r, per = band_ratio(A, tp - 3, ts + 30)
    else:
      r, per = band_ratio(L, tp - 10, tp + 600, pre=600)
    if r < WEAK_RATIO:
      continue
    if r < ANSWER_RATIO:
      weak.append(f"{hms(tp)} 海外 {q['震央地名']} M{q['M']:g}(地球の中心から見て {deg:.0f} 度、{bname})ふだんの {r:.1f} 倍")
      continue
    # 次の地震(気象庁)の P波が届く前で止める(その揺れまで続きとみないように)
    stop = min([e["start"] - 5 for e in events if e["start"] > tp + 30] + [tp + 3600, 86400])
    if near:                                   # 近い所は気象庁の地震と同じ長さまでで探す(雑音で長くならないように)
      w1 = ts + 60 * (1 + max(0.0, q["M"] - 3.0) ** 2)
      end = event_end(wf, stations, tp, w1, band, min(w1, stop))
    else:
      end = event_end(wf, stations, tp - 10, min(tp + 300, stop), band, stop)
    shadow = "。有珠山は P波の影(まっすぐの P波は届かない。核を通る P波や PP波から揺れ始める)" if 100 <= deg <= 140 else ""
    events.append({"kind": so.WORLD_KIND, "start": tp, "end": max(end, tp + 30), "band": band if near else None,
                   "text": f"{q['震央地名']} M{q['M']:g}(深さ {q['深さ[km]']:.0f} km、震央距離 約 {round(deg * 111.19, -2):.0f} km)",
                   "vis": visibility(r),
                   "why": f"USGS 発生 {q['日時']:%H:%M:%S}、地球の中心から見て {deg:.0f} 度、最初の P(Pdiff を除く) {hms(tp)}、"
                          f"{bname} で {r:.0f} 倍{shadow}。名前は日本語に直す(例: カムチャツカ半島東方沖)"})
  # 有珠山の地震・発破
  Yusu = filtered({k: wf[k] for k in stations}, (1.0, 20.0))
  Yb = filtered({k: wf[k] for k in stations}, (2.0, 10.0))
  hypos = so.usu_hypocenters()
  for h in hypos.values():
    if h["origin"].date() != day.date():
      continue
    t = sec(h["origin"])
    if h["blast"]:
      r, _ = band_ratio(Y, t, t + 30)
      events.append({"kind": "発破", "start": t, "end": t + 40, "vis": visibility(r),
                     "text": "有珠山の山頂から約 2.5 km の採石場の発破(岩を切り出すための爆破)", "why": "有珠山の震源リストの発破"})
    else:
      r, _ = band_ratio(Yusu, t, t + 15)
      events.append({"kind": "有珠山の地震", "start": t, "end": t + 15, "vis": visibility(r),
                     "text": f"有珠山の地震(深さ {h['z']:.1f} km)", "why": "有珠山の震源リスト。山頂からの向きと距離を書き足す"})
  for t, key, judge in usu_detections(hypos, so.template_detections(), detection_judges()):
    if t.date() != day.date():
      continue
    if judge == "地震":
      # 判定で地震としたものは、満点の拠点で弱くても答えに入れる(1 拠点だけで見えることが多い。フィルタ B で見やすい)
      r, per = band_ratio(Yb, sec(t), sec(t) + 12)
      top = max(per, key=lambda k: per[k] if np.isfinite(per[k]) else -1) if per else ""
      events.append({"kind": "有珠山の地震", "start": sec(t), "end": sec(t) + 12, "vis": visibility(r),
                     "text": "有珠山の地震(パターンマッチングで見つけたもの)",
                     "why": f"ひな形 {key}(判定: 地震)。フィルタ B(2〜10 Hz)で揺れ {r:.0f} 倍、いちばん大きい "
                            f"{station_names.full(top)} {per.get(top, np.nan):.0f} 倍。見え方を確かめる"})
    elif judge == "発破":
      r, _ = band_ratio(Y, sec(t), sec(t) + 30)
      events.append({"kind": "発破", "start": sec(t), "end": sec(t) + 40, "vis": visibility(r),
                     "text": "有珠山の山頂から約 2.5 km の採石場の発破(岩を切り出すための爆破)",
                     "why": f"パターンマッチングの検出(ひな形 {key}、判定に「発破」)。震源リストには無いので、発破か確かめる"})
    else:
      checks.append(f"{t:%H:%M:%S} パターンマッチングの検出(ひな形 {key})。判定がまだか判別困難なので答えに入れていない。図で地震と分かれば足す")
  # 花火
  fire = fireworks_days().get(f"{day:%Y-%m-%d}", "") if in_season(day) else ""
  if fire:
    a, b = (int(x[:2]) * 3600 + int(x[3:5]) * 60 for x in FIREWORKS)
    events.append({"kind": "花火", "start": a, "end": b, "vis": "はっきり", "text": f"洞爺湖の花火大会({day.month} 月のプログラム)",
                   "why": f"花火の分析の判定 {fire}。始まり・終わりは波形で確かめる"})
  # 答えに入れなかった、3 拠点以上で大きくなった揺れ(列車・車・工事などのことが多い)
  others = []
  for t0, t1, per in detections(Y):
    if any(e["start"] - 20 <= t0 <= e["end"] + 5 for e in events):
      continue
    others.append((t0, t1, per))
  events.sort(key=lambda e: e["start"])
  # 書き出し
  rows = [{"番号": i + 1, "種類": e["kind"], "始まり": hms(e["start"]), "終わり": hms(e["end"]), "内容": e["text"],
           "見え方": e["vis"], "説明": ""} for i, e in enumerate(events)]
  path = answers_path(day)
  if look:
    path = folder / f"shake_day_{day:%Y%m%d}_下書き.csv"
  elif path.exists():
    path = folder / f"shake_day_{day:%Y%m%d}_下書き.csv"
    checks.append(f"etc/shake_day_{day:%Y%m%d}.csv がもうあるので、下書きは {path.name} に書いた(etc のほうは変えていない)")
  with open(path, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["番号", "種類", "始まり", "終わり", "内容", "見え方", "説明"])
    w.writeheader()
    w.writerows(rows)
  figs = plot_events(day, wf, events, others, folder)
  lines = [f"{day:%Y-%m-%d} の揺れの一覧の下書き: {path}", "",
           "確かめて直すこと:",
           "  ・見え方(はっきり・見える・弱い)と、終わりの時刻(下書きは揺れが見えなくなる所)",
           "  ・説明の列(空のまま。見どころを書く)。海外の地震の名前は日本語に直す",
           "  ・弱い地震は、図で見えなければ消す(番号は振り直す)。続けて起きた地震は 1 行にまとめてある",
           "  ・このページだけの見どころ・出し方は etc/oneday_<日>.csv(番号, 追加の説明, S波, 出し方)", ""]
  lines += [f"  ※ {c}" for c in checks]
  lines += ["", "揺れごとの根拠:"]
  lines += [f"  {i + 1:>2} {e['kind']} {hms(e['start'])}〜{hms(e['end'])} {e['vis']}  {e['why']}" for i, e in enumerate(events)]
  lines += ["", f"答えに入れていない、弱い地震(ふだんの {WEAK_RATIO:g}〜{ANSWER_RATIO:g} 倍。図で見えれば答えに足す):"]
  lines += [f"  {w}" for w in weak] or ["  なし"]
  lines += ["", "答えに入れていない、3 拠点以上で揺れが大きくなった所(列車・車・工事などか。地震なら答えに足す):"]
  lines += [f"  {hms(a)}〜{hms(b)}  " + " ".join(f"{station_names.full(k)} {v:.0f} 倍" for k, v in per.items()) for a, b, per in others] or ["  なし"]
  lines += ["", f"図: {folder}"]
  (folder / "確かめること.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
  print("\n".join(lines))
  print(f"図 {figs} 枚")

# 目盛りの値: top 以下でいちばん大きい 1・2・5 × 10^n
def nice_tick(top):
  e = 10 ** np.floor(np.log10(top))
  return next(m * e for m in (5, 2, 1) if m * e <= top)

def plot_events(day, wf, events, others, folder):
  import matplotlib
  matplotlib.use("Agg")
  import matplotlib.pyplot as plt
  import shake_oneday as so
  import station_names
  import logging
  logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
  plt.rcParams["font.family"] = ["Hiragino Sans", "Yu Gothic", "Meiryo", "sans-serif"]
  for old in folder.glob("*.png"):
    old.unlink()
  items = [(f"{i + 1:02d}_{e['kind']}", e["start"], e["end"], e.get("band") or so.KINDS.get(e["kind"], so.OTHER_KIND)["band"], e["text"])
           for i, e in enumerate(events)]
  items += [(f"確かめる_{hms(a).replace(':', '')}", a, b, (1.0, 10.0), "3 拠点以上で大きくなった揺れ") for a, b, _ in others]
  for name, a, b, band, text in items:
    if name.endswith("花火"):
      band = (0.5, 20.0)
    pad = max(30.0, (b - a) * 0.3)
    t0, t1 = max(0.0, a - pad), min(86400.0, b + pad)
    fig, axes = plt.subplots(len(wf), 1, figsize=(11, 6), sharex=True)
    ys = {nm: so.event_waves_raw(wf, nm, t0, t1, tuple(band)) for nm in wf}
    ys = {nm: y / 1000 for nm, y in ys.items()}          # nm/s → µm/s
    top = max((np.nanmax(np.abs(y)) for y in ys.values() if len(y) and np.isfinite(y).any()), default=1.0) or 1.0
    tick = nice_tick(top)
    for ax, (nm, y) in zip(axes, ys.items()):
      tt = t0 + np.arange(len(y)) / RATE
      ax.plot((tt - a) / 60 if b - a > 600 else tt - a, y, lw=0.5, color="#1f5f99")
      ax.set_ylim(-top, top)
      ax.set_yticks([-tick, 0, tick])
      ax.tick_params(axis="y", labelsize=7)
      ax.yaxis.set_label_position("right")
      ax.set_ylabel(station_names.full(nm), rotation=0, ha="left", va="center", fontsize=9)
      peak = np.nanmax(np.abs(y)) if len(y) and np.isfinite(y).any() else np.nan
      ax.text(0.005, 0.95, f"最大 {peak:.3g} µm/s({peak / 1e4:.2g} cm/s)" if np.isfinite(peak) and peak > 0 else "記録なし",
              transform=ax.transAxes, va="top", fontsize=7, color="#444")
      for x in (0, (b - a) / 60 if b - a > 600 else b - a):
        ax.axvline(x, color="#c62828", lw=0.8, ls="--")
    axes[0].set_title(f"{day:%Y-%m-%d} {name}  {hms(a)}〜{hms(b)}  {text}\n{band[0]:g}〜{band[1]:g} Hz の上下動(縦軸は µm/s、4 拠点で同じ倍率。1 µm/s = 0.0001 cm/s)、赤い点線が下書きの始まり・終わり",
                      fontsize=9)
    axes[-1].set_xlabel("始まりからの分" if b - a > 600 else "始まりからの秒")
    fig.tight_layout()
    fig.savefig(folder / f"{name}.png", dpi=90)
    plt.close(fig)
  return len(items)


# --- ページを作る ---

def build(day, skip_pdf):
  py = sys.executable
  d = f"{day:%Y-%m-%d}"
  if not answers_path(day).exists():
    print(f"etc/shake_day_{day:%Y%m%d}.csv がありません。先に draft で下書きを作って確かめてください")
    return
  steps = []
  if not skip_pdf:
    steps += [[py, str(SCRIPTS / "shake_day.py"), d, "--answers"], [py, str(SCRIPTS / "shake_day.py"), d, "--answers", "--no-clip"]]
  steps += [[py, str(SCRIPTS / "shake_day_web.py"), d], [py, str(SCRIPTS / "shake_oneday.py"), d]]
  for cmd in steps:
    print("$ " + " ".join(Path(c).name if i < 2 else c for i, c in enumerate(cmd)), flush=True)
    res = subprocess.run(cmd, cwd=SCRIPTS.parent)
    if res.returncode:
      print(f"  失敗しました(終了コード {res.returncode})")
      return
  print(f"\nできたもの(アップロードする): batch_plots/quiz/day/{day:%Y%m%d} と day/index.html(画面の版)、"
        f"{'' if skip_pdf else f'batch_plots/quiz/day_paper/{day:%Y%m%d}(紙の版)、'}"
        f"batch_plots/quiz/oneday/{day:%Y%m%d} と oneday/index.html")


def main():
  parser = argparse.ArgumentParser(description="「1日の記録」「ある有珠満点地震計の1日」の日を増やす(候補を探す・下書き・ページ作り)")
  sub = parser.add_subparsers(dest="cmd", required=True)
  p = sub.add_parser("find", help="候補の日を探す")
  p.add_argument("--from", dest="first", type=parse_day, help="この日から(省略すると記録のある最初の日)")
  p.add_argument("--to", dest="last", type=parse_day, help="この日まで(省略すると記録のある最後の日)")
  p.add_argument("--new", action="store_true", help="前に調べた最後の日(候補の日.csv)の次の日から探す")
  p.add_argument("--fetch", action="store_true", help="足りない気象庁の震源リストと USGS の地震の一覧を取得する")
  p.add_argument("--top", type=int, default=20, help="画面に出す日の数(既定 20)")
  p = sub.add_parser("draft", help="決めた日の揺れの一覧の下書きと、確かめる図を作る")
  p.add_argument("day", type=parse_day, help="日(例: 2026-11-12)")
  p.add_argument("--look", action="store_true", help="見るだけ。etc/ には書かず、下書きは batch_plots の日のフォルダにだけ書く")
  p = sub.add_parser("build", help="紙の記録・拡大して聴く・1日のページを作る")
  p.add_argument("day", type=parse_day, help="日(例: 2026-11-12)")
  p.add_argument("--skip-pdf", action="store_true", help="紙の記録(PDF)は作らない(時間がかかるため)")
  args = parser.parse_args()
  if args.cmd == "find":
    if args.new and args.first:
      parser.error("--new と --from は一緒に使えません")
    find(args.first, args.last, args.fetch, args.top, args.new)
  elif args.cmd == "draft":
    draft(args.day, args.look)
  else:
    build(args.day, args.skip_pdf)


if __name__ == "__main__":
  main()
