# -*- coding: utf-8 -*-
"""Arabic name normalization for HTOR Excel matching."""
import re

_TASHKEEL_RE = re.compile(r'[\u064B-\u065F\u0670\u06D6-\u06ED]')
_AR_TRANS = str.maketrans({
    'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا',
    'ى': 'ي', 'ئ': 'ي', 'ؤ': 'و',
    'ة': 'ه',
    'ـ': '',
    'ذ': 'د',
    'ظ': 'ط',
    'ض': 'ص',
    'گ': 'ك',
    'پ': 'ب',
    'چ': 'ج',
})


def normalize_arabic_name(name):
    """Normalize English/Arabic names for matching (spaces, case, hamza variants)."""
    if not name:
        return ''
    text = str(name).strip()
    text = _TASHKEEL_RE.sub('', text)
    text = text.translate(_AR_TRANS)
    text = re.sub(r'\s+', ' ', text)
    return text.casefold()
