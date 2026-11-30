"""Run with python -IB test_preflight.py <package-root>; no actual console, project or network."""
import asyncio
from contextlib import contextmanager
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(sys.argv.pop(1)).resolve();sys.path.insert(0,str(ROOT/'Runtime~'))
from launcher import codex_local as subject

class LaunchAdmission(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, when, cause):
        stop=threading.Event();started=threading.Event();record=[]
        run=SimpleNamespace(identity=SimpleNamespace(expires_at=time.time()+30))
        class Owner:
            alive_now=True;closed=False
            def alive(self):return self.alive_now
            def close(self):self.closed=True;return True
            def spawn(self,*a,new_console,**kw):
                assert new_console
                record.append('console');return SimpleNamespace(poll=lambda:0)
        owner=Owner()
        def update():
            if cause=='stop': stop.set()
            if cause=='expired': run.identity.expires_at=0
            if cause=='lost': owner.alive_now=False
        if when=='before': update()
        @contextmanager
        def profile(*args):
            record.append('profile');yield ['fixture'],{}
        async def check(*_):
            record.append('preflight');await asyncio.sleep(0)
            if when=='during':update()
        with patch.object(subject,'_owner',return_value=owner),patch.object(subject,'profile',profile),patch.object(subject,'verify_native',check):
            result=await subject.serve(run,None,None,stop=stop,started=started)
        self.assertEqual('console' in record,when=='never');self.assertEqual(started.is_set(),when=='never')
        if when=='before':self.assertNotIn('preflight',record)
        if when=='during':self.assertIn('preflight',record)
        self.assertTrue(result['profile_cleanup_complete']);self.assertTrue(result['process_cleanup_complete']);self.assertTrue(owner.closed)
        self.assertEqual(result['code'],{'stop':'STOPPED','lost':'CODEX_OWNER_LOST','expired':'CODEX_EXPIRED','none':'CODEX_CLOSED'}[cause])
    async def test_positive(self):await self.exercise('never','none')
    async def test_stop_before(self):await self.exercise('before','stop')
    async def test_stop_during(self):await self.exercise('during','stop')
    async def test_lost_before(self):await self.exercise('before','lost')
    async def test_lost_during(self):await self.exercise('during','lost')
    async def test_expired_before(self):await self.exercise('before','expired')
    async def test_expired_during(self):await self.exercise('during','expired')

if __name__=='__main__':unittest.main(verbosity=2)
