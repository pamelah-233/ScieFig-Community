# Lightweight bilingual labels shared by module and Figure views.
from core.utils.i18n import get_language


def label(zh, en):
    return zh if get_language() == 'zh' else en

