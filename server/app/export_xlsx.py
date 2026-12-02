# -*- coding: utf-8 -*-
"""대시보드 표 → 엑셀(xlsx) 파일.

화면에서 보이는 표의 '숫자'를 그대로 받아 새 엑셀 파일을 만든다 (기존 리포트 파일은 건드리지 않음).
비율은 화면과 같은 % 숫자(예: CTR 1.23)로 받고, 엑셀에는 비율 서식(0.00%)으로 넣어 계산이 되게 한다.
"""
import io
import re
from datetime import datetime

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

FMT = {
    'text': None,
    'int': '#,##0',
    'pct': '0.00%',     # 값은 % 숫자 → /100
    'pct0': '0%',       # ROAS 등
}
MAX_SHEETS, MAX_ROWS, MAX_COLS, MAX_TEXT = 15, 50000, 40, 500
_BAD = re.compile(r'[\[\]:*?/\\]')


class ExportError(ValueError):
    pass


def _sheet_name(name, used):
    n = _BAD.sub(' ', str(name or 'Sheet')).strip()[:31] or 'Sheet'
    base, k = n, 2
    while n in used:
        suf = ' ({})'.format(k)
        n = base[:31 - len(suf)] + suf
        k += 1
    used.add(n)
    return n


def _num(v):
    if v is None or v == '':
        return None
    if isinstance(v, bool):
        raise ExportError('숫자 칸에 잘못된 값')
    if isinstance(v, (int, float)):
        return v
    try:
        return float(str(v).replace(',', ''))
    except ValueError:
        raise ExportError('숫자 칸에 잘못된 값: {}'.format(str(v)[:30]))


def safe_filename(name):
    n = re.sub(r'[\\/:*?"<>|\r\n\t]', '_', str(name or '대시보드')).strip()[:120] or '대시보드'
    return n if n.lower().endswith('.xlsx') else n + '.xlsx'


def build(sheets):
    """sheets: [{name, columns:[{name, fmt}], rows:[[...]]}] → xlsx bytes"""
    if not isinstance(sheets, list) or not sheets:
        raise ExportError('내보낼 표가 없습니다.')
    if len(sheets) > MAX_SHEETS:
        raise ExportError('시트가 너무 많습니다.')
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used = set()
    head_fill = PatternFill('solid', fgColor='1F2937')
    for sh in sheets:
        cols = sh.get('columns') or []
        rows = sh.get('rows') or []
        if not cols or len(cols) > MAX_COLS:
            raise ExportError('열 정보가 올바르지 않습니다.')
        if len(rows) > MAX_ROWS:
            raise ExportError('행이 너무 많습니다.')
        fmts = [(c.get('fmt') if c.get('fmt') in FMT else 'text') for c in cols]
        ws = wb.create_sheet(_sheet_name(sh.get('name'), used))
        for j, c in enumerate(cols, 1):
            cell = ws.cell(row=1, column=j, value=str(c.get('name') or '')[:MAX_TEXT])
            cell.data_type = 's'
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = head_fill
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        widths = [max(8, min(40, len(str(c.get('name') or '')) * 2 + 2)) for c in cols]
        bold_rows = set(sh.get('bold') or [])
        for i, r in enumerate(rows, 2):
            if not isinstance(r, list):
                raise ExportError('행 형식이 올바르지 않습니다.')
            for j, f in enumerate(fmts, 1):
                v = r[j - 1] if j - 1 < len(r) else None
                if f == 'text':
                    if v is None:
                        continue
                    s = str(v)[:MAX_TEXT]
                    cell = ws.cell(row=i, column=j, value=s)
                    cell.data_type = 's'          # '=' 로 시작해도 수식이 되지 않게
                    widths[j - 1] = max(widths[j - 1], min(60, sum(2 if ord(ch) > 127 else 1 for ch in s) + 2))
                else:
                    x = _num(v)
                    if x is None:
                        continue
                    if f in ('pct', 'pct0'):
                        x = x / 100.0
                    cell = ws.cell(row=i, column=j, value=x)
                    cell.number_format = FMT[f]
                if (i - 2) in bold_rows:
                    cell.font = Font(bold=True)
        for j, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
        ws.freeze_panes = 'A2'
        if rows:
            ws.auto_filter.ref = 'A1:{}{}'.format(get_column_letter(len(cols)), len(rows) + 1)
    buf = io.BytesIO()
    wb.properties.creator = '네이버 광고 대시보드'
    wb.properties.created = datetime.utcnow()
    wb.save(buf)
    return buf.getvalue()
