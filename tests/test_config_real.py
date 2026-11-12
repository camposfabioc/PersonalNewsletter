from pathlib import Path

from fabionewsletter.config import carregar

CONFIG = Path(__file__).parent.parent / "config" / "assuntos.yaml"


def test_config_do_repositorio_e_valida():
    cfg = carregar(CONFIG)

    assert cfg.prioridade[:8] == [
        "esportes", "shows", "ai", "projetos-ai", "milhas", "games", "espaco", "eindhoven",
    ]  # fmt: skip
    assert [s.nome for s in cfg.seguidos_do("esportes")] == [
        "San Antonio Spurs", "Chelsea", "São Paulo FC",
    ]  # fmt: skip
    assert cfg.assuntos["ai"].edicoes["diaria"].teto == 3
