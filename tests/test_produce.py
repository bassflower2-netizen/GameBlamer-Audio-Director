import asyncio
import json
from pathlib import Path
import tempfile
import unittest
import wave
from types import SimpleNamespace
from audio_director.credits import Ledger, requests_from_plan
from audio_director.mcp_client import CreativeMCP
from audio_director.produce import acquire, read_plan, render_plan
from audio_director.probe import measure

ROOT = Path(__file__).resolve().parents[1]


class FakeSession:
    def __init__(self):
        self.calls = []
    async def list_tools(self, **kw):
        return SimpleNamespace(tools=[SimpleNamespace(name=n) for n in CreativeMCP.REQUIRED],
                               nextCursor=None)
    async def call_tool(self, name, args, **kw):
        self.calls.append((name,args))
        if name == "creative_generate_in_flow":
            data = {"flow_id":"flow","node_id":"node","estimate":{"credits":25,"generations_count":1}}
        elif name == "creative_run_flow_nodes":
            data = {"session_ids":["run"]}
        else:
            data = {"all_completed":True, "generations":[{"id":"id","content_url":"https://example.test/a",
                                                        "price":{"credits":23}}]}
        return SimpleNamespace(isError=False, structuredContent=data, content=[])


class FakeProvider:
    def __init__(self, fail=False):
        self.started = 0
        self.quoted = 0
        self.fail = fail
    async def quote(self, request):
        self.quoted += 1
        return {"credits":5,"flow_id":"mock","node_id":str(self.quoted)}
    async def start(self, quote):
        self.started += 1
        return {"flow_id":"mock", "session_ids":[str(self.started)]}
    async def finish(self, receipt):
        if self.fail:
            raise TimeoutError("Simulated interruption")
        return {"generation_id":receipt["session_ids"][0],"credits":4,"url":"mock"}
    async def download(self, result, destination):
        with wave.open(str(destination), "wb") as w:
            w.setparams((1,2,8000,0,"NONE","not compressed"))
            w.writeframes(bytes(16000))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plan = read_plan(ROOT / "examples/plan.json")

    def test_adapter_contract(self):
        async def run():
            session = FakeSession()
            adapter = CreativeMCP(session)
            await adapter.discover()
            quote = await adapter.quote(requests_from_plan(self.plan)["rain"])
            receipt = await adapter.start(quote)
            result = await adapter.finish(receipt)
            self.assertEqual(result["credits"],23)
            self.assertEqual(session.calls[0][1]["estimate_only"],True)
            self.assertEqual(session.calls[1][1]["node_ids"], ["node"])
        asyncio.run(run())

    def test_complete_pipeline_and_cache(self):
        provider = FakeProvider()
        with Ledger(self.root / "cache", 30) as ledger:
            files = asyncio.run(acquire(self.plan, ledger, provider, approve=lambda _: True, log=lambda _:None))
            self.assertEqual(provider.started, 4)
            self.assertEqual(ledger.status()["spent_milli"],16000)
            self.assertEqual(files, asyncio.run(acquire(self.plan, ledger, provider, log=lambda _:None)))
            self.assertEqual(provider.started, 4)
        wav, mp3 = render_plan(self.plan, files, self.root / "output", log=lambda _:None)
        self.assertAlmostEqual(measure({"wav":wav})["wav"], 7.0, delta=0.1)
        self.assertTrue(mp3.is_file())

    def test_budget_and_approval_prevents_start(self):
        provider = FakeProvider()
        with Ledger(self.root / "cache", 10) as ledger:
            with self.assertRaisesRegex(ValueError, "Budget"):
                asyncio.run(acquire(self.plan,ledger,provider,approve=lambda _:True,log=lambda _:None))
            self.assertEqual(provider.started,0)
        with Ledger(self.root / "other", 30) as ledger:
            with self.assertRaises(InterruptedError):
                asyncio.run(acquire(self.plan,ledger,provider,approve=lambda _:False,log=lambda _:None))
            self.assertEqual(provider.started,0)

    def test_fractional_provider_prices_full_pipeline(self):
        class FractionProvider(FakeProvider):
            async def quote(self, request):
                result = await super().quote(request)
                result["credits"] = 5.000000000000001
                return result
            async def finish(self, receipt):
                result = await super().finish(receipt)
                result["credits"] = 4.00012
                return result
        mock = FractionProvider()
        approved = []
        with Ledger(self.root / "fractional", 30) as ledger:
            asyncio.run(acquire(self.plan, ledger, mock,
                                approve=lambda amount: approved.append(amount) or True, log=lambda _:None))
            self.assertEqual(approved, [20.004])
            self.assertEqual(ledger.status()["spent_milli"], 16004)
            self.assertEqual(mock.started, 4)

    def test_resume_existing_run_without_resubmit(self):
        mock=FakeProvider(fail=True)
        with Ledger(self.root / "cache", 30) as ledger:
            with self.assertRaises(TimeoutError):
                asyncio.run(acquire(self.plan,ledger,mock,approve=lambda _:True,log=lambda _:None))
            self.assertEqual(mock.started,1)
        mock.fail=False
        with Ledger(self.root / "cache") as ledger:
            asyncio.run(acquire(self.plan,ledger,mock,approve=lambda _:True,log=lambda _:None))
            self.assertEqual(mock.started,4)
            self.assertEqual(ledger.status()["spent_milli"],16000)


if __name__ == "__main__":
    unittest.main()
