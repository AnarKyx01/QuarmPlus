"""Bounded public GitHub release cache and rate-limit coordination.

Only public release-metadata GETs are cached. The client never persists
authorization headers, settings, credentials, or downloaded addon archives.
"""
from copy import deepcopy
import json
from pathlib import Path
import re
import time
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlencode, urlsplit
from quarmplus_support import atomic_write

CACHE_TTL = 300
MAX_AGE = 86400
MAX_ENTRIES = 64
MAX_BYTES = 16 * 1024 * 1024
_RELEASE = re.compile(r'/repos/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+/releases(?:/latest|/tags/[^/]+)?\Z')


class GitHubReleaseClient:
    def __init__(self, transport, path, clock=time.time):
        self.transport, self.path, self.clock = transport, Path(path), clock
        self.entries, self.blocked_until, self.cache_hits = {}, 0, 0
        try:
            if self.path.stat().st_size > MAX_BYTES:
                return
            document = json.loads(self.path.read_text(encoding='utf-8'))
            now = self.clock()
            until = document.get('blocked_until', 0)
            if isinstance(until, (float, int)) and now < until <= now + MAX_AGE:
                self.blocked_until = until
            for key, item in document.get('entries', {}).items():
                if (isinstance(key, str) and isinstance(item, dict) and
                    isinstance(item.get('when'), (int, float)) and
                    0 <= now - item['when'] <= MAX_AGE and
                    isinstance(item.get('data'), (dict, list))):
                    self.entries[key] = item
            self._trim()
        except (OSError, ValueError, TypeError, AttributeError):
            # A missing/corrupt cache must not prevent startup.
            pass

    def _trim(self):
        now = self.clock()
        self.entries = dict(sorted(
            ((k, v) for k, v in self.entries.items() if 0 <= now-v['when'] <= MAX_AGE),
            key=lambda kv: kv[1]['when'], reverse=True)[:MAX_ENTRIES])

    def _save(self):
        self._trim()
        try:
            payload = json.dumps({'blocked_until': self.blocked_until,
                                  'entries': self.entries}, ensure_ascii=True)
            while len(payload.encode('utf-8')) > MAX_BYTES and self.entries:
                self.entries.pop(next(reversed(self.entries)))
                payload = json.dumps({'blocked_until': self.blocked_until,
                                      'entries': self.entries}, ensure_ascii=True)
            atomic_write(self.path, payload, backup=False)
        except (OSError, ValueError, TypeError):
            pass   # Live checks still work if this cache is unwritable.

    @staticmethod
    def _key(url, kwargs):
        parts = urlsplit(url)
        if (parts.scheme != 'https' or parts.netloc != 'api.github.com'
                or not _RELEASE.fullmatch(parts.path) or parts.fragment
                or set(kwargs) - {'timeout', 'params'}):
            return None
        query = parse_qsl(parts.query, keep_blank_values=True)
        params = kwargs.get('params') or {}
        if not isinstance(params, dict):
            return None
        query += [(str(k), str(v)) for k, v in params.items()]
        if any(k not in {'per_page', 'page'} for k, _ in query):
            return None
        return parts.path + '?' + urlencode(sorted(query))

    def rate_limit_notice(self):
        if self.blocked_until <= self.clock():
            return ''
        local = time.strftime('%I:%M:%S %p %Z', time.localtime(self.blocked_until)).lstrip('0')
        return f'GitHub rate limit reached. Next online check available at {local}.'

    def _record_rate(self, response):
        headers = {str(k).lower(): str(v) for k, v in response.headers.items()}
        exhausted = headers.get('x-ratelimit-remaining') == '0'
        limited = response.status_code == 429
        if response.status_code == 403:
            try:
                limited = exhausted or 'rate limit' in str(response.json().get('message', '')).lower()
            except (AttributeError, ValueError):
                limited = exhausted
            limited = limited or 'retry-after' in headers
        if not (exhausted or limited):
            return False
        now = self.clock()
        times = []
        if exhausted:
            try:
                times.append(float(headers['x-ratelimit-reset']))
            except (KeyError, ValueError):
                pass
        try:
            times.append(now + float(headers['retry-after']))
        except (KeyError, ValueError):
            pass
        # Trust only bounded, future server-provided reset values.
        until = max([t for t in times if now < t <= now + MAX_AGE] or [now + 60])
        self.blocked_until = max(self.blocked_until, until)
        self._save()
        return limited

    def get(self, url, **kwargs):
        key = self._key(url, kwargs)
        if key is None:
            return self.transport.get(url, **kwargs)
        entry = self.entries.get(key)
        if entry and 0 <= self.clock() - entry['when'] < CACHE_TTL:
            self.cache_hits += 1
            return SimpleNamespace(status_code=200, json=lambda: deepcopy(entry['data']))
        # Never use expired release metadata to assert update currency.
        if self.rate_limit_notice():
            raise RuntimeError(self.rate_limit_notice())
        response = self.transport.get(url, **kwargs)
        if self._record_rate(response):
            raise RuntimeError(self.rate_limit_notice())
        if response.status_code == 200:
            try:
                data = response.json()
                if isinstance(data, (list, dict)):
                    self.entries[key] = {'when': self.clock(), 'data': deepcopy(data)}
                    self._save()
            except (ValueError, TypeError):
                pass
        return response
