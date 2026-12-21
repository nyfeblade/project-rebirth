"""User callbacks and client startup must not advance a lost journal."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import benchmark, broker, experiments, stream
from genesis2.isolation import Refused
from genesis2.supervisor import expected
from provider import DIGESTS

from test_broker import LOCK, IMAGE, MODEL, ANSWER
from test_evidence import CONFIG as OLD
from test_schedule import CONFIG, MISSION
from test_stream import meta


class Custody(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "trial"
        self.client = self.enterContext(patch.object(broker, "Provider")).return_value
        self.client.digest = DIGESTS[MODEL]
        self.client.ask.return_value = ANSWER
        self.exchange = self.enterContext(patch.object(broker, "_exchange"))
        self.during = False

        def exchange(docker, identity, task, infer, timeout):
            if self.during:
                self.path.unlink()
            return dict(
                **infer(),
                proof=dict(
                    policy="local-container-1",
                    image=IMAGE,
                    driver_sha256=broker.driver_id(),
                    runtime=expected()["kernel"],
                    removed=True,
                ),
                task_sha256=broker.text_id(task),
                client_tools=0,
                model_tools=0,
            )

        self.exchange.side_effect = exchange

    def change(self, event):
        self.path.unlink()

    def study(self):
        experiments.run(self.path, None, LOCK, MODEL, CONFIG, MISSION, self.change)

    def original(self):
        benchmark.run(self.path, None, LOCK, MODEL, OLD, self.change)

    def stream(self):
        stream.run(self.path, None, meta(), observe=self.change)

    def test_lost_in_callback(self):
        for job in (self.original, self.study, self.stream):
            with self.subTest(job=job.__name__):
                self.client.reset_mock()
                self.exchange.reset_mock()
                with self.assertRaisesRegex(Refused, "journal changed"):
                    job()
                self.assertEqual(self.client.ask.call_count, 1)
                self.assertEqual(self.exchange.call_count, 1)

    def test_lost_during_guest_launch(self):
        self.during = True
        for job in (self.original, self.study, self.stream):
            with self.subTest(job=job.__name__):
                self.client.reset_mock()
                with self.assertRaisesRegex(Refused, "journal changed"):
                    job()
                self.client.ask.assert_not_called()
