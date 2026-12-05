import http.client
import json
import subprocess
import sys
from threading import Thread

from app.access import Actor
from app.domain.contracts import DEMOS, PROFILE
from app.http_api import create_server
from tests.support import CatalogCase, VIEWER, nonempty_example

VIEW_TOKEN = "fixture-viewer-is-local-only-001"
EDIT_TOKEN = "fixture-editor-is-local-only-002"
PUBLISH_TOKEN = "fixture-publisher-is-local-only-003"


class HttpTests(CatalogCase):
    def setUp(self):
        super().setUp()
        tokens = {VIEW_TOKEN: VIEWER, EDIT_TOKEN: Actor("http-editor", "editor"),
                  PUBLISH_TOKEN: Actor("http-publisher", "publisher")}
        self.server = create_server(("127.0.0.1", 0), self.catalog, tokens)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)
        self.generation = self.seed()

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def request(self, verb, path, token=None, body=None, extra=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        headers.update(extra or {})
        client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            client.request(verb, path, json.dumps(body) if body is not None else None, headers)
            response = client.getresponse()
            return response.status, dict(response.getheaders()), json.loads(response.read())
        finally:
            client.close()

    def test_health_is_public_profile_is_protected(self):
        self.assertEqual(self.request("GET", "/healthz")[2]["status"], "ok")
        status, headers, _ = self.request("GET", "/v1/profile")
        self.assertEqual((status, headers["WWW-Authenticate"]), (401, "Bearer"))
        self.assertEqual(self.request("GET", "/v1/profile", VIEW_TOKEN)[2]["title"], PROFILE["title"])

    def test_auth_role_gates_edit_and_audit(self):
        state = {"expected_generation": self.generation, "revision": 1}
        for token in (VIEW_TOKEN, EDIT_TOKEN):
            self.assertEqual(self.request("POST", "/v1/publish", token, state)[0], 403)
            self.assertEqual(self.request("GET", "/v1/audit", token)[0], 403)
        self.assertEqual(self.request("GET", "/v1/audit", PUBLISH_TOKEN)[0], 200)

    def test_live_query_and_structured_validation(self):
        query, expected = nonempty_example()
        status, headers, result = self.request("POST", "/v1/search", VIEW_TOKEN, {"query": query, "observe": True})
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(result["items"][0]["id"], expected)
        self.assertEqual(len(result["impression_id"]), 32)
        status, _, body = self.request("POST", "/v1/search", VIEW_TOKEN, {"query": []})
        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_chain_borrow_recall_is_served_over_http(self):
        chain = [
            {"id": "CH-A", "title": "链路甲", "text": "alpha bravo charlie delta echo foxtrot golf hotel",
             "start_ms": 1000, "end_ms": 2000, "license": "archive", "version": 1},
            {"id": "CH-B", "title": "链路乙", "text": "alpha bravo charlie delta echo foxtrot golf hotel",
             "start_ms": 3000, "end_ms": 4000, "license": "archive", "version": 1},
            {"id": "CH-C", "title": "链路丙", "text": "india juliet kilo lima mike november oscar papa",
             "start_ms": 5000, "end_ms": 6000, "license": "archive", "version": 1},
        ]
        for index, row in enumerate(chain, start=1):
            self.request("POST", "/v1/ingest", PUBLISH_TOKEN,
                         {"events": [{"id": row["id"], "sequence": 1, "record": row}]},
                         {"Idempotency-Key": f"ingest-{index}"})
        self.request("POST", "/v1/publish", PUBLISH_TOKEN,
                     {"revision": 1, "expected_generation": self.generation},
                     {"Idempotency-Key": "chain-publish"})
        for index, (left, right) in enumerate((("CH-A", "CH-B"), ("CH-B", "CH-C")), start=1):
            status, _, body = self.request("POST", "/v1/operate", EDIT_TOKEN, {
                "command": "resolve-pair",
                "expected_generation": self._current_generation(),
                "payload": {"clip": left, "version": 1, "candidate": right,
                            "candidate_version": 1, "decision": "duplicate"}},
                {"Idempotency-Key": f"resolve-{index}"})
            self.assertEqual(status, 200, body)
        status, _, body = self.request("POST", "/v1/search", VIEW_TOKEN, {"query": {"clip": "CH-A"}})
        self.assertEqual(status, 200)
        [candidate] = body["items"]
        self.assertEqual(candidate["id"], "CH-C")
        self.assertEqual(candidate["recall"], "borrowed")
        self.assertIsNone(candidate["similarity"])
        self.assertEqual([hop["clip"] for hop in candidate["path"]], ["CH-A", "CH-B", "CH-C"])
        self.assertEqual([hop["range_ms"] for hop in candidate["path"]],
                         [[1000, 2000], [3000, 4000], [5000, 6000]])
        status, _, body = self.request("POST", "/v1/search", VIEW_TOKEN,
                                       {"query": {"clip": "CH-A", "borrow": False}})
        self.assertEqual(body["items"], [])

    def _current_generation(self):
        return self.request("GET", "/v1/releases", PUBLISH_TOKEN)[2]["current"]["generation"]

    def test_invalid_content_type_and_duplicate_url_parameter(self):
        status, _, _ = self.request("POST", "/v1/search", VIEW_TOKEN, {"query": {}}, {"Content-Type": "text/plain"})
        self.assertEqual(status, 400)
        status, _, _ = self.request("GET", "/v1/audit?after=1&after=2", PUBLISH_TOKEN)
        self.assertEqual(status, 400)


class CliTests(CatalogCase):
    def run_cli(self, *args, input_json=None):
        return subprocess.run([sys.executable, "-m", "app", "--db", str(self.database), *args],
                              input=json.dumps(input_json) if input_json is not None else None,
                              capture_output=True, text=True, timeout=10)

    def test_cli_demo_seeds_and_returns_structured_case_results(self):
        result = self.run_cli("demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["passed"], len(DEMOS))
        self.assertEqual(len(report["examples"]), len(DEMOS))
        self.assertEqual(json.loads(self.run_cli("seed").stdout)["created"], False)

    def test_cli_reads_stdin_and_returns_json_errors(self):
        self.seed()
        query, expected = nonempty_example()
        result = self.run_cli("--role", "viewer", "--actor", VIEWER.name, "search", "-", input_json=query)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["items"][0]["id"], expected)
        denied = self.run_cli("--role", "viewer", "audit")
        self.assertEqual(denied.returncode, 2)
        self.assertIn("error", json.loads(denied.stderr))
