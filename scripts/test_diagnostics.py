import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest


class DiagnosticsTests(unittest.TestCase):
    def start(self, data, fail=False):
        code = '''
import logging, sys
from pathlib import Path
import monitor as m
data = Path(sys.argv[1])
logging.basicConfig(filename=str(data / 'monitor.log'), level=logging.INFO)
def poll(store):
    store.put_meta(last_poll_ok=m.utc_now())
    return 0
m.poll_once = poll
if sys.argv[2] == 'fail':
    original = m.atomic_json
    def write(path, value):
        if Path(path).name == 'heartbeat.json':
            raise RuntimeError('synthetic heartbeat failure')
        return original(path, value)
    m.atomic_json = write
m.run(data, data / 'reports')
'''
        proc = subprocess.Popen([sys.executable, '-B', '-u', '-c', code, str(data),
                                 'fail' if fail else 'ok'],
                                cwd=Path(__file__).resolve().parent,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.communicate()))
        if not fail:
            deadline = time.monotonic() + 5
            while not (data / 'heartbeat.json').exists():
                self.assertIsNone(proc.poll())
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.02)
        return proc

    def test_signals_are_logged_and_release_lock(self):
        import monitor as m
        for sig in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=sig), tempfile.TemporaryDirectory() as tmp:
                data = Path(tmp)
                store = m.Store(data)
                store.put_meta(baseline_timestamp=1234, highwater_timestamp=5678)
                proc = self.start(data)
                proc.send_signal(sig)
                proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0)
                state = json.loads((data / 'lifecycle.json').read_text())
                self.assertEqual(state['exit_reason'], sig.name)
                self.assertIsNotNone(state['stopped_at'])
                self.assertFalse(state['analyzer_alive_at_exit'])
                self.assertFalse(m.is_running(data))
                self.assertEqual(store.meta()['highwater_timestamp'], 5678)
                self.assertEqual(store.meta()['baseline_timestamp'], 1234)

    def test_stop_request_is_distinguished_from_signal(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            proc = self.start(data)
            (data / 'stop.request').touch()
            proc.communicate(timeout=5)
            self.assertEqual(proc.returncode, 0)
            state = json.loads((data / 'lifecycle.json').read_text())
            self.assertEqual(state['exit_reason'], 'stop_request')

    def test_exception_is_recorded_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            proc = self.start(data, fail=True)
            proc.communicate(timeout=5)
            self.assertNotEqual(proc.returncode, 0)
            state = json.loads((data / 'lifecycle.json').read_text())
            self.assertEqual(state['exit_reason'], 'RuntimeError')
            self.assertIn('synthetic heartbeat failure', (data / 'monitor.log').read_text())

    def test_sigkill_is_unclean_and_detected_on_next_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            proc = self.start(data)
            proc.kill()
            proc.communicate(timeout=5)
            state = json.loads((data / 'lifecycle.json').read_text())
            self.assertIsNone(state['stopped_at'])
            (data / 'heartbeat.json').unlink()
            proc = self.start(data)
            proc.terminate()
            proc.communicate(timeout=5)
            self.assertIn('previous_run_unclean', (data / 'monitor.log').read_text())


if __name__ == '__main__':
    unittest.main()
