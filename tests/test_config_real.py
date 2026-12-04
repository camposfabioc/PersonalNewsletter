from pathlib import Path

from personalnewsletter.config import carregar

CONFIG = Path(__file__).parent.parent / "config" / "assuntos.yaml"


def test_config_do_repositorio_e_valida():
    cfg = carregar(CONFIG)

    assert cfg.prioridade[:3] == ["esportes", "shows", "ai"]
    assert [s.nome for s in cfg.seguidos_do("esportes")] == [
        "San Antonio Spurs", "Chelsea", "São Paulo FC", "PSV",
    ]  # fmt: skip
    assert cfg.assuntos["ai"].edicoes["diaria"].teto == 5
    assert all(s.fontes for s in cfg.seguidos_do("esportes"))


def test_instagram_nao_se_repete():
    handles = [s.instagram for s in carregar(CONFIG).seguidos if s.instagram]
    assert len(handles) == len(set(handles))
