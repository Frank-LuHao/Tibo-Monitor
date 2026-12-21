import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

import monitor as m


class Response(io.BytesIO):
    status = 200
    def __init__(self, data=None):
        super().__init__(json.dumps(data or {'code':200, 'results':[]}).encode())


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'proxy-route.json'
        self.router = m.ProxyRouter(['http://127.0.0.1:7892', 'http://127.0.0.1:7897'], self.path)
        self.calls = []
        self.errors = {}
        self.mock = patch.object(m, 'build_opener', side_effect=self.opener)
        self.mock.start(); self.addCleanup(self.mock.stop)
        notifier = patch.object(m, 'FEISHU_NOTIFY', '/mock/notify'); notifier.start(); self.addCleanup(notifier.stop)

    def opener(self, handler):
        proxy=handler.proxies['https']
        outer=self
        class Opener:
            def open(self, req, timeout):
                outer.calls.append(proxy)
                value=outer.errors.get(proxy)
                if isinstance(value, Exception): raise value
                return Response(value)
        return Opener()

    def test_network_failure_switches_same_read_and_persists_preference(self):
        self.errors[self.router.candidates[0]]=URLError('connection refused')
        self.router.request(Request(m.API))
        self.assertEqual(self.calls, list(self.router.candidates))
        self.assertEqual(self.router.active,self.router.candidates[1])
        restored=m.ProxyRouter(self.router.candidates,self.path)
        restored.request(Request(m.API))
        self.assertEqual(self.calls[-1],self.router.candidates[1])
        self.assertTrue(json.loads(self.path.read_text())['available'])

    def test_failed_proxy_cannot_mutate_the_next_attempts_destination(self):
        seen=[]
        def opener(handler):
            proxy=handler.proxies['https']
            class Opener:
                def open(self, req, timeout):
                    seen.append((proxy, req.host))
                    if proxy.endswith(':7892'):
                        # urllib's ProxyHandler mutates Request before connecting.
                        req.set_proxy('127.0.0.1:7892', 'http')
                        raise URLError('connection refused')
                    if req.host != 'api.fxtwitter.com':
                        raise AssertionError('Fallback reused a mutated Request')
                    return Response()
            return Opener()
        original=Request(m.API)
        with patch.object(m,'build_opener',side_effect=opener):
            self.router.request(original)
        self.assertEqual(original.host,'api.fxtwitter.com')
        self.assertEqual(seen,[(self.router.candidates[0],'api.fxtwitter.com'),(self.router.candidates[1],'api.fxtwitter.com')])

    def test_open_port_with_bad_response_is_not_healthy(self):
        self.errors[self.router.candidates[0]]={'code':500}
        self.router.request(Request(m.API))
        self.assertEqual(self.router.active,self.router.candidates[1])

    def test_both_dead_fail_without_claiming_route_available(self):
        for p in self.router.candidates:self.errors[p]=URLError('dead')
        with self.assertRaises(URLError):self.router.request(Request(m.API))
        self.assertEqual(len(self.calls),2)
        state=json.loads(self.path.read_text())
        self.assertFalse(state['available'])
        self.assertTrue(all(not x['ok'] for x in state['checks'].values()))

    def test_rate_limit_is_not_bypassed_with_another_proxy(self):
        self.errors[self.router.candidates[0]]=HTTPError(m.API,429,'rate limited',{'Retry-After':'600'},None)
        with self.assertRaises(HTTPError) as err:self.router.request(Request(m.API))
        self.assertEqual(err.exception.headers['Retry-After'],'600')
        self.assertEqual(len(self.calls),1)

    def test_child_route_is_snapshot_and_never_changes_global_environment(self):
        self.errors[self.router.candidates[0]]=URLError('TLS failure')
        original=dict(os.environ)
        env=self.router.child_env()
        self.assertEqual(dict(os.environ),original)
        for k in ['http_proxy','https_proxy','all_proxy','HTTP_PROXY','HTTPS_PROXY','ALL_PROXY']:
            self.assertEqual(env[k],self.router.candidates[1])

    def test_failover_probes_read_only_and_notifier_runs_once(self):
        self.errors[self.router.candidates[0]]=URLError('dead')
        row={'created':1000,'post_id':'100','reset_class':'confirmed','url':'https://example.com/100','analysis':'{}'}
        with patch.object(m,'PROXY_ROUTER',self.router), patch.object(m.subprocess,'run',return_value=subprocess.CompletedProcess([],0,b'',b'')) as send:
            m.send_reset_notification([row])
        self.assertEqual(send.call_count,1)
        self.assertEqual(send.call_args.kwargs['env']['https_proxy'],self.router.candidates[1])

    def test_no_route_never_attempts_external_write(self):
        for p in self.router.candidates:self.errors[p]=URLError('dead')
        row={'created':1000,'post_id':'100','reset_class':'confirmed','url':'https://example.com/100','analysis':'{}'}
        with patch.object(m,'PROXY_ROUTER',self.router),patch.object(m.subprocess,'run') as send:
            with self.assertRaises(m.MailDeliveryError) as err:m.send_reset_notification([row])
        self.assertTrue(err.exception.retryable)
        send.assert_not_called()

if __name__=='__main__':unittest.main()
