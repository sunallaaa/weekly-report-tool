# -*- coding: utf-8 -*-
"""marsrep weekly.py 를 camp_ext 매핑 보강 후 실행 (신규 캠페인 표 검증용).
사용: python3 weekly_ext.py <marsrep> <weekly.py 인자...>   (weekly.py 와 인자 동일)"""
import os, sys
pkg = sys.argv[1]
sys.path.insert(0, pkg); sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))
from core import config_mars as M
import camp_ext
camp_ext.apply(M)
import weekly
sys.exit(weekly.main(sys.argv[2:]))
