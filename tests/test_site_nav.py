# 一覧のページへ戻るリンク(site_nav.py)のテスト
import site_nav


# 段数に合わせて上のフォルダの index.html を指す。<main> があればその中の先頭に置く
def test_link_goes_up_by_depth():
  page = "<html><body>\n<main id=\"list\">\n<h1>t</h1></main></body></html>"
  out = site_nav.add_home_link(page, 2, [("../index.html", "日の一覧へ")])
  assert 'href="../../index.html"' in out and 'href="../index.html"' in out
  assert out.index('class="home-link"') > out.index("<main") and out.index('class="home-link"') < out.index("<h1>")
  assert site_nav.add_home_link(out, 2) == out   # 2 回入れない
  assert 'href="index.html"' in site_nav.add_home_link("<body><p>x</p></body>")


# <!--home--> があれば、そこに行の中の形で置く
def test_mark_is_replaced_inline():
  out = site_nav.add_home_link("<body><main><div id=\"top\"><!--home--><h1>t</h1></div></main></body>", 1)
  assert "<!--home-->" not in out and '<span class="home-link"' in out and out.index("home-link") < out.index("<h1>")
