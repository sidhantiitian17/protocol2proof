"""Even simultaneous first readers of a transient study must share one review store."""
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from unittest.mock import patch
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.workflow import ReviewStore

class StoreInitializationTests(unittest.TestCase):
    def test_parallel_first_history_requests_initialize_a_single_transient_store(self):
        barrier=Barrier(2); creations=[]; lock=Lock()
        def create(path):
            # An ordinary storage stall widens the first-open interval.
            time.sleep(.1)
            instance=ReviewStore(path)
            with lock: creations.append(instance)
            return instance
        app=create_app()
        def read_history():
            with TestClient(app) as client:
                barrier.wait(timeout=3)
                return client.get("/api/history").status_code
        with patch("protocol2proof.workflow.ReviewStore",side_effect=create):
            with ThreadPoolExecutor(max_workers=2) as pool:
                f=[pool.submit(read_history) for _ in range(2)]
                self.assertEqual([200,200],[r.result(timeout=5) for r in f])
        for instance in creations: instance.close()
        self.assertEqual(1,len(creations))
