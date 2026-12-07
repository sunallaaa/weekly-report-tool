# -*- coding: utf-8 -*-
"""소재 별 상세 성과 표 독립 검증: 엑셀 계산 방식(E→인덱스 VLOOKUP→SUMIFS)을 파이썬으로 재현해
① R_GFA(월) 시트 ↔ result.csv 원본 ② 표 저장값 ↔ 재현값 ③ 운영 소재 누락 여부를 확인.
사용: python3 crv_verify.py <marsrep> <xlsx> <result.csv>"""
import sys, re, csv, zipfile
sys.path.insert(0, sys.argv[1])
from core import cells as C
from core.sheetmap import sheet_map, shared_strings
from core.xlsxpatch import Workbook
X, CSVF = sys.argv[2:4]
wb = Workbook(X); sm = sheet_map(wb); ss = shared_strings(wb)
def cells(sh):
    t = wb.text(sm[sh]); return t, {r: C.row_cells(t, r, ss) for r in sorted(C.rows(t))}
_, IDX = cells('GFA소재_index')
idx = {}
for r, c in IDX.items():
    if isinstance(c.get('A'), float) and isinstance(c.get('C'), str): idx[c['A']] = c['C'].strip()
_, G = cells('R_GFA(월)')
agg = {}; rawsum = [0.0] * 5; unreg = []
for r, c in G.items():
    if r < 4 or not isinstance(c.get('E'), float): continue
    lab = idx.get(c['E'], '미등록')
    if lab == '미등록': unreg.append((r, c.get('D')))
    if c.get('C') != lab: print('  C캐시≠인덱스', r, c.get('C'), lab)
    a = agg.setdefault(lab, [0.0] * 5)
    for i, k in enumerate('KLJMN'):
        v = c.get(k) if isinstance(c.get(k), float) else 0.0
        a[i] += v; rawsum[i] += v
print('미등록 소재', unreg)
# ① 원본 대조
f = lambda x: float(x or 0)
R = list(csv.DictReader(open(CSVF, encoding='utf-8-sig')))
camps = {c.get('H') for r, c in G.items() if r >= 4 and isinstance(c.get('E'), float)}
src = [0.0] * 5
for a in R:
    if a['캠페인 이름'] in camps:
        for i, k in enumerate(('노출수', '클릭수', '총비용', '구매완료 수', '구매완료 전환매출액')): src[i] += f(a[k])
print('① 캠페인', sorted(camps))
print('   R_GFA(월) 합 imp/clk/cost/cv/rev', [round(x) for x in rawsum])
print('   result.csv 합                  ', [round(x) for x in src], '일치' if all(abs(a - b) < 1 for a, b in zip(rawsum, src)) else '불일치')
# ② 표 대조
bad = 0; ran = {k for k, v in agg.items() if v[0] > 0 or v[2] > 0 or v[3] > 0}
shown = set()
for sh in ('NAVER GFA_Conf', 'NAVER GFA_Pet'):
    t, S = cells(sh)
    hid = {int(x) for x in re.findall(r'<row r="(\d+)"[^>]*hidden="1"', t)}
    print('②', sh)
    for r, c in S.items():
        if not re.search(r'<c r="D%d"[^>]*><f>SUMIFS\(\'R_GFA' % r, t): continue
        lab = c.get('C'); exp = agg.get(lab, [0.0] * 5)
        want = dict(D=exp[0], E=exp[1], H=exp[2] / 1.1, I=exp[3], J=exp[4])
        got = {k: c.get(k) for k in want}
        ok = all(isinstance(got[k], float) and abs(got[k] - want[k]) < 0.5 for k in want)
        bad += not ok
        if r not in hid: shown.add(lab)
        print('   %d %s %-40s 노출 %8d 클릭 %6d 광고비 %10d 전환 %5d 매출 %11d %s' % (r, '숨김' if r in hid else '표시', lab, want['D'], want['E'], want['H'], want['I'], want['J'], 'OK' if ok else '저장값 불일치 %s' % got))
print('③ 11월 운영 소재 중 표에 없거나 숨김:', sorted(ran - shown))
print('표 불일치', bad)
