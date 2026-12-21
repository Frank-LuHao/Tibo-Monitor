import json
from pathlib import Path
import tempfile
import unittest

import monitor as m
from test_monitor import post, analysis


class ContextTests(unittest.TestCase):
    def test_old_reset_survives_busy_recent_context_without_future_leak(self):
        with tempfile.TemporaryDirectory() as folder:
            store = m.Store(Path(folder))
            now = 40 * 86400
            anchor = post('10001', now - 4 * 86400, 'We will reset product usage limits.')
            stale = post('10002', now - 31 * 86400, 'Old usage reset announcement.')
            future = post('10003', now + 1, 'The reset is complete.')
            for item in [anchor, stale, future]:
                store.ingest([item])
                result = analysis(item['id'])
                result.update(reset_class='announced', evidence_strength='explicit', evidence_post_ids=[item['id']])
                store.finish(item, result)
            store.ingest([post(str(20000+i), now-100+i, 'Unrelated update') for i in range(90)])
            context = store.context([post('30000', now)])
            ids = [p['id'] for p in context]
            self.assertIn(anchor['id'], ids)
            self.assertNotIn(stale['id'], ids)
            self.assertNotIn(future['id'], ids)
            self.assertEqual(len(ids), len(set(ids)))

    def test_reset_anchors_are_bounded_and_pass_original_text_only(self):
        with tempfile.TemporaryDirectory() as folder:
            store = m.Store(Path(folder))
            now = 40 * 86400
            for i in range(12):
                item = post(str(10000+i), now - (4+i)*86400, 'Usage reset announcement')
                store.ingest([item])
                result = analysis(item['id'])
                result.update(reset_class='announced', evidence_strength='explicit', evidence_post_ids=[item['id']])
                store.finish(item, result)
            context = store.context([post('30000', now)])
            self.assertEqual({p['id'] for p in context}, {str(10000+i) for i in range(8)})
            self.assertTrue(all('analysis' not in p and 'reset_class' not in p for p in context))


if __name__ == '__main__':
    unittest.main()
