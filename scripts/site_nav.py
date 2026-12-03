# Web ツールの各ページに、一覧のページ(index.html)へ戻るリンクを入れる
#   公開するときの並び(一覧の index.html と同じ場所に quiz.html など、day/・oneday/・haptic/・howto/ はその下のフォルダ)に合わせて、
#   depth にページが一覧から何段下にあるかを渡す(quiz.html は 0、day/index.html は 1、day/<日>/index.html は 2)
#   置く場所: ページに <!--home--> があればそこ、なければ最初の <main>・<header> の中の先頭、それもなければ <body> の直後
import re

LABEL = "← ツールの一覧へ"
MARK = "<!--home-->"
LINK_STYLE = "color:inherit;opacity:.75;text-decoration:none;font-weight:normal;font-size:13px"


def home_link(depth=0, extra=(), inline=False):
  up = "../" * depth
  links = [(f"{up}index.html", LABEL), *extra]
  body = ' <span style="opacity:.4">・</span> '.join(f'<a href="{href}" style="{LINK_STYLE}">{text}</a>' for href, text in links)
  if inline:   # ページの nav や div の見た目を受けないよう、span・p で囲む
    return f'<span class="home-link" style="margin:0 8px 0 0;white-space:nowrap">{body}</span>'
  return f'<p class="home-link" style="margin:0 0 6px;padding:0;line-height:1.6">{body}</p>'


# depth: 一覧からの段数。extra: 一覧の後ろに並べるリンク((href, 文字) の並び)
def add_home_link(page, depth=0, extra=()):
  if 'class="home-link"' in page:
    return page
  if MARK in page:
    return page.replace(MARK, home_link(depth, extra, inline=True), 1)
  body = re.search(r"<body[^>]*>", page)
  start = body.end() if body else 0
  tag = re.compile(r"<(main|header)\b[^>]*>").search(page, start)
  at = tag.end() if tag else start
  return page[:at] + "\n" + home_link(depth, extra) + page[at:]
