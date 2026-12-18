# stack_plot.py
# 1時間スタック波形(1分ごとに60段に並べた図)の計算と描画
import sys
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog
import numpy as np
import matplotlib.pyplot as plt
from obspy import UTCDateTime
from datetime import timedelta
from matplotlib.figure import Figure
from matplotlib.widgets import Button
from matplotlib.patches import Rectangle
from matplotlib.transforms import Bbox, TransformedBbox
from plot_common import NM_TO_CM, get_component_color
from log_common import log_message
import app_paths
import external_stations
import shortcuts
import station_names

STACK_ROWS = 60  # 1時間 = 60分 = 60段

COMP_ORDER = ["U", "N", "E"]   # 成分の並び順

COMPARE_MINUTES = [1, 2, 3, 4, 5, 10, 15, 20, 30]   # 右クリックメニューで選べる比較表示の長さ(分)

SAVE_DPI = 150   # 「画像を保存」の解像度(バッチ処理の画像と同じ)

# ボタンの状態ごとの色: (通常の色, マウスが乗ったときの色)
BTN_COLORS = {
  "selected": ("#9ec5f0", "#9ec5f0"),
  "normal":   ("#f0f0f0", "#e0e0e0"),
  "disabled": ("#d8d8d8", "#d8d8d8"),
}

# 拠点名と成分(U/N/E)に一致する最初のトレースを返す。無ければ None
def find_trace(stream, station, comp):
  for tr in stream:
    if tr.stats.station.lower() == station.lower() and tr.stats.channel[-1].upper() == comp.upper():
      return tr
  return None

# 1時間分のトレースを1分ごと(60本)に切り出す
#   trace    ... 1時間分のトレース
#   start_dt ... 1時間の開始日時(datetime)
#   戻り値    ... 60本のトレースのリスト(データが無い区間は0で埋める)
def slice_into_minutes(trace, start_dt):
  t0 = UTCDateTime(start_dt)
  return [
    trace.copy().trim(starttime=t0 + i * 60, endtime=t0 + (i + 1) * 60,
                      pad=True, fill_value=0)
    for i in range(STACK_ROWS)
  ]

# 60本全体での最大振幅(絶対値)を返す。全部0または空のときは 1.0
def calc_global_max(minute_traces):
  arrays = [tr.data for tr in minute_traces if len(tr.data) > 0]
  if not arrays:
    return 1.0
  global_max = np.max(np.abs(np.concatenate(arrays)))
  return global_max if global_max > 0 else 1.0

# 縦の大きさ(TODO 52)
#   最大で合わせる: その1時間の最大振幅の 1/MAX_DIVISOR を段の半分の高さにする(大きな揺れは上下の段にはみ出る)
#   下限あり: 上の値と「その1時間のふだんの揺れ(|速度| の中央値)の FLOOR_GAIN 倍」の大きいほうを段の半分の高さにする
#             (静かな1時間で雑音が段いっぱいに描かれないように。紙の1日の記録 shake_day.py と同じ 30 倍)
MAX_DIVISOR = 5.0
FLOOR_GAIN = 30.0
SCALE_LABELS = {False: "縦: 最大で合わせる", True: "縦: 下限あり"}

# その1時間のふだんの揺れ: |速度 - 中央値| の中央値(記録の直流のずれに左右されないように中央値を引く)
def typical_level(minute_traces):
  arrays = [np.asarray(tr.data, dtype=float) for tr in minute_traces if len(tr.data) > 0]
  if not arrays:
    return 0.0
  x = np.concatenate(arrays)
  x = x[np.isfinite(x)]
  if x.size == 0:
    return 0.0
  return float(np.median(np.abs(x - np.median(x))))

# 段の半分の高さにする振幅。戻り値 ... (段の半分の高さ, 最大振幅, 下限が効いたか)
def scale_height(minute_traces, floor=False):
  global_max = calc_global_max(minute_traces)
  half = global_max / MAX_DIVISOR
  if floor:
    low = typical_level(minute_traces) * FLOOR_GAIN
    if low > half:
      return low, global_max, True
  return half, global_max, False

# スタック図に、1時間の開始からの秒 [start, end] の区間を色の帯で重ねる(分をまたぐ区間は段ごとに分けて塗る)
#   text ... 区間の始まりに書く文字(None なら書かない。始まりがこの1時間より前なら書かない)
#   戻り値 ... 追加した図形のリスト(重ね表示を消すときに使う)
def add_span(ax, start, end, color, text=None, alpha=0.18):
  artists = []
  if end <= 0 or start >= STACK_ROWS * 60:
    return artists
  for row in range(max(0, int(start // 60)), min(STACK_ROWS, int(np.ceil(end / 60)))):
    x0, x1 = max(start - row * 60, 0), min(end - row * 60, 60)
    artists.append(ax.add_patch(Rectangle((x0, row - 0.5), x1 - x0, 1, color=color, alpha=alpha, lw=0, zorder=0)))
  if text and start >= 0:
    artists.append(add_label(ax, start, text, color))
  return artists

# スタック図の、1時間の開始からの秒 t の段に文字を書く(段の上端の高さ)
def add_label(ax, t, text, color):
  row, x = int(t // 60), t % 60
  return ax.text(x, row - 0.5, text, fontsize=6, color=color, va="bottom", ha="left", clip_on=True,
                 bbox=dict(facecolor="white", edgecolor="none", alpha=0.7, pad=0.5))

# 60段のスタック図(画面表示・画像保存で共通)
# 速く描けるよう、1つの軸に60本の線を並べる。i 分目の段は y = i を中心に描く(上が00分)
class StackFigure:
  # for_screen ... True: 画面表示用(上部に前後ボタン用の余白) / False: 画像保存用
  #   画像保存用はウィンドウを作らない図にする(1時間スタックの画面から保存するときに、余計なウィンドウを開かないため)
  def __init__(self, for_screen=True):
    figsize = (8.5, 10.0)   # 60本並べるため、ある程度の縦の高さを確保
    self.fig = plt.figure(figsize=figsize) if for_screen else Figure(figsize=figsize)

    if for_screen:
      # 画面用: 上部に「前後1時間」ボタンを置くので余白を広く取り、その左に最大振幅を表示
      self.fig.subplots_adjust(left=0.07, right=0.97, bottom=0.05, top=0.90)
      self.max_amp_text = self.fig.text(0.75, 0.925, "", fontsize=9, va="center", ha="right", color="#333333")
      # 縦の大きさの下限が効いているときの印(TODO 52)。最大振幅の下に出す
      self.scale_text = self.fig.text(0.75, 0.905, "", fontsize=8, va="center", ha="right", color="#1565c0")
    else:
      self.scale_text = None
      # 画像保存用: ボタンが無いので上の余白は小さく、最大振幅は右上に表示
      self.fig.subplots_adjust(left=0.07, right=0.97, bottom=0.05, top=0.94)
      self.max_amp_text = self.fig.text(0.95, 0.95, "", fontsize=9, va="center", ha="right", color="#333333")

    ax = self.fig.add_subplot(111)
    self.ax = ax
    # 縦軸: 段の番号(0〜59)。上が00分になるよう反転する
    ax.set_xlim(0, 60)
    ax.set_ylim(STACK_ROWS - 0.5, -0.5)
    # 縦軸の目盛りとして「何分目か(例: 00)」を表示
    ax.set_yticks(range(STACK_ROWS))
    ax.set_yticklabels([f"{i:02d}" for i in range(STACK_ROWS)], fontsize=6)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("Time [s (0-60s per trace)]", fontsize=10)
    # 10秒単位の縦線をグレーの実線で表示
    ax.grid(True, axis="x", which="major", linestyle="-", color="#cccccc", alpha=0.5)
    # 外枠
    for spine in ax.spines.values():
      spine.set_linewidth(0.8)
      spine.set_color("#333333")

    # 60段分の線。左右は枠で切り、上下は枠の外へのはみ出しも描く(大きな揺れが見えるように)
    clip = TransformedBbox(Bbox([[0, -1], [1, 2]]), ax.transAxes)
    self.lines = []
    for _ in range(STACK_ROWS):
      line, = ax.plot([], [], linewidth=0.3)
      line.set_clip_box(clip)
      self.lines.append(line)

  # 縦軸の値(マウス位置など)から、何段目(何分目)かを返す。範囲外は None
  def row_at(self, ydata):
    if ydata is None:
      return None
    row = int(round(ydata))
    return row if 0 <= row < STACK_ROWS else None

  # 1時間分の波形を描画する
  #   trace         ... 1時間分のトレース
  #   start_dt      ... 1時間の開始日時(datetime)
  #   station, comp ... 拠点名・成分(タイトル表示用)
  #   floor         ... True なら縦の大きさに下限を付ける(scale_height。TODO 52)
  def render(self, trace, start_dt, station, comp, floor=False):
    # 1. 1時間データを1分ごとにスライス
    minute_traces = slice_into_minutes(trace, start_dt)

    # 2. 共通の最大振幅とスケール計算
    #    最大振幅の 1/5 が段の半分の高さ(0.5)になる。大きな揺れは上下の段にはみ出る
    #    下限ありのときは、ふだんの揺れの 30 倍より小さくしない
    half_height, global_max, floored = scale_height(minute_traces, floor)
    note = f"下限: ふだんの揺れの {FLOOR_GAIN:g} 倍" if floored else ""
    if self.scale_text is not None:
      self.max_amp_text.set_text(f"最大振幅: {global_max * NM_TO_CM:.3e} cm/s")
      self.scale_text.set_text(note)
    else:
      self.max_amp_text.set_text(f"最大振幅: {global_max * NM_TO_CM:.3e} cm/s" + (f"({note})" if note else ""))

    # 3. 60本の波形のデータを差し替える(0分〜59分)。色は成分(U/N/E)ごと
    #    縦軸は下向きが正なので、符号を反転して上向きを正にする
    col = get_component_color(comp.upper())
    for i, (tr, line) in enumerate(zip(minute_traces, self.lines)):
      line.set_data(tr.times(), i - tr.data / half_height * 0.5)
      line.set_color(col)

    # ズームしていたら全体表示に戻す
    self.ax.set_xlim(0, 60)

    # 全体タイトル(この図のタイトルとして設定する)
    date_title = start_dt.strftime("%Y/%m/%d %H:00")
    self.fig.suptitle(f"有珠満点地震計 1時間スタック波形 ({date_title}) - チャンネル: {station_names.full(station)}.{comp}",
                      fontsize=12)

# 1時間スタック波形の表示ウィンドウ(前後の時間への移動・拠点と成分の切り替えつき)
#   start_dt      ... 最初に表示する1時間の開始日時(datetime)
#   station, comp ... 最初に表示する拠点名・成分(U/N/E)
#   load_stream   ... 日時を受け取り、その1時間分の全チャンネルのStreamを返す関数。
#                     失敗したら None を返す(エラー表示は関数側で行う)
#   channels      ... "拠点名.成分" のリスト(例: ["Hokudai.U", ...])。ボタンの一覧に使う
#   log           ... ログを受け取る関数(メッセージ文字列を1つ受け取る)
#   show_error    ... エラーメッセージを受け取って表示する関数
#   on_compare    ... 右クリックメニューで期間を選んだときに呼ぶ関数。
#                     (開始日時, 分数, 拠点名, 成分, このウィンドウ(Tk)) を受け取る。
#                     None なら右クリックメニューを出さない
#   on_view       ... 表示する時間・拠点・成分を変えて描けたときに呼ぶ関数(dt, 拠点, 成分)。最後に見た所を覚えておくのに使う
#   overlays      ... 重ね表示のリスト。1つごとにトグルボタンを作り、色の説明は「凡例」ボタンで出す
#                     (持つものは stack_overlays.py を参照)
class StackWindow:
  # 連続波形画像を開く観測点(external_stations.IMAGE_STATIONS の番号)。画面を閉じても次の画面で使う
  vnet_index = next(i for i, st in enumerate(external_stations.IMAGE_STATIONS) if st[0] == "V.KBBY")
  # 縦の大きさに下限を付けるか(TODO 52)。画面を閉じても次の画面で使う
  scale_floor = True   # はじめは「下限あり」(静かな1時間で雑音が段いっぱいに描かれない。2026-12-19 に変えた)

  def __init__(self, start_dt, station, comp, load_stream, channels,
               log=log_message, show_error=log_message, on_compare=None, overlays=(), on_view=None):
    # 表示中の状態(時刻・拠点・成分)
    self.dt = start_dt
    self.station = station
    self.comp = comp
    self.load_stream = load_stream
    self.log = log
    self.show_error = show_error
    self.on_compare = on_compare
    self.on_view = on_view
    # 右クリックメニューで選択中の範囲を示すハイライト(軸に追加した図形のリスト)
    self._highlights = []
    # 重ね表示(オンにしたものの名前と、描いた図形)
    self.overlays = list(overlays)
    self._overlay_on = set()
    self._overlay_artists = []

    # 直近に表示した1時間分のStream(同じ時間内の切り替えで読み直さないため)
    self._stream_dt = None
    self._stream = None

    # 拠点・成分の一覧(定義ファイル順。成分は U, N, E の順に並べる)
    self.stations = list(dict.fromkeys(ch.split(".", 1)[0] for ch in channels))
    comps = {ch.split(".", 1)[1] for ch in channels}
    self.comps = sorted(comps, key=lambda c: COMP_ORDER.index(c) if c in COMP_ORDER else 99)

    # 表示中の1時間にデータがある (拠点名(小文字), 成分(大文字)) の集合
    self.available = set()

    # 60段の図を作る(画面表示用)。Matplotlib の標準のツールバーは出さず、下に操作エリアを作る
    with plt.rc_context({"toolbar": "None"}):
      self.stack = StackFigure()
    self.fig = self.stack.fig

    # グラフ上部右側に「前の1時間」「次の1時間」ボタンを配置
    ax_prev = self.fig.add_axes([0.77, 0.91, 0.09, 0.03])  # [left, bottom, width, height]
    ax_next = self.fig.add_axes([0.88, 0.91, 0.09, 0.03])
    self.btn_prev = Button(ax_prev, "◀ -1h", color="#f0f0f0", hovercolor="#e0e0e0")
    self.btn_next = Button(ax_next, "+1h ▶", color="#f0f0f0", hovercolor="#e0e0e0")
    self.btn_prev.label.set_fontsize(9)
    self.btn_next.label.set_fontsize(9)
    self.btn_prev.on_clicked(lambda _event: self.move_hour(-1))
    self.btn_next.on_clicked(lambda _event: self.move_hour(+1))

    # グラフ上部左側に、拠点ボタン(上段)と成分ボタン(下段)を配置
    self.station_buttons = self._make_button_row(
      self.stations, y=0.930, width=0.085, on_click=self.set_station, label=station_names.short)
    self.comp_buttons = self._make_button_row(
      self.comps, y=0.905, width=0.06, on_click=self.set_comp)
    # 拠点ボタンの右に、縦の大きさの切り替えボタン(TODO 52)。押すたびに「最大で合わせる」と「下限あり」が入れ替わる
    ax_scale = self.fig.add_axes([0.07 + len(self.stations) * 0.09 + 0.02, 0.930, 0.15, 0.02])
    self.btn_scale = Button(ax_scale, SCALE_LABELS[StackWindow.scale_floor],
                            color=BTN_COLORS["normal"][0], hovercolor=BTN_COLORS["normal"][1])
    self.btn_scale.label.set_fontsize(8)
    self.btn_scale.on_clicked(lambda _event: self.toggle_scale())
    # 成分ボタンの右に、重ね表示のトグルボタンと「凡例」ボタンを配置
    self.overlay_buttons = {}
    self._legend_lines = []
    # 開いている凡例のウィンドウ(1つだけ開くため)
    self._legend_win = None
    if self.overlays:
      x0 = 0.07 + len(self.comps) * 0.065 + 0.03
      for i, ov in enumerate(self.overlays):
        ax = self.fig.add_axes([x0 + i * 0.085, 0.905, 0.08, 0.02])
        btn = Button(ax, ov.name)
        btn.label.set_fontsize(8)
        btn.on_clicked(lambda _event, o=ov: self.toggle_overlay(o))
        self.overlay_buttons[ov.name] = btn
      ax = self.fig.add_axes([x0 + len(self.overlays) * 0.085 + 0.01, 0.905, 0.06, 0.02])
      self.btn_legend = Button(ax, "凡例", color=BTN_COLORS["normal"][0], hovercolor=BTN_COLORS["normal"][1])
      self.btn_legend.label.set_fontsize(8)
      self.btn_legend.on_clicked(lambda _event: self.show_legend())

    # 横軸のズーム・ドラッグ・リセットを設定
    attach_zoom_pan(self.fig, self.stack.ax)

    # 右クリックで、クリックした分からの比較表示メニューを出す
    if on_compare is not None:
      self.fig.canvas.mpl_connect("button_press_event", self._on_right_click)

    # 図の下の操作エリア(画像の保存、防災科研のページの連続波形画像)
    self._vnet_info = None
    if hasattr(self.fig.canvas, "get_tk_widget"):
      self._make_controls()

    # ボタンなどが回収されないよう、図からこのウィンドウを参照しておく
    self.fig._stack_window = self

  # 図の下に操作エリアを作る(ほかの画面と同じく ttk のボタンを横に並べる)
  def _make_controls(self):
    canvas_widget = self.fig.canvas.get_tk_widget()
    frame = ttk.Frame(canvas_widget.master, padding=(10, 6))
    # 図より先に場所を取るので、ウィンドウを小さくしても操作エリアは隠れない
    frame.pack(side=tk.BOTTOM, fill=tk.X, before=canvas_widget)
    ttk.Button(frame, text=shortcuts.with_label("画像を保存", "s"), command=self.save_image).pack(side=tk.LEFT)
    ttk.Separator(frame, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=12)

    # 防災科研のページの連続波形画像(表示中の1時間・成分のもの)をブラウザで開く
    ttk.Label(frame, text="v-net の連続波形画像:").pack(side=tk.LEFT)
    names = [self._vnet_label(st) for st in external_stations.IMAGE_STATIONS]
    self._vnet_combo = ttk.Combobox(frame, values=names, state="readonly", width=26)
    self._vnet_combo.current(StackWindow.vnet_index)
    self._vnet_combo.bind("<<ComboboxSelected>>", self._on_vnet_selected)
    self._vnet_combo.pack(side=tk.LEFT, padx=(6, 0))
    ttk.Button(frame, text=shortcuts.with_label("開く", "g"), command=self.open_vnet_image).pack(side=tk.LEFT, padx=(6, 0))
    # 開く画像の時間と成分(表示に追従する)。数字の幅で文字の長さが変わり、操作エリアの幅につられてウィンドウの幅が
    # 変わらないように、欄の幅を決めておく(「2026/11/15 01時・U」が入る幅)
    self._vnet_info = ttk.Label(frame, text="", foreground="#555555", width=19, anchor=tk.W)
    self._vnet_info.pack(side=tk.LEFT, padx=(8, 0))
    win = canvas_widget.winfo_toplevel()
    self._bind_keys(win, frame)
    # 最初に開いた大きさのまま、表示を切り替えても中身につられてウィンドウの大きさが変わらないようにする
    #   (大きさを数字で決めると、Tk は中身の大きさに合わせ直さなくなる。手で大きさを変えるのはこれまでどおりできる)
    #   ウィンドウが画面に出る前は大きさが 1x1 なので、出てから(大きさが決まってから)留める。出る前に留めると 1x1 のままになる
    def fix_size(tries=0):
      try:
        if not win.winfo_ismapped() or win.winfo_width() <= 1:
          if tries < 100:   # 10 秒まで待つ
            win.after(100, lambda: fix_size(tries + 1))
          return
        win.geometry(f"{win.winfo_width()}x{win.winfo_height()}")
      except tk.TclError:
        pass   # 先に閉じられた
    win.after(100, fix_size)

  # キーボード操作(ショートカット)を割り当て、操作エリアの右に一覧を出す
  #   成分 U・N・E と、1時間前・後(←・→)は修飾キーなし。重ね表示の「地震」は ⌘E、「列車」は ⌘T(Windows は Ctrl)
  #   ⌘W(Ctrl+W)で閉じるのは Matplotlib の標準の操作
  OVERLAY_KEYS = {"地震": "e", "列車": "t"}
  def _bind_keys(self, win, frame):
    for comp in self.comps:
      shortcuts.bind(win, comp.lower(), lambda c=comp: self.set_comp(c), modifier=False)
    shortcuts.bind(win, "Left", lambda: self.move_hour(-1), modifier=False)
    shortcuts.bind(win, "Right", lambda: self.move_hour(+1), modifier=False)
    shortcuts.bind(win, "s", self.save_image)
    shortcuts.bind(win, "g", self.open_vnet_image)
    hints = [f"{'・'.join(self.comps)} 成分", f"{shortcuts.label('Left', False)}・{shortcuts.label('Right', False)} 1時間前・後"]
    for ov in self.overlays:
      key = self.OVERLAY_KEYS.get(ov.name)
      if key:
        shortcuts.bind(win, key, lambda o=ov: self.toggle_overlay(o))
        hints.append(f"{shortcuts.label(key)} {ov.name}")
    ttk.Label(frame, text="キー: " + "  ".join(hints), foreground="#555555").pack(side=tk.RIGHT)

  # 連続波形画像の観測点の、選ぶ欄に出す名前(例: KBBY 気象庁 北屏風山)
  @staticmethod
  def _vnet_label(st):
    code, _org, _net, _area, desc = st
    return f"{code[2:]}  {desc}"

  # 選んだ観測点を覚えておく(次に開く1時間スタックの画面でも同じものを選ぶ)
  def _on_vnet_selected(self, _event):
    StackWindow.vnet_index = self._vnet_combo.current()

  # 選んだ観測点の、表示中の1時間・成分の連続波形画像をブラウザで開く
  def open_vnet_image(self):
    code = external_stations.IMAGE_STATIONS[self._vnet_combo.current()][0]
    url = external_stations.image_url(code, self.dt, self.comp)
    self.log(f"v-net の連続波形画像を開きます: {code} {self.dt:%Y/%m/%d %H}時 {self.comp}  {url}")
    webbrowser.open(url)

  # 「画像を保存」: 表示中の1時間を、バッチ処理と同じ形の画像にして保存する
  #   オンにしている重ね表示と、横軸の拡大は今の表示のまま。上のボタンは入れない
  def save_image(self):
    trace = find_trace(self._stream, self.station, self.comp) if self._stream is not None else None
    if trace is None:
      self.show_error("保存できる波形がありません。")
      return
    out_dir = app_paths.BATCH_PLOTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = filedialog.asksaveasfilename(
      parent=self.fig.canvas.get_tk_widget().winfo_toplevel(), title="画像を保存",
      initialdir=str(out_dir), initialfile=f"stack_{self.dt:%Y%m%d_%H}_{self.station}_{self.comp}.png",
      defaultextension=".png", filetypes=[("PNG", "*.png"), ("PDF", "*.pdf"), ("SVG", "*.svg")])
    if not path:
      return
    # stack_overlays は stack_plot を使う train_day_plot を読み込むので、ここで読み込む
    from stack_overlays import draw_on_image
    stack = StackFigure(for_screen=False)
    stack.render(trace, self.dt, self.station, self.comp, floor=StackWindow.scale_floor)
    stack.ax.set_xlim(self.stack.ax.get_xlim())
    active = [ov for ov in self.overlays if ov.name in self._overlay_on]
    if active:
      draw_on_image(stack, active, self.dt, self.station, log=self.log)
    try:
      stack.fig.savefig(path, dpi=SAVE_DPI)
    except Exception as e:
      self.show_error(f"画像を保存できませんでした: {e}")
      return
    self.log(f"画像を保存しました: {path}")

  # 横一列のボタンを作って、{名前: Button} を返す
  #   label ... ボタンに出す文字を名前から作る関数(拠点の読み替え。押したときに渡すのは名前のまま)
  def _make_button_row(self, names, y, width, on_click, height=0.02, label=str):
    buttons = {}
    for i, name in enumerate(names):
      ax = self.fig.add_axes([0.07 + i * (width + 0.005), y, width, height])
      btn = Button(ax, label(name))
      btn.label.set_fontsize(8)
      btn.on_clicked(lambda _event, n=name: on_click(n))
      buttons[name] = btn
    return buttons

  # ボタンの見た目と、押せるかどうかを状態("selected"/"normal"/"disabled")に合わせる
  def _style_button(self, btn, state):
    color, hover = BTN_COLORS[state]
    btn.color = color
    btn.hovercolor = hover
    btn.ax.set_facecolor(color)
    btn.label.set_color("#999999" if state == "disabled" else "black")
    btn.set_active(state != "disabled")

  # その拠点・成分のデータが、表示中の1時間にあるか
  def _has(self, station, comp):
    return (station.lower(), comp.upper()) in self.available

  # 拠点・成分ボタンの状態を、選択中のチャンネルとデータの有無に合わせる
  def _refresh_buttons(self):
    # 拠点ボタン: その拠点のデータが1つでもあれば選べる
    for st, btn in self.station_buttons.items():
      if st == self.station:
        state = "selected"
      elif any(self._has(st, c) for c in self.comps):
        state = "normal"
      else:
        state = "disabled"
      self._style_button(btn, state)
    # 成分ボタン: 選択中の拠点に、その成分のデータがあれば選べる
    for c, btn in self.comp_buttons.items():
      if c == self.comp:
        state = "selected"
      elif self._has(self.station, c):
        state = "normal"
      else:
        state = "disabled"
      self._style_button(btn, state)
    # 重ね表示のボタン: オンなら選択中の色、使えないときは押せない
    for ov in self.overlays:
      ok, _reason = ov.available(self.dt, self.station)
      state = "disabled" if not ok else "selected" if ov.name in self._overlay_on else "normal"
      self._style_button(self.overlay_buttons[ov.name], state)
    self.fig.canvas.draw_idle()

  # 重ね表示のオン・オフを切り替える
  def toggle_overlay(self, ov):
    if ov.name in self._overlay_on:
      self._overlay_on.discard(ov.name)
    else:
      ok, reason = ov.available(self.dt, self.station)
      if not ok:
        self.log(f"{ov.name}の重ね表示は使えません: {reason}")
        return
      self._overlay_on.add(ov.name)
    self._apply_overlays()
    self._refresh_buttons()

  # オンにした重ね表示を描き直す(時間・拠点・成分を変えたときにも呼ぶ)
  def _apply_overlays(self):
    for artist in self._overlay_artists:
      artist.remove()
    self._overlay_artists = []
    legends = []
    for ov in self.overlays:
      if ov.name not in self._overlay_on:
        continue
      ok, reason = ov.available(self.dt, self.station)
      if not ok:
        legends.append(f"{ov.name}: {reason}")
        continue
      try:
        self._overlay_artists += ov.draw(self.stack.ax, self.dt, self.station, self._overlay_on)
        legends.append(ov.legend)
      except Exception as e:
        self.log(f"{ov.name}の重ね表示に失敗しました: {e}")
        legends.append(f"{ov.name}: 表示できませんでした({e})")
    self._legend_lines = legends
    self.fig.canvas.draw_idle()

  # 「凡例」ボタン: 重ね表示の色の説明を別のウィンドウに出す(オンにしていないものも含めて全部)
  def show_legend(self):
    text = "\n\n".join(ov.legend for ov in self.overlays)
    notes = [line for line in self._legend_lines if line not in [ov.legend for ov in self.overlays]]
    if notes:
      text += "\n\n今の表示で使えないもの:\n" + "\n".join(notes)
    if not hasattr(self.fig.canvas, "get_tk_widget"):
      self.log(text)
      return
    # 凡例のウィンドウは1つだけ開く(開いていれば中身を今の状態にして前に出す)
    win = self._legend_win
    if win is not None and win.winfo_exists():
      self._legend_label.config(text=text)
      win.deiconify()
      win.lift()
      return
    win = tk.Toplevel(self.fig.canvas.get_tk_widget())
    win.title("凡例(重ね表示の色)")
    self._legend_label = tk.Label(win, text=text, justify="left", anchor="w", padx=12, pady=10)
    self._legend_label.pack(fill="both")
    tk.Button(win, text="閉じる", command=win.destroy).pack(pady=(0, 10))
    self._legend_win = win

  # 選択中のチャンネルがこの時間に無いとき、代わりに表示する (拠点, 成分) を選ぶ。無ければ None
  def _pick_fallback(self, stream):
    avail = {(tr.stats.station.lower(), tr.stats.channel[-1].upper()) for tr in stream}
    # 今の拠点を優先し、定義ファイル順に探す
    for st in [self.station] + [s for s in self.stations if s != self.station]:
      for c in self.comps:
        if (st.lower(), c.upper()) in avail:
          return st, c
    return None

  # 現在の状態(時刻・拠点・成分)で描画し直す。成功したら True
  def update(self):
    # 1時間分のStreamを取得(同じ時間ならキャッシュを使う)
    if self._stream_dt == self.dt:
      stream = self._stream
    else:
      stream = self.load_stream(self.dt)
      if stream is None:
        return False

    trace = find_trace(stream, self.station, self.comp)
    if trace is None:
      # 選択中のチャンネルがこの時間に無いので、データのある別のチャンネルに切り替える
      fallback = self._pick_fallback(stream)
      if fallback is None:
        self.show_error(f"この時間には表示できるデータがありません: {self.dt.strftime('%Y/%m/%d %H:00')}")
        return False
      old_ch = f"{self.station}.{self.comp}"
      self.station, self.comp = fallback
      trace = find_trace(stream, self.station, self.comp)
      self.log(f"{old_ch} のデータが無いため、{self.station}.{self.comp} に切り替えました")

    # 成功したので、キャッシュと「データがあるチャンネル」の情報を更新
    self._stream_dt, self._stream = self.dt, stream
    self.available = {(tr.stats.station.lower(), tr.stats.channel[-1].upper()) for tr in stream}

    self.stack.render(trace, self.dt, self.station, self.comp, floor=StackWindow.scale_floor)
    self._apply_overlays()
    # ウィンドウのタイトル(既定の「Figure 1」の代わり。時間・拠点・成分の切り替えに追従)
    if self.fig.canvas.manager is not None:
      self.fig.canvas.manager.set_window_title(
        f"1時間スタック波形 - {station_names.full(self.station)}.{self.comp} ({self.dt.strftime('%Y/%m/%d %H:00')})")
    if self._vnet_info is not None:
      self._vnet_info.config(text=f"{self.dt:%Y/%m/%d %H}時・{self.comp}")
    self._refresh_buttons()
    self.log(f"スタック波形プロット完了: {self.station}.{self.comp} "
             f"({self.dt.strftime('%Y/%m/%d %H:00')})")
    return True

  # 状態(時刻・拠点・成分)を変更して描画し直す。失敗したら元に戻す
  def _change(self, dt=None, station=None, comp=None):
    old = (self.dt, self.station, self.comp)
    if dt is not None:
      self.dt = dt
    if station is not None:
      self.station = station
    if comp is not None:
      self.comp = comp
    if not self.update():
      self.dt, self.station, self.comp = old   # 表示は元のままなので、状態も戻す
    elif self.on_view is not None:
      self.on_view(self.dt, self.station, self.comp)

  # 縦の大きさを「最大で合わせる」と「下限あり」で切り替える(TODO 52)。横軸の拡大はそのまま
  def toggle_scale(self):
    StackWindow.scale_floor = not StackWindow.scale_floor
    self.btn_scale.label.set_text(SCALE_LABELS[StackWindow.scale_floor])
    xlim = self.stack.ax.get_xlim()
    if self.update():
      self.stack.ax.set_xlim(xlim)
      self.fig.canvas.draw_idle()

  # 指定した時間数だけ前後に移動する
  def move_hour(self, hours):
    self._change(dt=self.dt + timedelta(hours=hours))

  # 成分を切り替える(拠点は今のまま)
  def set_comp(self, comp):
    if comp != self.comp and self._has(self.station, comp):
      self._change(comp=comp)

  # 拠点を切り替える。成分は今のものを優先し、その拠点に無ければ最初に見つかる成分にする
  def set_station(self, station):
    if station == self.station:
      return
    comps_here = [c for c in self.comps if self._has(station, c)]
    if not comps_here:
      return
    self._change(station=station, comp=self.comp if self.comp in comps_here else comps_here[0])

  # 指定した段(分)の範囲をハイライトする。minutes が None ならハイライトを消す
  #   minute  ... 開始の段(0〜59)
  #   minutes ... 長さ(分)。この1時間の外にはみ出す分は表示しない
  def _set_highlight(self, minute, minutes=None):
    for patch in self._highlights:
      patch.remove()
    self._highlights = []
    if minutes is not None:
      last = min(minute + minutes, STACK_ROWS)   # この1時間の外は表示しない
      self._highlights.append(
        self.stack.ax.axhspan(minute - 0.5, last - 0.5, color="#ffd54f", alpha=0.35, zorder=0, lw=0))
    # メニュー表示中でもすぐ反映されるよう、その場で描画する
    self.fig.canvas.draw()
    self.fig.canvas.get_tk_widget().update_idletasks()

  # 右クリック: クリックした段(分)を開始時刻として、比較表示する長さを選ぶメニューを出す
  def _on_right_click(self, event):
    # Mac では Tk と Matplotlib の両方が左右のボタン番号を入れ替えるため、右ボタンが
    # 中ボタン(2)として届くことがある。中ボタンは他で使っていないので、両方で開く
    if event.button not in (2, 3) or event.inaxes is not self.stack.ax:
      return
    minute = self.stack.row_at(event.ydata)
    if minute is None:
      return
    # Tk のウィンドウでないとメニューを出せない
    gui = event.guiEvent
    if not hasattr(self.fig.canvas, "get_tk_widget") or gui is None:
      return

    start_dt = self.dt + timedelta(minutes=minute)
    station, comp = self.station, self.comp
    tk_widget = self.fig.canvas.get_tk_widget()
    window = tk_widget.winfo_toplevel()

    # メニューを選んだとき: ハイライトを消してから比較表示を呼ぶ
    def choose(minutes):
      self._set_highlight(minute)
      self.on_compare(start_dt, minutes, station, comp, window)

    menu = tk.Menu(tk_widget, tearoff=0)
    menu.add_command(label=f"{start_dt.strftime('%H:%M')} から全拠点を比較表示",
                     state=tk.DISABLED)
    menu.add_separator()
    first_item = menu.index(tk.END) + 1   # 期間の項目の先頭の位置
    for minutes in COMPARE_MINUTES:
      menu.add_command(label=f"{minutes}分間", command=lambda m=minutes: choose(m))

    # カーソルが乗っている項目に合わせて、その範囲をハイライトする
    def on_select(_event):
      active = menu.index("active")
      if active is None or active < first_item:
        self._set_highlight(minute)
      else:
        self._set_highlight(minute, COMPARE_MINUTES[active - first_item])
    menu.bind("<<MenuSelect>>", on_select)
    # メニューが閉じたらハイライトを消す(Windows / Linux)
    menu.bind("<Unmap>", lambda _event: self._set_highlight(minute))

    try:
      menu.tk_popup(gui.x_root, gui.y_root)
    finally:
      menu.grab_release()
    # Mac ではメニューが閉じるまで tk_popup から戻らないので、ここでハイライトを消す
    if sys.platform == "darwin":
      self._set_highlight(minute)

  # 初回描画をして画面に表示する(最初の描画に失敗したら閉じる)
  def show(self):
    if not self.update():
      plt.close(self.fig)
      return
    plt.show()

# 横軸(時間)のズーム・ドラッグ移動・リセットを設定する
#   fig  ... 図
#   ax   ... 波形の軸
#   xlim ... 全体の表示範囲(この外へは動かさない)
#   操作 ... ホイール: 拡大縮小 / 左ドラッグ: 横移動 / ダブルクリック: 全体表示に戻す
def attach_zoom_pan(fig, ax, xlim=(0, 60)):
  full_min, full_max = xlim
  full_width = full_max - full_min
  drag = {"dragging": False, "press_x": None, "start_xmin": None, "start_xmax": None}

  # X軸の範囲を設定して再描画
  def set_xlim(xmin, xmax):
    ax.set_xlim(xmin, xmax)
    fig.canvas.draw()
    fig.canvas.flush_events()

  # 表示幅を保ったまま、全体範囲の内側に収める
  def clamp(xmin, width):
    xmin = max(full_min, min(xmin, full_max - width))
    return xmin, xmin + width

  # ホイール: マウス位置を中心に拡大・縮小
  def on_scroll(event):
    # 波形の軸の上でのイベントだけを扱う(ボタンなど他の軸は無視)
    if event.inaxes is not ax or event.xdata is None:
      return
    if event.button == "down":
      scale = 1.2        # 縮小(表示範囲を広げる)
    elif event.button == "up":
      scale = 1 / 1.2    # 拡大(表示範囲を狭める)
    else:
      return

    cur_min, cur_max = ax.get_xlim()
    cur_width = cur_max - cur_min
    new_width = cur_width * scale

    if new_width >= full_width * 0.99:
      # ほぼ全体が見える幅になったら、全体表示に戻す
      new_min, new_max = full_min, full_max
    else:
      # 拡大しすぎ防止(全体の1%より狭くしない)
      if new_width < full_width * 0.01 and scale < 1:
        return
      # マウス位置が画面上で動かないように伸縮する
      ratio = (event.xdata - cur_min) / cur_width   # 左端からマウス位置までの割合
      new_min, new_max = clamp(event.xdata - new_width * ratio, new_width)
    set_xlim(new_min, new_max)

  # ボタン押下: ダブルクリックで全体表示、左ボタンでドラッグ開始
  def on_press(event):
    if event.inaxes is not ax:
      return
    if event.dblclick:
      set_xlim(full_min, full_max)
      return
    if event.button == 1:
      cur_min, cur_max = ax.get_xlim()
      drag.update(dragging=True, press_x=event.x,
                  start_xmin=cur_min, start_xmax=cur_max)

  # ドラッグ中: 開始時点の表示範囲を基準に、ピクセルの移動量を時間に換算して横移動
  def on_motion(event):
    if not drag["dragging"]:
      return
    width = drag["start_xmax"] - drag["start_xmin"]
    px_width = ax.bbox.width              # 軸の幅(ピクセル)
    dx = (drag["press_x"] - event.x) * width / px_width
    new_min, new_max = clamp(drag["start_xmin"] + dx, width)
    set_xlim(new_min, new_max)

  def on_release(event):
    drag["dragging"] = False
    drag["press_x"] = None

  fig.canvas.mpl_connect("scroll_event", on_scroll)
  fig.canvas.mpl_connect("button_press_event", on_press)
  fig.canvas.mpl_connect("motion_notify_event", on_motion)
  fig.canvas.mpl_connect("button_release_event", on_release)

# 単体テスト(実データ不要、画面も開かない)
if __name__ == "__main__":
  import matplotlib
  matplotlib.use("Agg")   # 画像に保存するだけ
  from datetime import datetime
  from obspy import Trace
  from plot_common import setup_japanese_font

  setup_japanese_font()
  start = datetime(2026, 8, 23, 22, 0, 0)
  tr = Trace(data=np.random.default_rng(0).normal(0, 1, 3600 * 100))
  tr.stats.sampling_rate = 100.0
  tr.stats.starttime = UTCDateTime(start)
  tr.stats.station = "TEST"
  tr.stats.channel = "U"
  tr.data[100 * 1800: 100 * 1810] *= 20    # 30分ごろに大きな揺れ

  assert len(slice_into_minutes(tr, start)) == 60
  stack = StackFigure(for_screen=False)
  stack.render(tr, start, "TEST", "U")
  stack.fig.savefig("stack_test.png", dpi=100)
  print("OK: stack_test.png")
