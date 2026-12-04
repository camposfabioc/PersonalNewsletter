"""Acervo de candidatas (passo 2.3c): a coleta roda a cada poucas horas e a Edição lê daqui.

Vários feeds guardam menos de um dia de histórico (Gematsu: 20 itens ≈ 23 h; ED Eindhoven:
30 itens ≈ 6 h). Coletando só às 08:00, a Diária perderia notícias e o sábado teria um dia em
vez da semana. Por isso as Fontes de conteúdo publicado (RSS; depois Deezer e RA) passam pelo
acervo; a ESPN, que já guarda o histórico na API, continua sendo consultada na hora da Edição.

**Momento** é o instante que conta para a janela. Normalmente é a data de publicação; mas um
item que só aparece no feed depois (feed gerado por scraping, publicação retroativa) conta a
partir de quando foi visto, desde que o atraso seja de no máximo `ATRASO_TOLERADO`. Mais velho
que isso é histórico do feed e fica com a data de publicação, que já caiu fora das janelas.

Na **primeira coleta de uma Fonte** (feed recém-adicionado, ou o primeiro `collect` no Pi) vale
sempre a data de publicação: senão os 2 dias de histórico do feed entrariam todos de uma vez
na Edição seguinte.

**Shows** (Resident Advisor, passo 2.8) contam sempre a partir de quando foram vistos, sem
limite de atraso: o artista Seguido entra no line-up de um festival anunciado meses antes, e o
`datePosted` do evento não muda. A primeira coleta da Fonte continua usando o `datePosted`. Para
o "já visto" valer até o show, a candidata fica no acervo até o evento passar (`Novidade.expira`),
mesmo depois da `RETENCAO`.
"""

from __future__ import annotations

from datetime import datetime, timedelta

ATRASO_TOLERADO = timedelta(days=2)
RETENCAO = timedelta(days=15)  # semana do sábado + teto de 3 dias da janela + folga


def momento(
    quando: datetime, visto_em: datetime, *, fonte_nova: bool = False, tipo: str = "noticia"
) -> datetime:
    if fonte_nova:
        return quando
    atraso = visto_em - quando
    if timedelta(0) < atraso and (tipo == "show" or atraso <= ATRASO_TOLERADO):
        return visto_em
    return quando
