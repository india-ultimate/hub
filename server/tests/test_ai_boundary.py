"""Only the AI client (and the tournament agent's own transport) talks to a model."""

from pathlib import Path

from django.test import SimpleTestCase

SERVER = Path(__file__).resolve().parents[1]
ALLOWED = (SERVER / "ai" / "client.py", SERVER / "tournament_agent" / "clients")
MODEL_ENDPOINTS = ("/chat/completions", "opencode.ai", "OPENCODE_GO_BASE_URL")


class TestAIBoundary(SimpleTestCase):
    def test_only_the_client_reaches_the_model(self) -> None:
        offenders = []
        for path in SERVER.rglob("*.py"):
            if "migrations" in path.parts or path.name == Path(__file__).name:
                continue
            if any(path == ok or ok in path.parents for ok in ALLOWED):
                continue
            text = path.read_text()
            if path.name.startswith("test_") or "tests" in path.parts:
                continue
            offenders += [f"{path.relative_to(SERVER)}: {e}" for e in MODEL_ENDPOINTS if e in text]
        self.assertEqual([], offenders)
