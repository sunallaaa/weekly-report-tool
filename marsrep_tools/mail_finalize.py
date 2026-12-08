# -*- coding: utf-8 -*-
"""mailxl.py 결과(mail.html)를 Gmail 초안용 HTML 로 다듬는다. 글자·숫자는 바꾸지 않는다.
사용: python3 mail_finalize.py <mail.html> <out.html>

Gmail 이 지우거나 무시하는 서식을 Gmail 이 지키는 방식으로 바꾼다 (2026-12-08 담당자 확정 서식).
  - 줄바꿈·공백 압축
  - <span style="color"> → <font color>
  - 이중 이스케이프(&amp;lt; 등) 복원 — 코멘트의 <ADVoost> 표기 깨짐 방지
  - 성과 표 16개: 모두 같은 너비(890px)·같은 열 너비, 모든 칸 가운데 정렬, 회색(#bfbfbf) 테두리
    · 테두리: table bgcolor=#bfbfbf + cellspacing=1, 흰 칸은 td bgcolor=#ffffff (Gmail 은 CSS border 색을 지움)
    · 정렬: td 마다 align=center (Gmail 은 tr 정렬을 무시)
    · 열 너비: 헤더(WEEK) 줄 td 에 width
  - 결과가 100KB 를 넘으면 중단 (Gmail 은 102KB 초과 본문을 잘라 보여줌)
"""
import sys, re, html

COLS = [178, 74, 58, 58, 56, 82, 84, 104, 60, 62, 62]   # WEEK IMPS CLICK CTR CPC COST TRANS SALES CPA CVR ROAS
BORDER = '#bfbfbf'
LIMIT = 100_000


def text(x):
    return re.sub(r'\s+', '', html.unescape(re.sub('<[^>]+>', '', x)))


def fix_table(m):
    t = m.group(0)
    t = re.sub(r'<table[^>]*>', '<table width="%d" border="0" cellpadding="3" cellspacing="1" bgcolor="%s" '
               'style="font-size:9pt">' % (sum(COLS) + len(COLS) + 1, BORDER), t, count=1)
    rows = re.findall(r'<tr[^>]*>.*?</tr>', t, flags=re.S)
    hdr = [r for r in rows if '>WEEK<' in r]
    assert len(hdr) == 1, '헤더(WEEK) 줄을 찾지 못함'
    hdr = hdr[0]

    def fix_tr(r):
        row = r.group(0); i = [0]
        n = len(re.findall(r'<td', row))
        assert n in (1, len(COLS)), '열 수 %d' % n

        def fix_td(c):
            a = re.sub(r'\s(align|width)="[^"]*"', '', c.group(1))
            if 'bgcolor' not in a: a += ' bgcolor="#ffffff"'
            w = ''
            if row == hdr: w = ' width="%d"' % COLS[i[0]]; i[0] += 1
            return '<td%s%s align="center">' % (a, w)
        return re.sub(r'<td([^>]*)>', fix_td, row)
    return re.sub(r'<tr[^>]*>.*?</tr>', fix_tr, t, flags=re.S)


def finalize(h):
    t0 = text(re.sub(r'&amp;(lt|gt|amp|quot);', r'&\1;', h))
    s = re.sub(r'\s*\n\s*', '', h)
    s = re.sub(r'<span style="color:(#[0-9a-fA-F]{6})">(.*?)</span>', r'<font color="\1">\2</font>', s)
    s = re.sub(r'<tr style="text-align:center;?([^"]*)">', lambda m: '<tr align="center"%s>' % (' style="%s"' % m.group(1) if m.group(1) else ''), s)
    s = re.sub(r'&amp;(lt|gt|amp|quot);', r'&\1;', s)
    s = re.sub(r'<table.*?</table>', fix_table, s, flags=re.S)
    assert text(s) == t0, '본문 글자가 달라짐'
    return s


if __name__ == '__main__':
    src, dst = sys.argv[1:3]
    h = open(src, encoding='utf-8').read()
    s = finalize(h)
    b = len(s.encode('utf-8'))
    print('표 %d개, %d바이트' % (s.count('<table'), b))
    if b > LIMIT: sys.exit('중단: %d바이트 > %d (Gmail 잘림 위험)' % (b, LIMIT))
    open(dst, 'w', encoding='utf-8').write(s)
