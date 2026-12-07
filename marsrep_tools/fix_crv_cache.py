# -*- coding: utf-8 -*-
"""소재 표 전 행(Conf/Pet) 캐시를 R_GFA(월) 재현값으로 갱신. 수식·행 구성은 그대로 둔다.
사용: python3 fix_crv_cache.py <marsrep> <in.xlsx> <out.xlsx>"""
import sys, re
sys.path.insert(0, sys.argv[1])
from core import cells as C
from core.sheetmap import sheet_map, shared_strings
from core.xlsxpatch import Workbook
SRC, DST = sys.argv[2:4]
wb = Workbook(SRC); sm = sheet_map(wb); ss = shared_strings(wb)
def rc(sh):
    t = wb.text(sm[sh]); return {r: C.row_cells(t, r, ss) for r in sorted(C.rows(t))}
idx = {c['A']: c['C'].strip() for c in rc('GFA소재_index').values() if isinstance(c.get('A'), float) and isinstance(c.get('C'), str)}
agg = {}
for r, c in rc('R_GFA(월)').items():
    if r >= 4 and isinstance(c.get('E'), float):
        a = agg.setdefault(idx.get(c['E'], '미등록'), [0.0] * 5)
        for i, k in enumerate('KLJMN'): a[i] += c.get(k) if isinstance(c.get(k), float) else 0.0
def setv(t, ref, v):
    m = re.search(r'<c r="%s"([^>]*)>(<f[^>]*?(?:/>|>[^<]*</f>))<v>[^<]*</v></c>' % ref, t)
    assert m, ref
    vs = repr(float(v)) if not float(v).is_integer() else '%d' % v
    return t[:m.start()] + '<c r="%s"%s>%s<v>%s</v></c>' % (ref, m.group(1), m.group(2), vs) + t[m.end():]
d = lambda a, b: a / b if b else 0.0
for sh in ('NAVER GFA_Conf', 'NAVER GFA_Pet'):
    x = sm[sh]; t = wb.text(x)
    n = 0
    for r in sorted(C.rows(t)):
        if not re.search(r'<c r="D%d"[^>]*><f>SUMIFS\(\'R_GFA' % r, t): continue
        lab = C.row_cells(t, r, ss).get('C')
        imp, clk, cost, cv, rev = agg.get(lab, [0.0] * 5); cost /= 1.1
        for col, v in (('D', imp), ('E', clk), ('F', d(clk, imp)), ('G', d(cost, clk)), ('H', cost), ('I', cv), ('J', rev),
                       ('K', d(cost, cv)), ('L', d(cv, clk)), ('M', d(rev, cost))):
            t = setv(t, '%s%d' % (col, r), v)
        n += 1
    wb.set_text(x, t); print(sh, '캐시 갱신 행', n)
wb.set_fullcalc(); wb.save(DST)
