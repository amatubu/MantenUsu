# phone_shake.py(床に置いた iPhone の地震の記録を、揺れを体で感じる教材にする試作)のテスト
import json

import numpy as np

import phone_shake as ps
import speaker_test as sp


def fake_csv(path, p=20.0, s=30.0):
  # 発生の 10 秒前から 60 秒。雑音のうえに、P波(北、弱い)と S波(北東、強い)の 4 Hz の揺れ
  rate = ps.RATE
  t = np.arange(-10 * rate, 60 * rate) / rate
  rng = np.random.default_rng(1)
  n, e, u = (rng.normal(0, 0.003, t.size) for _ in range(3))
  wave = lambda t0, a: np.where(t >= t0, a * np.sin(2 * np.pi * 4 * t) * np.exp(-np.clip(t - t0, 0, None) / 8), 0)
  n += wave(p, 0.01) + wave(s, 0.1)
  e += wave(s, 0.1)
  rows = "\n".join(f"{a:.3f},{b:.5f},{c:.5f},{d:.5f}" for a, b, c, d in zip(t, n, e, u))
  path.write_text("# テスト\n# 発生 2026-12-11 21:58:22.500000(JST)からの秒。北 = X\n秒,北,東,上\n" + rows + "\n", encoding="utf-8")


def test_horizontal_and_cut(tmp_path):
  path = tmp_path / "q.csv"
  fake_csv(path)
  origin, t, (north, east, _) = ps.read_csv(path)
  assert origin.isoformat() == "2026-12-11T21:58:22.500000" and t[0] == -10
  _, _, az = ps.horizontal(t, north, east, 30.0)
  assert abs(az - 45) < 3                        # S波の揺れの向き(北東)
  time, x = ps.kiosk_cut(path, 20.0, 30.0, 5.0, 20.0)
  assert time == "2026-12-11 21:58:22" and len(x) == 20 * sp.WAVE_RATE
  rate = sp.WAVE_RATE
  pre, pw, sw = (np.abs(x[int(a * rate):int(b * rate)]).max() for a, b in ((0.5, 4.5), (5.5, 9), (15, 18)))
  assert pre < pw < sw and pw > 3 * pre          # 雑音は小さく、P波は感じられ、S波はもっと強い


def test_levels_and_haptic(tmp_path, monkeypatch):
  path = tmp_path / "q.csv"
  fake_csv(path)
  times, v = ps.levels(path, 20.0, 30.0, 5.0, 20.0)
  assert v.max() <= 1 and v[times < 4].mean() < 0.1 and v[(times > 6) & (times < 9)].mean() > 0.12 and v[(times > 15) & (times < 17)].max() > 0.9
  assert v[-1] == 0                              # 終わりは弱めて消す
  monkeypatch.setattr(ps, "PHONE", [("a", "q.csv", 20.0, 30.0, 5.0, 20.0, ("あ", "い", "う"), ("名前", "ひとこと", "説明"))])
  ps.write_haptic(tmp_path / "out", tmp_path)
  files = sorted(p.name for p in (tmp_path / "out").iterdir())
  assert files == ["20261211_215822_iphone_a_kukkiri.ahap", "20261211_215822_iphone_a_yawaraka.ahap", "index.html"]
  pattern = json.loads((tmp_path / "out" / files[0]).read_text(encoding="utf-8"))["Pattern"]
  assert pattern and all(e["Event"]["Time"] < 20 for e in pattern)
  assert "20261211_215822_iphone_a_kukkiri.ahap" in (tmp_path / "out" / "index.html").read_text(encoding="utf-8")


def test_phone_words():
  # 下の注意書きを、満点と iPhone が混ざるページに合わせる(展示のページの言葉が変わったら気づくように、無ければ止まる)
  import shake_kiosk as sk
  text = ps.phone_words(sk.PAGE_HTML)
  assert "📱は床に置いた iPhone" in text and "ぜんぶ(4 つ)" in text
  assert 'document.title = "📱 " + t.title;' in text and "<title>📱 " in text
