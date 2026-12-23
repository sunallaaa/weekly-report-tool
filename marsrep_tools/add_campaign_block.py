# -*- coding: utf-8 -*-
"""GFA 시트에 신규 캠페인 표 전체를 기존 캠페인 표를 본떠 추가 (XML 단위, openpyxl 저장 없음).

추가하는 것 (기본 위치 = 본뜬 캠페인 바로 아래, 뒤 번호는 하나씩 밀림)
  ① 코멘트 칸     : '<본뜬 라벨>' 섹션 아래에 '<신규 라벨>' + 코멘트 2줄 + 빈 줄
  ② Monthly 성과  : 'N. 본뜬 캠페인' 표(빈행 2·라벨·헤더·월 행·MoM·YoY) 복제
                    — 당월 행만 누적 성과 표를 참조, 이전 달은 빈칸
  ③ 누적 성과 표  : 본뜬 캠페인 줄 아래 한 줄 (월예산 M열 = --budget, 본뜬 캠페인 M열 = --tpl-budget)
  ④ Weekly 성과   : 'N. 본뜬 캠페인' 주차 표 복제 — 주차 행은 일자 표 SUMIF
  ⑤ 일자 별 성과  : 마지막 캠페인 열 묶음 오른쪽에 10열(IMPS~ROAS) 추가, 일 합계(C·D·G·H·I)에 더함

수식 참조는 데이터팀 xlsxrows(insert/copy 의미 구분)로 옮기고, 다른 시트의 이 시트 참조도 옮긴다.
조건부 서식·병합 셀·dimension 이동. 새 수식 셀 캐시는 RAW 에 신규 캠페인 행이 없으면 0 (적재일 이후 날짜는 캐시 없음).

사용: add_campaign_block.py <marsrep> <in.xlsx> <out.xlsx> --sheet 'NAVER GFA_Conf'
        --tpl '(Mars Conf) ADVoost 쇼핑' --new '(Mars Conf) ADVoost 쇼핑_new'
        --budget <신규 월예산> --tpl-budget <본뜬 캠페인 월예산>   (값은 시트 '월예산' 탭에서, 저장소에 적지 않음)
이미 신규 캠페인 표가 있으면 아무것도 하지 않고 끝낸다(한 번만 실행).
"""
import sys, re, argparse, datetime as dt

ap = argparse.ArgumentParser()
ap.add_argument('pkg'); ap.add_argument('src'); ap.add_argument('dst')
ap.add_argument('--sheet', required=True); ap.add_argument('--tpl', required=True)
ap.add_argument('--new', required=True)
ap.add_argument('--budget', type=float, required=True)
ap.add_argument('--tpl-budget', type=float)
a = ap.parse_args()
sys.path.insert(0, a.pkg)
import xlsxrows as X
from core.xlsxpatch import Workbook
from core.sheetmap import sheet_map, shared_strings
from core import raw as R, config_mars as M

wb = Workbook(a.src); sm = sheet_map(wb); ss = shared_strings(wb)
SH = a.sheet; sx = sm[SH]
pref = re.match(r'^\(Mars [^)]*\)\s*', a.tpl).group(0)
TPL_S, NEW_S = a.tpl[len(pref):], a.new[len(pref):]          # 'ADVoost 쇼핑' / 'ADVoost 쇼핑_new'
rows_raw = R.parse(wb, sm[M.RAW_SHEET]); maxd = max(r['date'] for r in rows_raw)
new_raw = [r for r in rows_raw if r['camp'] == a.new]
EPOCH = dt.date(1899, 12, 30)

# ── sharedStrings ───────────────────────────────────────────────
sst = wb.text('xl/sharedStrings.xml')
items = re.findall(r'<si>.*?</si>', sst, re.S)
added = []
def sidx(txt):
    key = '<si><t>%s</t></si>' % X.esc(txt)
    if key in items: return items.index(key)
    items.append(key); added.append(key); return len(items) - 1

head, rows, tail = X.split_sheet(wb.text(sx))
def _cell(r, c):
    m = re.search(r'<c r="%s%d"([^>]*?)(?:/>|>(.*?)</c>)' % (c, r), rows.get(r, ''), re.S)
    return m
def val(r, c):
    m = _cell(r, c)
    if not m: return None
    attr, body = m.group(1), m.group(2) or ''
    v = re.search(r'<v>(.*?)</v>', body)
    if 't="s"' in attr and v: return ss[int(v.group(1))]
    if 'inlineStr' in attr: return ''.join(re.findall(r'<t[^>]*>(.*?)</t>', body, re.S))
    if v:
        try: return float(v.group(1))
        except ValueError: return v.group(1)
    return None
B = {r: val(r, 'B') for r in rows}
B = {r: (v.strip() if isinstance(v, str) else v) for r, v in B.items()}
if a.new in B.values():
    raise SystemExit('이미 %s 표가 있습니다 — 건너뜀 (입력 파일을 그대로 쓰십시오)' % a.new)
def find(pred, lo=0, hi=10 ** 6):
    for r in sorted(rows):
        if lo <= r <= hi and pred(B.get(r)): return r
    raise SystemExit('찾지 못함: %s' % pred)
isS = lambda s: (lambda v: isinstance(v, str) and v == s)

# ── 위치 탐지 (원본 행 번호) ─────────────────────────────────────
c_lab = find(isS('<%s>' % TPL_S.split()[0])) if any(B.get(r) == '<%s>' % TPL_S.split()[0] for r in rows) \
    else find(isS('<%s>' % TPL_S))
r_month = find(isS('Monthly 성과')); r_week = find(isS('Weekly 성과'))
r_cum = find(isS(a.tpl)); r_daily = find(lambda v: isinstance(v, str) and v.startswith('<') and '일자 별 성과' in v)
m_lab = find(lambda v: isinstance(v, str) and re.match(r'^\d+\.\s*%s$' % re.escape(TPL_S), v), r_month, r_week)
m_end = find(isS('YoY'), m_lab)
w_lab = find(lambda v: isinstance(v, str) and re.match(r'^\d+\.\s*%s$' % re.escape(TPL_S), v), r_week, r_daily)
w_end = find(isS('WoW'), w_lab)
assert all(B.get(c_lab + k) for k in (1, 2)) and not B.get(c_lab + 3), '코멘트 섹션 형태가 다름'
assert not B.get(m_lab - 1) and not B.get(m_lab - 2) and not B.get(w_lab - 1) and not B.get(w_lab - 2)
hdr_d = r_daily + 1                      # DAY 헤더 행 (원본: 474)
key_r, lab_r = r_daily - 1, r_daily      # 472(매체·캠페인 키) / 473(표시 라벨)
# 일자 표 열 묶음
def cn(s): return X.colnum(s)
def cl(n): return X.colname(n)
grp = sorted(cn(m.group(1)) for m in re.finditer(r'<c r="([A-Z]+)%d"[^>]*t="s"' % lab_r, rows[lab_r])
             if cn(m.group(1)) >= cn('M'))
tpl_c0 = [g for g in grp if val(key_r, cl(g)) == a.tpl][0]
new_c0 = max(grp) + 10
TC = [cl(tpl_c0 + i) for i in range(10)]; NC = [cl(new_c0 + i) for i in range(10)]
d_first = hdr_d + 1; d_total = find(isS('TOTAL'), d_first); d_last = d_total - 1
media_ref = re.search(r"'%s'!\$([A-Z]+)\$%d,RAW_all!\$C" % (re.escape(SH), key_r),
                      re.search(r'<c r="%s%d"[^>]*>(.*?)</c>' % (TC[0], d_last), rows[d_last], re.S).group(1))
MEDIA_COL = media_ref.group(1) if media_ref else 'L'
print('탐지: 코멘트 <%s> %d행 · Monthly %d~%d · 누적 %d · Weekly %d~%d · 일자 %d~%d(TOTAL %d) · 열 %s→%s'
      % (TPL_S, c_lab, m_lab, m_end, r_cum, w_lab, w_end, d_first, d_last, d_total, TC[0], NC[0]))
for r in (key_r, lab_r, hdr_d) + tuple(range(d_first, d_total + 1)):
    for c in NC:
        m = _cell(r, c)
        assert not m or not re.search(r'<v>|<f|<is>', m.group(2) or ''), '새 열 %s%d 비어 있지 않음' % (c, r)

# ── 1) 원본 좌표에서: 일자 표 새 열 + 일 합계 ──────────────────
def put(r, c, xml_cell):
    t = rows[r]; m = _cell(r, c)
    if m: rows[r] = t[:m.start()] + xml_cell + t[m.end():]
    else:  # 열 순서대로 삽입
        cells = list(re.finditer(r'<c r="([A-Z]+)%d"' % r, t))
        pos = next((x.start() for x in cells if cn(x.group(1)) > cn(c)), t.rindex('</row>'))
        rows[r] = t[:pos] + xml_cell + t[pos:]
def style(r, c):
    m = _cell(r, c); s = m and re.search(r's="\d+"', m.group(1)); return (' ' + s.group(0)) if s else ''
def fcell(r, c, f, s, cache=None):
    v = '' if cache is None else '<v>%s</v>' % (('%d' % cache) if float(cache).is_integer() else repr(float(cache)))
    return '<c r="%s%d"%s><f>%s</f>%s</c>' % (c, r, s, X.esc(f), v)
def scell(r, c, txt, s):
    return '<c r="%s%d"%s t="s"><v>%d</v></c>' % (c, r, s, sidx(txt))
for i, c in enumerate(NC):
    put(key_r, c, scell(key_r, c, a.new, style(key_r, TC[i])) if i == 0 else '<c r="%s%d"%s/>' % (c, key_r, style(key_r, TC[i])))
    put(lab_r, c, scell(lab_r, c, a.new, style(lab_r, TC[i])) if i == 0 else '<c r="%s%d"%s/>' % (c, lab_r, style(lab_r, TC[i])))
    hm = _cell(hdr_d, TC[i]); put(hdr_d, c, re.sub(r'r="%s%d"' % (TC[i], hdr_d), 'r="%s%d"' % (c, hdr_d), hm.group(0)))
RAWCOL = {0: 'K', 1: 'L', 4: 'M', 5: 'N', 6: 'O'}
RATIO = {2: (1, 0), 3: (4, 1), 7: (4, 5), 8: (5, 1), 9: (6, 4)}      # 분자, 분모 (열 오프셋)
def dsum(r, lo, hi, key):
    return sum(x[key] for x in new_raw if lo <= x['date'] <= hi)
for r in range(d_first, d_last + 1):
    dv = val(r, 'B'); ds = (EPOCH + dt.timedelta(days=int(dv))).isoformat() if isinstance(dv, float) else None
    known = ds is not None and ds <= maxd
    for i, c in enumerate(NC):
        if i in RAWCOL:
            f = ("SUMIFS(RAW_all!%s:%s,RAW_all!$G:$G,'%s'!$%s$%d,RAW_all!$C:$C,'%s'!$%s$%d,RAW_all!$F:$F,'%s'!$B%d)"
                 % (RAWCOL[i], RAWCOL[i], SH, MEDIA_COL, key_r, SH, NC[0], key_r, SH, r))
            key = {0: 'imp', 1: 'clk', 4: 'cost', 5: 'cv', 6: 'rev'}[i]
            cache = (dsum(r, ds, ds, key) / (1.1 if key == 'cost' else 1)) if known else None
        else:
            n_, d_ = RATIO[i]; f = 'IFERROR(%s%d/%s%d,)' % (NC[n_], r, NC[d_], r); cache = 0 if known else None
        put(r, c, fcell(r, c, f, style(r, TC[i]), cache))
# 합계 행
mrow = re.search(r'SUM\(%s(\d+):%s(\d+)\)' % (TC[0], TC[0]), X.unesc(re.search(r'<c r="%s%d"[^>]*>(.*?)</c>' % (TC[0], d_total), rows[d_total], re.S).group(1)))
s0, s1 = int(mrow.group(1)), int(mrow.group(2))
for i, c in enumerate(NC):
    f = ('SUM(%s%d:%s%d)' % (c, s0, c, s1)) if i in RAWCOL else 'IFERROR(%s%d/%s%d,)' % (NC[RATIO[i][0]], d_total, NC[RATIO[i][1]], d_total)
    put(d_total, c, fcell(d_total, c, f, style(d_total, TC[i])))
# 일 합계(C·D·G·H·I) — 공유수식을 먼저 명시 수식으로 풀고 새 열을 더한다
simap = X.si_map(X.join_sheet(head, rows, tail))
tgt = {si for si, (c, r, f) in simap.items() if c in ('C', 'D', 'G', 'H', 'I') and d_first <= r <= d_total}
sub = {si: simap[si] for si in tgt}
for r in rows: rows[r] = X.expand_followers(rows[r], sub, r)
left = [si for si in tgt if re.search(r'<f t="shared"[^>]*si="%s"[^>]*/>' % si, X.join_sheet(head, rows, tail))]
assert not left, '남은 공유수식 follower %s' % left
for r in range(d_first, d_total + 1):
    for c, k in (('C', 0), ('D', 1), ('G', 4), ('H', 5), ('I', 6)):
        m = _cell(r, c)
        if not m or '<f' not in (m.group(2) or ''): continue
        fm = re.search(r'<f([^>]*?)(?<!/)>(.*?)</f>', m.group(2), re.S)
        f = X.unesc(fm.group(2))
        if r == d_total: continue                                   # TOTAL 은 SUM(C..) 그대로 (새 열은 C 에 포함)
        assert '%s%d' % (TC[k], r) in f, (r, c, f)
        nf = f + '+%s%d' % (NC[k], r)
        body = m.group(2)
        body = body[:fm.start()] + '<f>%s</f>' % X.esc(nf) + body[fm.end():]   # shared master → 명시 수식
        rows[r] = rows[r][:m.start()] + '<c r="%s%d"%s>%s</c>' % (c, r, m.group(1), body) + rows[r][m.end():]

# ── 2) 행 삽입 매핑 ─────────────────────────────────────────────
INS = sorted([(c_lab + 4, 4), (m_end + 1, m_end - m_lab + 3), (r_cum + 1, 1), (w_end + 1, w_end - w_lab + 3)])
def mp(r): return r + sum(n for at, n in INS if r >= at)
new = {}
for r, x in rows.items():
    new[mp(r)] = X.renumber_row(X.map_row_formulas(x, SH, mp, 'insert'), mp(r))
def copy_row(src_final, dst_final):
    x = new[src_final]
    x = X.strip_cache(X.map_row_formulas(x, SH, None, 'copy', dst_final - src_final))
    return X.renumber_row(x, dst_final)
def setc(r, c, **kw):
    new[r], ok = X.set_cell(new[r], c, **kw)
    if not ok:  # 셀이 없으면 빈 셀 추가 후 설정
        t = new[r]; pos = next((m.start() for m in re.finditer(r'<c r="([A-Z]+)%d"' % r, t) if cn(m.group(1)) > cn(c)), t.rindex('</row>'))
        new[r] = t[:pos] + '<c r="%s%d"/>' % (c, r) + t[pos:]
        new[r], ok = X.set_cell(new[r], c, **kw)
def setcache(r, c, v):
    m = re.search(r'<c r="%s%d"([^>]*)>(<f>.*?</f>)</c>' % (c, r), new[r], re.S)
    if m:
        vv = ('%d' % v) if float(v).is_integer() else repr(float(v))
        new[r] = new[r][:m.start()] + '<c r="%s%d"%s>%s<v>%s</v></c>' % (c, r, m.group(1), m.group(2), vv) + new[r][m.end():]
def sstr(r, c, txt):
    m = re.search(r'<c r="%s%d"([^>]*?)(?:/>|>(.*?)</c>)' % (c, r), new[r], re.S)
    s = re.search(r's="\d+"', m.group(1)); s = (' ' + s.group(0)) if s else ''
    new[r] = new[r][:m.start()] + '<c r="%s%d"%s t="s"><v>%d</v></c>' % (c, r, s, sidx(txt)) + new[r][m.end():]
METR = ('C', 'D', 'G', 'H', 'I'); DCOL = dict(zip(METR, (NC[0], NC[1], NC[4], NC[5], NC[6])))

# ① 코멘트
at = c_lab + 4; base = mp(c_lab)
for k in range(4):
    new[at + k] = X.renumber_row(new[base + k], at + k)
sstr(at, 'B', '<%s>' % NEW_S); setc(at + 1, 'B', text='-'); setc(at + 2, 'B', text='-')
# ③ 누적 (먼저 — Monthly 가 참조)
cum_t, cum_n = mp(r_cum), mp(r_cum + 1) - 1
new[cum_n] = copy_row(cum_t, cum_n); sstr(cum_n, 'B', a.new)
fin = lambda r: mp(r)
for c in METR: setc(cum_n, c, formula='$%s$%d' % (DCOL[c], fin(d_total)))
setc(cum_n, 'M', value=int(a.budget) if float(a.budget).is_integer() else a.budget)
if a.tpl_budget is not None:
    setc(cum_t, 'M', value=int(a.tpl_budget) if float(a.tpl_budget).is_integer() else a.tpl_budget)
# 캐시: 당월 누적 = RAW 신규 캠페인 당월 합 (없으면 0)
mon = maxd[:7]
agg = {k: sum(x[k] for x in new_raw if x['date'][:7] == mon) for k in ('imp', 'clk', 'cost', 'cv', 'rev')}
agg['cost'] /= 1.1
for c, k in zip(METR, ('imp', 'clk', 'cost', 'cv', 'rev')): setcache(cum_n, c, agg[k])
# ② Monthly
n_m = m_end - m_lab + 3; m_at = mp(m_end + 1) - n_m; m_tpl0 = mp(m_lab - 2)
for k in range(n_m):
    new[m_at + k] = copy_row(m_tpl0 + k, m_at + k)
ml = m_at + 2; sstr(ml, 'B', '%d. %s' % (int(re.match(r'\d+', B[m_lab]).group(0)) + 1, NEW_S))
for r in range(ml + 2, m_at + n_m - 2):           # 월 행
    if r == m_at + n_m - 3:                        # 당월(마지막 월) 행 → 누적 줄 참조
        for c in METR: setc(r, c, formula='$%s$%d' % (c, cum_n))
    else:
        for c in ('C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L'): setc(r, c)
# ④ Weekly
n_w = w_end - w_lab + 3; w_at = mp(w_end + 1) - n_w; w_tpl0 = mp(w_lab - 2)
for k in range(n_w):
    new[w_at + k] = copy_row(w_tpl0 + k, w_at + k)
wl = w_at + 2; sstr(wl, 'B', '%d. %s' % (int(re.match(r'\d+', B[w_lab]).group(0)) + 1, NEW_S))
fd0, fd1 = fin(d_first), fin(d_total)      # 기존 주차 수식과 같은 범위(TOTAL 행 포함)
wk_rows = []
for r in range(wl + 2, w_at + n_w - 1):
    av = re.search(r'<c r="A%d"[^>]*>(?:<f[^>]*>.*?</f>)?<v>([^<]+)</v>' % r, new[r])
    if not av:
        for c in ('C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L'): setc(r, c)
        continue
    wk_rows.append(r)
    for c in METR: setc(r, c, formula='SUMIF($A$%d:$A$%d,$A%d,%s$%d:%s$%d)' % (fd0, fd1, r, DCOL[c], fd0, DCOL[c], fd1))
    for c, (n_, d_) in (('E', ('D', 'C')), ('F', ('G', 'D')), ('J', ('G', 'H')), ('K', ('H', 'D')), ('L', ('I', 'G'))):
        setc(r, c, formula='IFERROR(%s%d/%s%d,)' % (n_, r, d_, r))
    for c in 'CDEFGHIJKL': setcache(r, c, 0)
for c in 'CDEFGHIJKL': setcache(w_at + n_w - 1, c, 0)                 # WoW
# 뒤 번호 밀기 (Monthly·Weekly 섹션의 'N. ' 라벨)
def bump(lo, hi, skip):
    for r in range(lo, hi + 1):
        if r in skip or r not in new: continue
        m = re.search(r'<c r="B%d"([^>]*?)t="s"[^>]*><v>(\d+)</v></c>' % r, new[r])
        if not m: continue
        s = ss[int(m.group(2))] if int(m.group(2)) < len(ss) else None
        g = s and re.match(r'^(\d+)\.(.*)$', s.strip())
        if g: sstr(r, 'B', '%d.%s' % (int(g.group(1)) + 1, g.group(2)))
bump(m_at + n_m, fin(r_cum) - 3, set()); bump(w_at + n_w, fin(r_daily) - 1, set())
# ⑤ 다른 시트의 이 시트 참조 이동
QPAT = re.compile(r"('%s'!)(\$?)([A-Z]{1,3})(\$?)(\d+)(?::(\$?)([A-Z]{1,3})(\$?)(\d+))?" % re.escape(SH))
def qmap(t):
    def one(m):
        s = '%s%s%s%s%d' % (m.group(1), m.group(2), m.group(3), m.group(4), mp(int(m.group(5))))
        if m.group(9): s += ':%s%s%s%d' % (m.group(6), m.group(7), m.group(8), mp(int(m.group(9))))
        return s
    return QPAT.sub(lambda m: one(m), t)
moved = []
for name, x in sm.items():
    if name == SH: continue
    t = wb.text(x)
    if "'%s'!" % SH not in t: continue
    t2 = re.sub(r'(<f[^>]*?(?<!/)>)(.*?)(</f>)', lambda m: m.group(1) + X.esc(qmap(X.unesc(m.group(2)))) + m.group(3), t, flags=re.S)
    if t2 != t: wb.set_text(x, t2); moved.append(name)
# 조건부 서식 수식 · sqref · 병합 · dimension
body = X.join_sheet(head, new, tail)
i = body.index('<sheetData>'); j = body.index('</sheetData>')
fix_cf = lambda s: re.sub(r'(<formula>)(.*?)(</formula>)', lambda m: m.group(1) + X.esc(X.map_formula(X.unesc(m.group(2)), SH, mp, 'insert')) + m.group(3), s, flags=re.S)
pre, post = X.map_sqref(body[:i], mp), fix_cf(X.map_sqref(body[j:], mp))
post = post.replace('</mergeCells>', '<mergeCell ref="%s%d:%s%d"/></mergeCells>' % (NC[0], fin(lab_r), NC[9], fin(lab_r)))
post = re.sub(r'<mergeCells count="(\d+)"', lambda m: '<mergeCells count="%d"' % (int(m.group(1)) + 1), post)
wb.set_text(sx, pre + body[i:j] + post)
# sharedStrings 저장
if added:
    sst = sst.replace('</sst>', ''.join(added) + '</sst>')
    sst = re.sub(r'uniqueCount="\d+"', 'uniqueCount="%d"' % len(items), sst)
    cm = re.search(r' count="(\d+)"', sst)
    if cm: sst = sst.replace(cm.group(0), ' count="%d"' % (int(cm.group(1)) + len(added) * 3), 1)
    wb.set_text('xl/sharedStrings.xml', sst)
wb.set_fullcalc(); wb.save(a.dst)
print('삽입: %s' % ', '.join('%d행부터 %d행' % x for x in INS))
print('신규: 코멘트 %d행 · Monthly %d~%d · 누적 %d · Weekly %d~%d (주차 수식 %d행) · 일자 열 %s~%s'
      % (at, m_at, m_at + n_m - 1, cum_n, w_at, w_at + n_w - 1, len(wk_rows), NC[0], NC[9]))
print('RAW 신규 캠페인 행 %d개 · 다른 시트 참조 이동: %s' % (len(new_raw), ', '.join(moved) or '없음'))
print('OUT', a.dst)
