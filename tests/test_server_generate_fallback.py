import tempfile
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server


class _FakeClient:
    model = "fake-model"

    def reset_usage(self):
        pass

    def get_usage(self):
        return {
            "input_tokens": 1,
            "output_tokens": 2,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "total_tokens": 3,
        }


class _FakeOrchestrator:
    calls = []

    def __init__(self, *args, **kwargs):
        self.client = _FakeClient()

    def run(self, src_path, function_filter=None, target_functions=None):
        _FakeOrchestrator.calls.append({
            "src_path": src_path,
            "function_filter": function_filter,
            "target_functions": target_functions,
        })
        if target_functions:
            return {
                "status": "skipped",
                "reason": "no matching target functions",
                "functions_processed": 0,
                "details": [],
            }

        test_file = Path(tempfile.gettempdir()) / "fake_test_sample.py"
        test_file.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
        return {
            "status": "success",
            "test_file": str(test_file),
            "functions_processed": 1,
            "details": [
                {"function": "add", "pytest_passed": None, "syntax_ok": True},
            ],
        }


def test_generate_retries_with_name_filter_when_target_match_is_skipped():
    _FakeOrchestrator.calls = []
    payload = {
        "file_path": str((Path(server.PROJECT_ROOT) / "ToBeTested" / "sample.py").resolve()),
        "filename": "sample.py",
        "function_filter": ["add"],
        "target_functions": [
            {
                "function_id": "fn_fake",
                "file_path": str((Path(server.PROJECT_ROOT) / "ToBeTested" / "sample.py").resolve()),
                "name": "add",
                "start_line": 7,
                "end_line": 9,
            }
        ],
    }

    with patch.object(server, "OrchestratorAgent", _FakeOrchestrator):
        with server.app.test_client() as client:
            response = client.post("/api/generate", json=payload)

    data = response.get_json()
    assert response.status_code == 200
    assert data["success"] is True
    assert data["test_code"]
    assert len(_FakeOrchestrator.calls) == 2
    assert _FakeOrchestrator.calls[0]["target_functions"]
    assert _FakeOrchestrator.calls[1]["target_functions"] is None
    assert _FakeOrchestrator.calls[1]["function_filter"] == ["add"]
