from pathlib import Path

import pytest

from personalnewsletter.config import carregar
from personalnewsletter.fontes import Ritmo, deezer


@pytest.fixture(autouse=True)
def _deezer_sem_espera(monkeypatch):
    """O ritmo da Deezer (0,1 s entre requisições) só vale para a API de verdade."""
    monkeypatch.setattr(deezer, "RITMO", Ritmo(0))


RAIZ = Path(__file__).parent.parent


def config_de_teste():
    """Assuntos/Filtros do repositório + Seguidos de teste (o real fica fora do git)."""
    return carregar(
        RAIZ / "config" / "assuntos.yaml",
        seguidos=RAIZ / "tests" / "fixtures" / "config" / "seguidos.yaml",
    )
