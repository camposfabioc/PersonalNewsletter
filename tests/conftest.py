import pytest

from personalnewsletter.fontes import Ritmo, deezer


@pytest.fixture(autouse=True)
def _deezer_sem_espera(monkeypatch):
    """O ritmo da Deezer (0,1 s entre requisições) só vale para a API de verdade."""
    monkeypatch.setattr(deezer, "RITMO", Ritmo(0))
