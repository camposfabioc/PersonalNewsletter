"""O YAML versionado (Assuntos e Filtros) e o modelo de Seguidos carregam e são válidos."""

from pathlib import Path

import pytest
from conftest import config_de_teste

from personalnewsletter.config import ErroDeConfiguracao, carregar

RAIZ = Path(__file__).parent.parent
CONFIG = RAIZ / "config" / "assuntos.yaml"
EXEMPLO = RAIZ / "config" / "seguidos.example.yaml"


def test_config_do_repositorio_e_valida():
    cfg = config_de_teste()

    assert cfg.prioridade[:3] == ["esportes", "shows", "ai"]
    assert [s.nome for s in cfg.seguidos_do("esportes")] == [
        "San Antonio Spurs", "Chelsea", "São Paulo FC", "PSV",
    ]  # fmt: skip
    assert cfg.assuntos["ai"].edicoes["diaria"].teto == 5
    assert all(s.fontes for s in cfg.seguidos_do("esportes"))


def test_exemplo_de_seguidos_e_valido():
    cfg = carregar(CONFIG, seguidos=EXEMPLO)

    assert cfg.seguidos
    assert all(s.assunto in cfg.assuntos for s in cfg.seguidos)


def test_sem_seguidos_yaml_a_config_carrega_sem_seguidos(tmp_path):
    (tmp_path / "assuntos.yaml").write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")

    assert carregar(tmp_path / "assuntos.yaml").seguidos == []


def test_seguidos_yaml_so_aceita_a_chave_seguidos(tmp_path):
    ruim = tmp_path / "seguidos.yaml"
    ruim.write_text("assuntos: {}\n", encoding="utf-8")

    with pytest.raises(ErroDeConfiguracao, match="só a chave"):
        carregar(CONFIG, seguidos=ruim)
