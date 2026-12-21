import os
import socket
import tempfile
from pathlib import Path

import pytest

os.environ.update({
    "OPENAI_API_KEY": "offline-provider-fixture", "PINECONE_API_KEY": "offline-provider-fixture",
    "INDEX_NAME": "offline-index", "RAG_SERVICE_TOKEN": "service-offline-fixture",
    "PINECONE_HOST": "https://offline-index.example", "PUBLIC_MODE": "false",
})

# Import settings from a temporary cwd so no local credential file can be read.
_original_cwd = Path.cwd()
_import_dir = tempfile.mkdtemp(prefix="rag-settings-tests-")
os.chdir(_import_dir)
from app.config import settings  # noqa: E402, I001
os.chdir(_original_cwd)


@pytest.fixture(autouse=True)
def isolated_contract(monkeypatch, tmp_path):
    def deny_network(*_args, **_kwargs):
        raise AssertionError("Provider network is forbidden in contract tests")
    monkeypatch.setattr(socket.socket, "connect", deny_network)
    monkeypatch.setattr(socket, "create_connection", deny_network)
    monkeypatch.setattr(settings, "tenant_data_dir", str(tmp_path))
    monkeypatch.setattr(settings, "public_mode", False)
    monkeypatch.setattr(settings, "state_root", str(tmp_path / "state"))
    (tmp_path / "demo.json").write_text('{"id":"demo","enabled":true}', encoding="utf-8")
    return tmp_path
