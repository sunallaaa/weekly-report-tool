# -*- coding: utf-8 -*-
"""한국마즈 누적 데이터 대시보드 — 드라이브의 최신 누적자료 엑셀을 읽어 화면용 데이터로 만든다.

원본: 드라이브 '한국마즈 누적 자료' 폴더 (하위 'N월 누적자료' 폴더 포함)
      파일명 예) (ADEF) Mars_SA&DA_누적자료_2026.11.xlsx / ..._2026.11_V2.xlsx
최신 판단: 파일명의 연월이 가장 큰 것 → 같은 달이면 V 번호가 큰 것 → 그래도 같으면 수정시각이 늦은 것
           (수정시각만 보면 옛 파일을 잠깐 열어 저장해도 기준이 바뀌므로 파일명을 먼저 본다)

- 네이버팀·리테일팀이 각자 작업해 올린 '최종 파일'을 그대로 읽기만 한다. 드라이브에 쓰지 않는다.
- 30분마다(요청이 들어올 때) 폴더를 다시 확인하고, 파일이 바뀌었을 때만 내려받는다.
- 읽기에 실패하면 직전에 읽어 둔 데이터를 계속 보여주고 경고만 붙인다.
- 열 위치를 숫자로 박지 않고 머리글 이름(연월·영역·매체·노출수…)으로 찾는다.
  (V2 파일은 앞에 빈 열이 하나 생겨 열이 한 칸씩 밀려 있었다)
"""
import json
import os
import re
import tempfile
import threading
import time
from datetime import date, datetime, timedelta

import openpyxl
import requests

from . import google

FOLDER_ID = os.environ.get('CUMULATIVE_FOLDER_ID', '')   # 서버 .env 에 지정 (공개 저장소라 기본값 없음)
CHECK_SECONDS = int(os.environ.get('CUMULATIVE_CHECK_SECONDS', '1800'))
CACHE_PATH = os.environ.get('CUMULATIVE_CACHE', os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'cumulative_cache.json'))
SHEETS = ('CONF', 'PET')
NAME_RE = re.compile(r'누적자료[ _]*(\d{4})[.\-_ ]?(\d{1,2})(?:[ _]*[vV](\d+))?[^/]*\.xls[xm]$')
FOLDER_MIME = 'application/vnd.google-apps.folder'
DRIVE = 'https://www.googleapis.com/drive/v3/files'

# 머리글 이름 → 필드 (광고비는 '광고비(-vat)' 처럼 뒤에 설명이 붙어 있어 앞부분만 본다)
HEAD = {'연월': 'ym', '영역': 'area', '매체': 'media', '노출수': 'imp', '클릭수': 'click', '전환수': 'conv', '매출': 'rev'}
NUMS = ('imp', 'click', 'cost', 'conv', 'rev')


class CumulativeError(Exception):
    pass


_lock = threading.Lock()
_state = {'checked': 0.0, 'file': None, 'rows': None, 'warning': ''}


# ───────────── 드라이브 ─────────────
def _headers():
    return {'Authorization': 'Bearer ' + google.access_token()}


def _list_children(folder_id):
    out, token = [], None
    while True:
        params = {'q': "'{}' in parents and trashed = false".format(folder_id), 'pageSize': 200,
                  'supportsAllDrives': 'true', 'includeItemsFromAllDrives': 'true', 'corpora': 'allDrives',
                  'fields': 'nextPageToken,files(id,name,mimeType,modifiedTime,webViewLink)'}
        if token:
            params['pageToken'] = token
        r = requests.get(DRIVE, params=params, headers=_headers(), timeout=60)
        if r.status_code != 200:
            raise CumulativeError('드라이브 목록을 읽지 못했습니다 (HTTP {}): {}'.format(r.status_code, r.text[:200]))
        j = r.json()
        out += j.get('files', [])
        token = j.get('nextPageToken')
        if not token:
            return out


def _rank(f):
    m = NAME_RE.search(f['name'])
    if not m:
        return None
    y, mo, v = int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)
    if not 1 <= mo <= 12:
        return None
    return (y, mo, v, f.get('modifiedTime') or '')


def find_latest(folder_id=FOLDER_ID, depth=3):
    """폴더와 하위 폴더(depth 단계까지)에서 누적자료 엑셀을 모두 찾아 가장 최신 1개를 돌려준다."""
    if not folder_id:
        raise CumulativeError('CUMULATIVE_FOLDER_ID(누적자료 드라이브 폴더 ID)가 .env 에 없습니다.')
    files, queue, seen = [], [(folder_id, 0)], set()
    while queue:
        fid, d = queue.pop(0)
        if fid in seen:
            continue
        seen.add(fid)
        for f in _list_children(fid):
            if f.get('mimeType') == FOLDER_MIME:
                if d + 1 < depth:
                    queue.append((f['id'], d + 1))
            elif not f['name'].startswith('~$') and _rank(f):
                files.append(f)
    if not files:
        raise CumulativeError('누적자료 폴더에서 "(ADEF) Mars_SA&DA_누적자료_YYYY.MM.xlsx" 형식의 파일을 찾지 못했습니다.')
    files.sort(key=_rank)
    return files[-1]


def _download(file_id, dest):
    r = requests.get(DRIVE + '/' + file_id, params={'alt': 'media', 'supportsAllDrives': 'true'},
                     headers=_headers(), timeout=300)
    if r.status_code != 200:
        raise CumulativeError('파일을 내려받지 못했습니다 (HTTP {}): {}'.format(r.status_code, r.text[:200]))
    with open(dest, 'wb') as f:
        f.write(r.content)


# ───────────── 엑셀 읽기 ─────────────
def _ym(v):
    if isinstance(v, (datetime, date)):
        return '{:04d}-{:02d}'.format(v.year, v.month)
    if isinstance(v, (int, float)) and 20000 < v < 80000:          # 날짜가 일련번호로 남아 있는 경우
        d = datetime(1899, 12, 30) + timedelta(days=float(v))
        return '{:04d}-{:02d}'.format(d.year, d.month)
    if isinstance(v, str):
        m = re.match(r'^\s*(\d{4})[.\-/ ]\s*(\d{1,2})', v)
        if m and 1 <= int(m.group(2)) <= 12:
            return '{}-{:02d}'.format(m.group(1), int(m.group(2)))
    return None


def _num(v):
    if v is None or v == '':
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(',', '').strip() or 0)
    except ValueError:
        return 0.0


def parse_workbook(path):
    """CONF·PET 시트 → [{ym, cat, area, media, imp, click, cost, conv, rev}, ...]"""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        out = []
        for cat in SHEETS:
            if cat not in wb.sheetnames:
                raise CumulativeError('"{}" 시트가 없습니다. 누적자료 엑셀이 맞는지 확인해 주세요.'.format(cat))
            ws = wb[cat]
            col, started = None, False
            for row in ws.iter_rows(values_only=True):
                if col is None:   # 머리글 행 찾기: '연월' 칸이 있는 행
                    cells = [str(c).strip() if c is not None else '' for c in row]
                    if '연월' not in cells:
                        continue
                    col = {}
                    for i, name in enumerate(cells):
                        if name in HEAD and HEAD[name] not in col:
                            col[HEAD[name]] = i
                        elif name.startswith('광고비') and 'cost' not in col:
                            col['cost'] = i
                    missing = [k for k in ('ym', 'area', 'media') + NUMS if k not in col]
                    if missing:
                        names = {v: k for k, v in HEAD.items()}
                        names['cost'] = '광고비'
                        raise CumulativeError('"{}" 시트 머리글에 {} 열이 없습니다. 양식이 바뀌었는지 확인해 주세요.'.format(
                            cat, ', '.join(names[m] for m in missing)))
                    continue
                g = lambda k: row[col[k]] if col[k] < len(row) else None
                ym = _ym(g('ym'))
                area, media = str(g('area') or '').strip(), str(g('media') or '').strip()
                if not (ym and area and media):
                    continue
                started = True
                out.append({'ym': ym, 'cat': cat, 'area': area, 'media': media,
                            **{k: _num(g(k)) for k in NUMS}})
            if col is None:
                raise CumulativeError('"{}" 시트에서 머리글(연월) 행을 찾지 못했습니다.'.format(cat))
            if not started:
                raise CumulativeError('"{}" 시트에 데이터 행이 없습니다.'.format(cat))
        return out
    finally:
        wb.close()


# ───────────── 캐시 ─────────────
def _kst(iso):
    try:
        return (datetime.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S') + timedelta(hours=9)).strftime('%Y-%m-%d %H:%M')
    except (TypeError, ValueError):
        return ''


def _save_cache():
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        tmp = CACHE_PATH + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'file': _state['file'], 'rows': _state['rows']}, f, ensure_ascii=False)
        os.replace(tmp, CACHE_PATH)
    except OSError:
        pass   # 캐시 저장 실패는 화면에 영향 없음 (다음 확인 때 다시 내려받음)


def _load_cache():
    try:
        with open(CACHE_PATH, encoding='utf-8') as f:
            j = json.load(f)
        if j.get('rows'):
            _state['file'], _state['rows'] = j.get('file'), j['rows']
    except (OSError, ValueError):
        pass


def get_data(force=False):
    """화면용 데이터. 직전 확인 후 CHECK_SECONDS 가 지났거나 force 면 드라이브를 다시 확인한다."""
    with _lock:
        if _state['rows'] is None:
            _load_cache()
        due = force or _state['rows'] is None or time.time() - _state['checked'] > CHECK_SECONDS
        if due:
            try:
                f = find_latest()
                cur = _state['file'] or {}
                if f['id'] != cur.get('id') or f.get('modifiedTime') != cur.get('modifiedTime') or _state['rows'] is None:
                    with tempfile.TemporaryDirectory() as d:
                        p = os.path.join(d, 'cumulative.xlsx')
                        _download(f['id'], p)
                        rows = parse_workbook(p)
                    _state['rows'] = rows
                    _state['file'] = {'id': f['id'], 'name': f['name'], 'modifiedTime': f.get('modifiedTime', ''),
                                      'link': f.get('webViewLink', ''), 'loadedAt': datetime.utcnow().isoformat()}
                    _save_cache()
                _state['warning'] = ''
            except Exception as e:   # 드라이브·엑셀 문제여도 직전 데이터는 계속 보여준다
                _state['warning'] = str(e)[:300]
                if _state['rows'] is None:
                    _state['checked'] = time.time() - CHECK_SECONDS + 60   # 1분 뒤 다시 시도
                    raise CumulativeError(_state['warning'])
            _state['checked'] = time.time()
        f = _state['file'] or {}
        rows = _state['rows']
        months = sorted({r['ym'] for r in rows})
        return {'file': {'name': f.get('name', ''), 'modified': _kst(f.get('modifiedTime', '')),
                         'loaded': _kst(f.get('loadedAt', '')), 'link': f.get('link', '')},
                'checked': (datetime.utcnow() + timedelta(hours=9) - timedelta(seconds=time.time() - _state['checked'])
                            ).strftime('%Y-%m-%d %H:%M'),
                'months': [months[0], months[-1]] if months else [],
                'warning': _state['warning'],
                'cols': ['ym', 'cat', 'area', 'media'] + list(NUMS),
                'rows': [[r['ym'], r['cat'], r['area'], r['media']] + [r[k] for k in NUMS] for r in rows]}
