"""Provider pacing, persistent deferral and safe telemetry; all remote replies mocked."""
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx
from spdsongtag.config import Config
from spdsongtag.db import DB, dumps
from spdsongtag.providers import Providers, ProviderCooldown, ProviderDeferred, ProviderError, retry_delay


class Clock:
    def __init__(self):
        self.value=1_800_000_000.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value+=seconds


class ProviderCooldownTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.cfg=Config(root/"music", root/"data", musicbrainz_url="https://catalog.example.test/ws/2",
                        mb_interval=0)
        self.db=DB(self.cfg.data/"db")
        self.clock=Clock()
        now_patch=patch("spdsongtag.providers.now",self.clock.now)
        sleep_patch=patch("spdsongtag.providers.time.sleep",self.clock.sleep)
        now_patch.start();sleep_patch.start()
        self.addCleanup(now_patch.stop);self.addCleanup(sleep_patch.stop)

    def provider(self, handler, *, cfg=None, db=None):
        p=Providers(db or self.db,cfg or self.cfg,client=httpx.Client(transport=httpx.MockTransport(handler)))
        self.addCleanup(p.close)
        return p

    def assertDeferred(self,call,reason,service):
        with self.assertRaises(ProviderDeferred) as failure:
            call()
        self.assertEqual(str(failure.exception),reason)
        self.assertEqual(failure.exception.reason,reason)
        self.assertEqual(failure.exception.service,service)
        return failure.exception.retry_at

    def test_numeric_retry_after_blocks_other_albums_and_survives_restart(self):
        calls=[]
        outcomes=[httpx.Response(200,json={"recordings":[]}),
                  httpx.Response(429,headers={"Retry-After":"120"}),
                  httpx.Response(200,json={"recordings":[{"id":"00000000-0000-0000-0000-000000000003"}]})]
        def handler(req):
            calls.append(req.url.path)
            return outcomes.pop(0)
        p=self.provider(handler)
        p.search_recordings("Known Empty","Fixture")
        blocked_at=self.clock.value
        end=self.assertDeferred(lambda:p.search_releases("First Trial","Fixture"),
                                "provider_rate_limited","mb")
        self.assertEqual(end,blocked_at+120)
        # A fresh instance (simulated process restart) reads the same DB.
        q=self.provider(handler, db=DB(self.cfg.data/"db"))
        self.clock.value+=60
        self.assertEqual(self.assertDeferred(lambda:q.search_releases("Another Trial","Fixture"),
                                            "provider_rate_limited","mb"),end)
        # Cached real results, even true negatives, do not consume network or extend the cooldown.
        self.assertEqual(q.search_recordings("Known Empty","Fixture")["recordings"],[])
        self.assertEqual(len(calls),2)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM http_cache")["n"],1)
        self.clock.value=end
        self.assertTrue(q.search_recordings("Uncached Trial","Fixture")["recordings"])
        self.assertEqual(len(calls),3)
        self.assertEqual(q.cooldown_until("mb"),0)
        events=self.db.all("SELECT category,state,source,detail,http_status,retry_after FROM audit_events ORDER BY id")
        self.assertEqual([x["state"] for x in events],["success","deferred","deferred","cache_hit","success"])
        self.assertEqual(events[1]["http_status"],429)
        self.assertEqual(events[1]["retry_after"],120)
        self.assertEqual(events[2]["http_status"],None)
        self.assertEqual(events[2]["retry_after"],60)
        self.assertEqual(events[1]["detail"],"provider_rate_limited")
        self.assertNotIn("First Trial",dumps(events))
        self.assertNotIn("example.test",dumps(events))

    def test_http_date_server_backoff_exponential_and_success_resets(self):
        calls=[]
        retry=format_datetime(datetime.fromtimestamp(self.clock.now()+180,timezone.utc),usegmt=True)
        outcomes=[httpx.Response(503,headers={"Retry-After":retry}),
                  httpx.Response(503,headers={"Retry-After":"1"}),
                  httpx.Response(200,json={"releases":[{"id":"00000000-0000-0000-0000-000000000003"}]}),
                  httpx.Response(503)]
        def handler(req):
            calls.append(req.url.path)
            return outcomes.pop(0)
        p=self.provider(handler)
        end=self.assertDeferred(lambda:p.search_releases("A","X"),"provider_http_503","mb")
        self.assertEqual(end,self.clock.now()+180)
        self.clock.value=end
        end=self.assertDeferred(lambda:p.search_releases("B","X"),"provider_http_503","mb")
        self.assertEqual(end,self.clock.now()+60) # previous transient failure counted
        self.clock.value=end
        self.assertTrue(p.search_releases("B","X")["releases"])
        end=self.assertDeferred(lambda:p.search_releases("C","X"),"provider_http_503","mb")
        self.assertEqual(end,self.clock.now()+30) # successful response reset failure streak
        self.assertEqual(len(calls),4)

    def test_transport_failure_does_not_cache_and_services_independent(self):
        calls=[]
        def handler(req):
            calls.append(req.url.host)
            if req.url.host=="catalog.example.test":
                raise httpx.ConnectError("fixture-not-a-secret",request=req)
            return httpx.Response(200,json={"status":"ok","results":[]})
        p=self.provider(handler)
        end=self.assertDeferred(lambda:p.search_releases("First","X"),"provider_unavailable","mb")
        self.assertEqual(end,self.clock.now()+30)
        self.assertDeferred(lambda:p.search_recordings("Second","X"),"provider_unavailable","mb")
        # AcoustID service does not inherit MusicBrainz's cooldown.
        self.assertEqual(p._json("https://api.acoustid.org/v2/lookup",
                                 {"client":"not-a-real-api-key","fingerprint":"fixture-fingerprint"},
                                 service="ac")["status"],"ok")
        self.assertEqual(calls,["catalog.example.test","api.acoustid.org"])
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM http_cache")["n"],1)
        events=dumps(self.db.all("SELECT * FROM audit_events"))
        for secret in ("fixture-not-a-secret","not-a-real-api-key","fixture-fingerprint",
                       "catalog.example.test","api.acoustid.org"):
            self.assertNotIn(secret,events)

    def test_public_musicbrainz_floor_persists_across_instances(self):
        instants=[]
        cfg=Config(self.cfg.root,self.cfg.data,mb_interval=0)
        def handler(req):
            instants.append(self.clock.now())
            return httpx.Response(200,json={"releases":[]})
        p=self.provider(handler,cfg=cfg)
        q=self.provider(handler,cfg=cfg,db=DB(self.cfg.data/"db"))
        p.search_releases("A","Fixture")
        q.search_releases("B","Fixture")
        p.search_releases("C","Fixture")
        # A local test config with interval=0 cannot bypass the actual public host floor,
        # even by opening another Providers instance.
        self.assertEqual(len(instants),3)
        for previous, latest in zip(instants,instants[1:]):
            self.assertGreaterEqual(latest-previous,1.09999)

    def test_true_not_found_cached_but_other_client_errors_are_not(self):
        rid="00000000-0000-0000-0000-000000000001"
        responses=[httpx.Response(404),httpx.Response(404),httpx.Response(401),
                   httpx.Response(200,json={"releases":[]}),httpx.Response(404),
                   httpx.Response(200,json={"status":"ok","results":[]})]
        calls=[]
        def handler(req):
            calls.append(req)
            return responses.pop(0)
        p=self.provider(handler)
        # Only the UUID resource endpoint's missing item gets a negative cache.
        self.assertIsNone(p.release(rid))
        self.assertIsNone(p.release(rid))
        with self.assertRaisesRegex(ProviderError,"provider_http_404"):
            p.search_releases("Missing","Fixture")
        with self.assertRaisesRegex(ProviderError,"provider_http_401"):
            p.search_releases("Missing","Fixture")
        self.assertEqual(p.search_releases("Missing","Fixture"),{"releases":[]})
        self.assertEqual(p.search_releases("Missing","Fixture"),{"releases":[]})
        # AcoustID's lookup is a fixed endpoint, not a UUID resource URL.
        url="https://api.acoustid.org/v2/lookup";params={"client":"fixture"}
        with self.assertRaisesRegex(ProviderError,"provider_http_404"):
            p._json(url,params,service="ac")
        self.assertEqual(p._json(url,params,service="ac"),{"status":"ok","results":[]})
        self.assertEqual(p._json(url,params,service="ac"),{"status":"ok","results":[]})
        self.assertEqual(len(calls),6)

    def test_malformed_success_never_becomes_cached_no_match(self):
        ident="00000000-0000-0000-0000-000000000001"
        other="00000000-0000-0000-0000-000000000002"
        responses=[{}, {"releases":None}, {"releases":[None]}, {"releases":[{}]}, {"releases":[]},
                   {"id":other,"media":[]}, {"id":ident}, {"id":ident,"media":[]},
                   {"id":ident}, {"id":ident,"releases":[]},
                   {"status":"ok"}, {"status":"ok","results":[]}]
        calls=[]
        def handler(req):
            calls.append(req.url.path)
            return httpx.Response(200,json=responses.pop(0))
        p=self.provider(handler)
        for _ in range(4):
            with self.assertRaisesRegex(ProviderError,"provider_invalid_response"):
                p.search_releases("Invalid","Fixture")
        self.assertEqual(p.search_releases("Invalid","Fixture"),{"releases":[]})
        self.assertEqual(p.search_releases("Invalid","Fixture"),{"releases":[]})
        for _ in range(2):
            with self.assertRaisesRegex(ProviderError,"provider_invalid_response"):
                p.release(ident)
        self.assertEqual(p.release(ident)["id"],ident)
        with self.assertRaisesRegex(ProviderError,"provider_invalid_response"):
            p.group_releases(ident)
        self.assertEqual(p.group_releases(ident),[])
        with self.assertRaisesRegex(ProviderError,"provider_invalid_response"):
            p._json("https://api.acoustid.org/v2/lookup",{"client":"fixture"}, service="ac")
        self.assertEqual(p._json("https://api.acoustid.org/v2/lookup",{"client":"fixture"},service="ac"),{"status":"ok","results":[]})
        self.assertEqual(len(calls),12)

    def test_previous_version_malformed_cached_response_is_discarded(self):
        from hashlib import sha256
        from spdsongtag.db import dumps
        from spdsongtag.providers import term
        for name,invalid in (("Legacy","{}"),("Legacy 404","null")):
            params={"fmt":"json","query":"release:"+term(name)+" AND artist:"+term("Fixture"),"limit":25}
            key=sha256(dumps([self.cfg.musicbrainz_url.rstrip("/")+"/release",params]).encode()).hexdigest()
            with self.db.connect() as c:
                c.execute("INSERT INTO http_cache VALUES(?,?,?)",(key,invalid,self.clock.value+86400))
        calls=[]
        def handler(req):
            calls.append(req.url.path)
            return httpx.Response(200,json={"releases":[]})
        p=self.provider(handler)
        for name in ("Legacy","Legacy 404"):
            self.assertEqual(p.search_releases(name,"Fixture"),{"releases":[]})
            self.assertEqual(p.search_releases(name,"Fixture"),{"releases":[]})
        self.assertEqual(len(calls),2)

    def test_enrichment_does_not_swallow_deferral_or_treat_as_incomplete_match(self):
        rid="00000000-0000-0000-0000-000000000001"
        gid="00000000-0000-0000-0000-000000000002"
        responses=[httpx.Response(200,json={"id":rid,"media":[],"release-group":{"id":gid}}),
                   httpx.Response(429,headers={"Retry-After":"60"}),
                   httpx.Response(200,json={"id":gid,"first-release-date":"2000",
                                            "primary-type":"Album"})]
        calls=[]
        def handler(req):
            calls.append(req.url.path)
            return responses.pop(0)
        p=self.provider(handler)
        end=self.assertDeferred(lambda:p.release(rid),"provider_rate_limited","mb")
        self.assertEqual(len(calls),2)
        self.clock.value=end
        self.assertEqual(p.release(rid)["release-group"]["primary-type"],"Album")
        # Previously successful release lookup can be reused; enrichment retried exactly once.
        self.assertEqual(len(calls),3)

    def test_legacy_cover_helper_defers_globally_without_downloading(self):
        calls=[]
        fixture_ids=["00000000-0000-0000-0000-000000000001","00000000-0000-0000-0000-000000000002"]
        def handler(req):
            calls.append(req.url.path)
            return httpx.Response(429,headers={"Retry-After":"1200"})
        p=self.provider(handler)
        end=self.assertDeferred(lambda:p.cover(fixture_ids[0]),"provider_rate_limited","caa")
        self.assertEqual(end,self.clock.now()+1200)
        q=self.provider(handler,db=DB(self.cfg.data/"db"))
        self.assertEqual(self.assertDeferred(lambda:q.cover(fixture_ids[1]),"provider_rate_limited","caa"),end)
        self.assertEqual(len(calls),1)
        self.assertFalse(list((self.cfg.data/"covers").glob("*.jpg")))

    def test_provider_event_retains_job_run_and_album_context(self):
        from spdsongtag.events import event_context
        p=self.provider(lambda req:httpx.Response(429,headers={"Retry-After":"120"}))
        token=event_context.set({"job_id":412,"run_id":34,"album_id":901})
        try:
            self.assertDeferred(lambda:p.search_releases("Fixture","X"),"provider_rate_limited","mb")
        finally:
            event_context.reset(token)
        event=self.db.one("SELECT * FROM audit_events WHERE category='provider'")
        self.assertEqual((event["job_id"],event["run_id"],event["album_id"]),(412,34,901))
        self.assertEqual(event["detail"],"provider_rate_limited")

    def test_retry_after_parser_invalid_negative_and_long_values(self):
        current=self.clock.now()
        self.assertEqual(retry_delay("0",current),0)
        self.assertEqual(retry_delay("86400",current),86400)
        for header in (None,"invalid","NaN","-123","Infinity"):
            self.assertEqual(retry_delay(header,current),0)
        self.assertEqual(retry_delay(format_datetime(datetime.fromtimestamp(current-120,timezone.utc),usegmt=True),current),0)


if __name__=="__main__":
    unittest.main()
