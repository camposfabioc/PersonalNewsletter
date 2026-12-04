import textwrap

import pytest

from personalnewsletter.config import ErroDeConfiguracao, FonteEspn, carregar

VALIDO = """
orcamento_minutos: {diaria: 5, sabado: 15}
prioridade: [esportes, musica]
assuntos:
  esportes:
    nome: Esportes
    edicoes: {diaria:, sabado:}
  musica:
    nome: Música
    edicoes:
      sabado: {janela: semana}
    filtro:
      excluir: ["remix contest"]
    fontes:
      - {tipo: rss, url: "https://example.com/feed", idioma: nl}
seguidos:
  - id: chelsea
    nome: Chelsea
    assunto: esportes
    fontes:
      - {tipo: espn, esporte: soccer, liga: all, time: "363"}
  - id: dj-x
    nome: DJ X
    assunto: musica
    instagram: djx
    fontes:
      - {tipo: deezer, artista_id: 123}
      - {tipo: ra_artista, artista_id: djx, assunto: esportes}
"""


def _escrever(tmp_path, texto):
    caminho = tmp_path / "assuntos.yaml"
    caminho.write_text(textwrap.dedent(texto), encoding="utf-8")
    return caminho


def _erro(tmp_path, texto) -> str:
    with pytest.raises(ErroDeConfiguracao) as exc:
        carregar(_escrever(tmp_path, texto))
    return str(exc.value)


def test_yaml_valido_carrega(tmp_path):
    cfg = carregar(_escrever(tmp_path, VALIDO))

    assert cfg.prioridade == ["esportes", "musica"]
    assert set(cfg.assuntos["esportes"].edicoes) == {"diaria", "sabado"}
    assert cfg.assuntos["musica"].edicoes["sabado"].janela == "semana"
    assert cfg.assuntos["musica"].fontes[0].idioma == "nl"

    chelsea = cfg.seguidos_do("esportes")[0]
    assert isinstance(chelsea.fontes[0], FonteEspn)
    assert chelsea.fontes[0].chave == "espn:soccer/all/363"

    dj = cfg.seguidos[1]
    deezer, ra = dj.fontes
    assert dj.assunto_da(deezer) == "musica"
    assert dj.assunto_da(ra) == "esportes"


def test_seguido_sem_assunto(tmp_path):
    texto = VALIDO.replace("    assunto: esportes\n    fontes:", "    fontes:", 1)
    msg = _erro(tmp_path, texto)
    assert "seguidos[0] (Chelsea).assunto: campo obrigatório" in msg


def test_seguido_com_assunto_inexistente(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("assunto: esportes\n", "assunto: futebol\n", 1))
    assert "Seguido 'chelsea': Assunto 'futebol' não existe" in msg


def test_fonte_sem_tipo(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("{tipo: espn, ", "{", 1))
    assert "seguidos[0] (Chelsea).fontes[0]: Fonte sem `tipo`" in msg


def test_fonte_de_tipo_desconhecido(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("tipo: deezer", "tipo: spotify", 1))
    assert "seguidos[1] (DJ X).fontes[0]: tipo de Fonte desconhecido 'spotify'" in msg


def test_campo_errado_na_fonte_aponta_o_caminho(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace('time: "363"', 'equipe: "363"', 1))
    assert "seguidos[0] (Chelsea).fontes[0].time: campo obrigatório" in msg
    assert "seguidos[0] (Chelsea).fontes[0].equipe: campo desconhecido" in msg


def test_prioridade_duplicada(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("[esportes, musica]", "[esportes, musica, esportes]"))
    assert "prioridade: Assunto 'esportes' aparece mais de uma vez" in msg


def test_prioridade_incompleta_ou_com_assunto_inexistente(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("[esportes, musica]", "[esportes, games]"))
    assert "prioridade: Assunto 'games' não existe em `assuntos`" in msg
    assert "prioridade: falta o Assunto 'musica'" in msg


def test_seguido_repetido(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("id: dj-x", "id: chelsea"))
    assert "seguidos: id 'chelsea' repetido" in msg


def test_fonte_direta_de_assunto_nao_aceita_assunto(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("idioma: nl}", "idioma: nl, assunto: esportes}"))
    assert "assuntos.musica.fontes[0]: `assunto` só vale em Fontes de Seguidos" in msg


def test_filtro_com_regex_invalida(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace('"remix contest"', '"remix (contest"'))
    assert "assuntos.musica.filtro.excluir: expressão inválida 'remix (contest'" in msg


def test_assunto_fora_de_todas_as_edicoes(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("edicoes: {diaria:, sabado:}", "edicoes: {}"))
    assert "assuntos.esportes.edicoes" in msg


def test_chave_repetida_no_yaml(tmp_path):
    texto = VALIDO.replace("  musica:\n    nome: Música", "  esportes:\n    nome: Música", 1)
    assert "chave repetida 'esportes'" in _erro(tmp_path, texto)


def test_arquivo_inexistente(tmp_path):
    with pytest.raises(ErroDeConfiguracao, match="não consegui ler"):
        carregar(tmp_path / "nao-existe.yaml")


def test_paises_do_seguido(tmp_path):
    texto = VALIDO.replace("    instagram: djx\n", "    instagram: djx\n    paises: [NL, BR]\n")
    cfg = carregar(_escrever(tmp_path, texto))
    chelsea, dj = cfg.seguidos

    assert chelsea.paises == ["NL"]  # padrão
    assert chelsea.acompanha_pais("nl") and not chelsea.acompanha_pais("BE")
    assert dj.acompanha_pais("BR") and not dj.acompanha_pais("DE")


def test_paises_todos(tmp_path):
    texto = VALIDO.replace("    instagram: djx\n", "    instagram: djx\n    paises: ['*']\n")
    assert carregar(_escrever(tmp_path, texto)).seguidos[1].acompanha_pais("PT")


def test_pais_invalido(tmp_path):
    msg = _erro(tmp_path, VALIDO.replace("    instagram: djx\n", "    paises: [Holanda]\n"))
    assert "seguidos[1] (DJ X).paises[0]" in msg
