# -*- coding: utf-8 -*-
"""marsrep 블록 라벨 → 캠페인 매핑 보강 (패키지 원본은 수정하지 않는다).

verify._resolve 는 CAMP_OF_LABEL 키를 '라벨에 포함되는지'로 앞에서부터 찾는다.
'ADVoost 쇼핑_new' 표 라벨에는 'ADVoost' 도 들어 있으므로, 더 구체적인 신규 키를 맨 앞에 둔다.
"""
EXTRA = {
    # 2026-12-23 담당자 지시: Conf ADVoost 신규 캠페인 별도 보고
    'ADVoost 쇼핑_new': {'NAVER GFA_Conf': '(Mars Conf) ADVoost 쇼핑_new'},
}
BASE = {
    '쇼핑고객확장': {'NAVER GFA_Conf': '(Mars Conf) 쇼핑고객확장',
                'NAVER GFA_Pet': '(Mars Pet) 쇼핑고객확장'},
}


def apply(M):
    d = dict(EXTRA)
    for k, v in M.CAMP_OF_LABEL.items():
        d.setdefault(k, v)
    for k, v in BASE.items():
        d.setdefault(k, v)
    M.CAMP_OF_LABEL.clear()
    M.CAMP_OF_LABEL.update(d)
    return M
