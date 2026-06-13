import pytest


@pytest.fixture
def fixed_embedding() -> list[float]:
    """Pre-computed 768-dim vector for storage tests — no embed() call needed."""
    return [float(i % 100) / 100.0 for i in range(768)]


@pytest.fixture
def async_fake_embed(fixed_embedding):
    """Async drop-in replacement for embed() — returns fixed_embedding without calling nomic."""
    async def _embed(text, **kw):
        return fixed_embedding
    return _embed


@pytest.fixture
def storage_paths(tmp_path, monkeypatch):
    """Redirect all storage paths to a temporary directory for test isolation."""
    import src.mnemosyne.client as client_module

    monkeypatch.setattr(client_module, "MEMORY_PATH", str(tmp_path / "memory"))
    monkeypatch.setattr(client_module, "AUDIT_DB_PATH", str(tmp_path / "audit.db"))
    monkeypatch.setattr(client_module, "EMERGENCY_PATH", str(tmp_path / "emergency"))
    monkeypatch.setattr(client_module, "_qdrant_client", None)
    yield tmp_path
