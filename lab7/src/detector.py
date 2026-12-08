"""Проверка содержимого ответа, а не только HTTP-кода."""
import json
from bs4 import BeautifulSoup


def detect(status, body, kind):
    markers = ('captcha', 'access denied', 'доступ ограничен')
    if status == 403 or (status == 200 and any(m in body.lower() for m in markers)):
        return 'block'
    if status == 429:
        return 'suspect'
    if status != 200 or kind == 'diagnostic':
        return 'ok'
    try:
        records = (json.loads(body)['docs'] if kind == 'api'
                   else BeautifulSoup(body, 'html.parser').select('.quote'))
        if len(body) < 50 or not records:
            return 'suspect'
    except (ValueError, KeyError, TypeError):
        return 'suspect'
    return 'ok'
