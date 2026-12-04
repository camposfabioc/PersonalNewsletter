from dataclasses import replace
from datetime import UTC, date, datetime

from personalnewsletter.config import Config
from personalnewsletter.hype import aplicar
from personalnewsletter.novidade import LancamentoJogo, Noticia, Novidade
from personalnewsletter.orcamento import cortar

AGORA = datetime(2026, 11, 14, 8, 0, tzinfo=UTC)


def _lancamento(jogo, dia=date(2026, 11, 20), seguido=None):
    return Novidade(
        chave=f"lj:{jogo}",
        tipo="lancamento_jogo",
        assunto="games",
        fonte="gematsu:todos",
        quando=AGORA,
        titulo=f"{jogo} launches November 20",
        seguido=seguido,
        lancamento_jogo=LancamentoJogo(jogo, "lanca", dia, "November 20", ("PS5",)),
    )


def _noticia(titulo, veiculo, chave=None):
    return Novidade(
        chave=chave or f"n:{veiculo}:{titulo}",
        tipo="noticia",
        assunto="games",
        fonte=f"rss:{veiculo}",
        quando=AGORA,
        titulo=titulo,
        noticia=Noticia(veiculo=veiculo, idioma="en"),
    )


def _hypes(lancamentos, noticias):
    return {n.lancamento_jogo.jogo: n.lancamento_jogo.hype for n in aplicar(lancamentos, noticias)}


def test_conta_veiculos_diferentes_que_citam_o_jogo():
    noticias = [
        _noticia("Dome Keeper coming to PS5 on December 14", "Gematsu"),
        _noticia("Dome Keeper review: mining for fun", "Push Square"),
        _noticia("Dome Keeper gets a new trailer", "Push Square"),  # mesmo veículo: conta uma vez
        _noticia("Dome Keeper is out now", "VGC"),
        _noticia("Station to Station arrives", "Nintendo Life"),
    ]
    h = _hypes([_lancamento("Dome Keeper"), _lancamento("Station to Station")], noticias)

    assert h == {"Dome Keeper": 3, "Station to Station": 1}


def test_subtitulo_conta_pelo_nome_principal():
    noticias = [
        _noticia("God of War spin-off is coming to PS4", "VGC"),
        _noticia("Sons of Sparta, a God of War prequel", "Eurogamer"),
    ]
    h = _hypes([_lancamento("God of War: Sons of Sparta")], noticias)
    assert h == {"God of War: Sons of Sparta": 2}


def test_nome_inteiro_so_casa_como_palavra_e_ignora_nomes_curtos():
    noticias = [
        _noticia("Zero Hour for PS5 launches", "Gematsu"),
        _noticia("The Zero Hours of crunch", "VGC"),  # "zero hours" não é "zero hour"
        _noticia("Don't Fret launches", "Gematsu"),
        _noticia("Go to the moon", "VGC"),
    ]
    h = _hypes([_lancamento("Zero Hour"), _lancamento("Go")], noticias)
    assert h == {"Zero Hour": 1, "Go": 0}  # "Go" tem 2 letras: nem procura


def test_sem_noticias_o_hype_e_zero_e_o_resto_passa_intacto():
    outra = _noticia("Qualquer", "VGC")
    saida = aplicar([_lancamento("Dome Keeper"), outra], [])

    assert saida[0].lancamento_jogo.hype == 0 and saida[1] == outra


CFG = Config.model_validate(
    {
        "orcamento_minutos": {"diaria": 5, "sabado": 30},
        "prioridade": ["games"],
        "assuntos": {
            "games": {
                "nome": "Games",
                "edicoes": {"sabado": {"teto": 1, "teto_lancamentos": 2}},
            }
        },
    }
)


def test_sabado_fica_com_os_dois_lancamentos_mais_citados_e_uma_noticia():
    nomes = ["Alfa Game", "Beta Game", "Gama Game", "Delta Game"]
    lancamentos = [_lancamento(n) for n in nomes]
    mencoes = {"Gama Game": ["VGC", "Eurogamer", "Push Square"], "Beta Game": ["VGC", "Eurogamer"]}
    noticias = [
        _noticia(f"{jogo} announced", v) for jogo, veiculos in mencoes.items() for v in veiculos
    ]
    todas = aplicar(lancamentos, noticias) + noticias[:2]

    corte = cortar(todas, CFG, "sabado")

    escolhidos = [n.lancamento_jogo.jogo for n in corte.escolhidas if n.lancamento_jogo]
    omitidos = [n.lancamento_jogo.jogo for n in corte.omitidas if n.lancamento_jogo]
    assert escolhidos == ["Gama Game", "Beta Game"]  # na ordem do hype
    assert sorted(omitidos) == ["Alfa Game", "Delta Game"]
    assert sum(n.tipo == "noticia" for n in corte.escolhidas) == 1


def test_lancamento_de_jogo_seguido_vem_antes_do_mais_citado():
    lancamentos = [_lancamento("Famoso Game"), _lancamento("Meu Jogo", seguido="meu-jogo")]
    noticias = [_noticia("Famoso Game é hype", v) for v in ("VGC", "IGN", "Eurogamer")]

    corte = cortar(aplicar(lancamentos, noticias), CFG, "sabado")

    assert [n.lancamento_jogo.jogo for n in corte.escolhidas] == ["Meu Jogo", "Famoso Game"]


def test_hype_sobrevive_ao_json_do_acervo():
    from personalnewsletter.novidade import de_dict, para_dict

    n = aplicar([_lancamento("Dome Keeper")], [_noticia("Dome Keeper review", "VGC")])[0]
    assert de_dict(para_dict(n)).lancamento_jogo.hype == 1
    antigo = para_dict(n)
    del antigo["lancamento_jogo"]["hype"]  # gravado antes do campo existir
    assert de_dict(antigo).lancamento_jogo.hype == 0


def test_empate_de_hype_fica_com_o_que_sai_primeiro_e_sem_data_por_ultimo():
    lancamentos = [
        _lancamento("Cedo Game", date(2026, 11, 16)),
        _lancamento("Meio Game", date(2026, 12, 1)),
        _lancamento("Tarde Game", date(2027, 5, 1)),
    ]
    sem_data = _lancamento("Sem Data Game")
    sem_data = replace(sem_data, lancamento_jogo=replace(sem_data.lancamento_jogo, data=None))

    corte = cortar([sem_data, *reversed(lancamentos)], CFG, "sabado")

    assert [n.lancamento_jogo.jogo for n in corte.escolhidas] == ["Cedo Game", "Meio Game"]
    assert [n.lancamento_jogo.jogo for n in corte.omitidas] == ["Tarde Game", "Sem Data Game"]
