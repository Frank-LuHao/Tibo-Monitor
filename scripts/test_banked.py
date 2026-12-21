import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import monitor as m
from test_monitor import post, analysis


class BankedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        notifier=patch.object(m,"FEISHU_NOTIFY","/mock/notify");notifier.start();self.addCleanup(notifier.stop)
        self.store=m.Store(Path(self.tmp.name))
        self.p=post();self.a=analysis()
        self.a.update(reset_class='banked_available',summary_zh='Tibo 宣布第一份可保存的额度重置已发放。',evidence_strength='explicit',evidence_post_ids=['100'],reset_time_zh='')

    def test_release_is_immediate_correctly_worded_and_deduplicated(self):
        self.store.ingest([self.p]);self.store.finish(self.p,self.a)
        with patch.object(m.subprocess,'run',return_value=subprocess.CompletedProcess([],0,b'',b'')) as run:
            self.assertTrue(m.process_reset_notifications(self.store))
        message=run.call_args.args[0][1]
        self.assertIn(self.a['summary_zh'],message)
        self.assertIn('需主动兑换',message)
        self.assertNotIn('已确认额度 reset 生效',message)
        self.store.finish(self.p,self.a);self.store.recover()
        self.assertFalse(m.process_reset_notifications(self.store,lambda _:self.fail('duplicate')))

    def test_release_requires_explicit_available_evidence(self):
        self.assertEqual(m.validate_analyses({'analyses':[self.a]},[self.p],[]),[self.a])
        for change in [{'evidence_strength':'contextual'},{'evidence_post_ids':[]}]:
            invalid=dict(self.a,**change)
            with self.assertRaises(ValueError):m.validate_analyses({'analyses':[invalid]},[self.p],[])

    def test_banked_release_is_not_merged_with_pending_reset_plan(self):
        self.store.ingest([self.p,post('101')]);plan=analysis('101');plan['reset_class']='announced'
        self.store.finish(post('101'),plan);self.store.finish(self.p,self.a);sent=[]
        self.assertTrue(m.process_reset_notifications(self.store,lambda rows:sent.extend(r['post_id'] for r in rows)))
        self.assertEqual(sent,['100'])
        self.assertFalse(m.process_reset_notifications(self.store,lambda _:self.fail('plan too early')))

    def test_delivery_unknown_is_not_retried_after_restart(self):
        self.store.ingest([self.p]);self.store.finish(self.p,self.a)
        def timeout(_):raise m.MailDeliveryError('timeout',uncertain=True)
        with self.assertLogs(level='ERROR'):m.process_reset_notifications(self.store,timeout)
        self.store.recover();self.assertEqual(self.store.notification_stats(),{'unknown':1})
        self.assertFalse(m.process_reset_notifications(self.store,lambda _:self.fail('unsafe resend')))

if __name__=='__main__':unittest.main()
