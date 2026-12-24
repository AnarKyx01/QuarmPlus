"""Release metadata caching and rate-limit handling without network access."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from quarmplus_github import CACHE_TTL, GitHubReleaseClient

URL = 'https://api.github.com/repos/CoastalRedwood/Zeal/releases'
OTHER = 'https://api.github.com/repos/EJWellman/QuarmTool/releases'


def response(code=200, data=None, headers=None):
    return SimpleNamespace(status_code=code, headers=headers or {},
                           json=lambda: [{'tag_name': 'v1.5.2'}] if data is None else data)


class GitHubCacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'cache.json'
        self.now = 10000
        self.transport = Mock()
        self.transport.get.return_value = response()
        self.client = self.restart()

    def restart(self):
        return GitHubReleaseClient(self.transport, self.path, lambda: self.now)

    def test_public_metadata_reused_after_restart_and_query_normalized(self):
        self.client.get(URL, params={'page': 1, 'per_page': 100}, timeout=10)
        second = self.restart()
        self.assertEqual(second.get(URL+'?per_page=100&page=1').json(), [{'tag_name': 'v1.5.2'}])
        self.transport.get.assert_called_once()
        self.assertEqual(second.cache_hits, 1)

    def test_stale_metadata_requires_online_check(self):
        self.client.get(URL)
        self.now += CACHE_TTL
        self.transport.get.return_value = response(503, {'message': 'offline'})
        result = self.restart().get(URL)
        self.assertEqual(result.status_code, 503)
        self.assertEqual(self.transport.get.call_count, 2)

    def test_exhausted_rate_limit_stops_all_other_release_requests_across_restart(self):
        self.transport.get.return_value = response(403, {'message':'API rate limit exceeded'},
            {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': str(self.now+30)})
        with self.assertRaisesRegex(RuntimeError, 'rate limit reached'):
            self.client.get(URL)
        restarted = self.restart()
        with self.assertRaisesRegex(RuntimeError, 'Next online check'):
            restarted.get(OTHER)
        self.transport.get.assert_called_once()
        self.now += 31
        self.transport.get.return_value = response()
        self.assertEqual(restarted.get(OTHER).status_code, 200)
        self.assertEqual(self.transport.get.call_count, 2)

    def test_last_successful_request_with_zero_remaining_is_preserved(self):
        self.transport.get.return_value = response(headers={'x-ratelimit-remaining':'0',
            'x-ratelimit-reset':str(self.now+120)})
        self.assertEqual(self.client.get(URL).status_code, 200)
        self.assertEqual(self.client.get(URL).json(), [{'tag_name':'v1.5.2'}])
        with self.assertRaises(RuntimeError): self.client.get(OTHER)
        self.transport.get.assert_called_once()

    def test_secondary_limit_retry_after_and_non_limit_403(self):
        self.transport.get.return_value = response(403, {'message':'forbidden'})
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertFalse(self.client.rate_limit_notice())
        self.transport.get.return_value = response(429, {}, {'Retry-After':'45'})
        with self.assertRaises(RuntimeError): self.client.get(URL)
        self.assertEqual(self.client.blocked_until, self.now+45)

    def test_downloads_and_authenticated_requests_never_cached(self):
        download = 'https://github.com/CoastalRedwood/Zeal/releases/download/v1.5.2/file.zip'
        self.client.get(download, stream=True)
        self.client.get(download, stream=True)
        self.client.get(URL, headers={'Authorization':'test-token'})
        self.client.get(URL, headers={'Authorization':'test-token'})
        self.assertEqual(self.transport.get.call_count, 4)
        self.assertFalse(self.path.exists())

    def test_mutated_return_data_does_not_corrupt_cache(self):
        self.client.get(URL)
        self.client.get(URL).json()[0]['tag_name'] = 'invalid'
        self.assertEqual(self.client.get(URL).json()[0]['tag_name'], 'v1.5.2')

    def test_corrupt_cache_is_ignored(self):
        self.path.write_text('{broken', encoding='utf-8')
        self.assertEqual(self.restart().get(URL).status_code, 200)
        self.assertIsInstance(json.loads(self.path.read_text(encoding='utf-8')), dict)
