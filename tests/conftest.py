import pytest


@pytest.fixture(autouse=True)
def isolar_nexus(monkeypatch, request):
    """A configuração local do desenvolvedor não deve abrir conexões na suíte."""
    if not request.node.get_closest_marker("integration"):
        monkeypatch.setattr("src.config.config.nexus_juris_env", None)


@pytest.fixture(autouse=True)
def isolar_banca_local(monkeypatch, request):
    """Os testes da banca tripla selecionam os três modelos explicitamente."""
    if not request.node.get_closest_marker("integration"):
        monkeypatch.setattr("src.config.config.model_counter_review", "")
        monkeypatch.setattr("src.config.config.model_arbiter", "")
