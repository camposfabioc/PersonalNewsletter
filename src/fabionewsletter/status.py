"""Saúde das Fontes e o comando `/status` (spec 5.4 e 8.2, passo 3.6).

- **Rodapé da Edição**: Fonte com `MINIMO_DE_FALHAS` execuções seguidas sem dados vira uma linha
  "⚠️ Portal do Bitcoin sem dados há 2 dias" (no máximo `LIMITE_NO_RODAPE`; o resto vira "+N").
  Sucesso zera a contagem (`Estado.registrar_coleta`). Só entram Fontes que ainda estão no YAML.
- **`/status`**: última Edição, última coleta, quantas Fontes respondem (com as que falham e o
  último erro) e o que está silenciado.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import urlparse

from .config import Config
from .estado import Estado, SaudeFonte
from .formato import DIAS
from .janela import FUSO
from .telegram import escapar

MINIMO_DE_FALHAS = 2
LIMITE_NO_RODAPE = 5
ROTULOS = {
    "espn": "ESPN",
    "espn_rodada": "ESPN rodada",
    "gematsu": "Gematsu",
    "github_trending": "GitHub Trending",
    "deezer": "Deezer",
    "deezer_selo": "Deezer (selo)",
    "musicbrainz": "MusicBrainz",
    "ra_artista": "RA",
    "ra_promotor": "RA",
    "ra_club": "RA",
    "partyflock": "Partyflock",
}


def nomes_das_fontes(cfg: Config) -> dict[str, str]:
    """Fonte.chave → nome legível, de todas as Fontes do YAML (as que existem hoje)."""
    nomes: dict[str, str] = {}
    urls: dict[str, str] = {}
    for seguido in cfg.seguidos:
        for fonte in seguido.fontes:
            nomes[fonte.chave] = f"{_base(fonte)} · {seguido.nome}"
            urls[fonte.chave] = getattr(fonte, "url", "")
    for assunto in cfg.assuntos.values():
        for fonte in assunto.fontes:
            nomes.setdefault(fonte.chave, _base(fonte, no_assunto=True))
            urls.setdefault(fonte.chave, getattr(fonte, "url", ""))
    # Vários feeds do mesmo veículo (Passageiro de Primeira × 3): o final da URL distingue.
    for nome in {n for n in nomes.values() if list(nomes.values()).count(n) > 1}:
        for chave in [c for c, n in nomes.items() if n == nome and urls[c]]:
            nomes[chave] = f"{nome} ({_final_da_url(urls[chave])})"
    return nomes


def _base(fonte, no_assunto: bool = False) -> str:
    if fonte.tipo == "rss":
        return fonte.nome or urlparse(fonte.url).netloc
    rotulo = ROTULOS.get(fonte.tipo, fonte.tipo)
    return f"{rotulo} · {fonte.chave.split(':', 1)[1]}" if no_assunto else rotulo


def _final_da_url(url: str) -> str:
    partes = [p for p in urlparse(url).path.split("/") if p and p != "feed"]
    return partes[-1] if partes else urlparse(url).netloc


def avisos_de_fontes(estado: Estado, cfg: Config, agora: datetime) -> list[str]:
    """Linhas do rodapé (texto puro) das Fontes com `MINIMO_DE_FALHAS` falhas seguidas."""
    nomes = nomes_das_fontes(cfg)
    falhando = [s for s in estado.fontes_falhando(MINIMO_DE_FALHAS) if s.fonte in nomes]
    linhas = [f"⚠️ {nomes[s.fonte]} {_sem_dados(s, agora)}" for s in falhando[:LIMITE_NO_RODAPE]]
    if len(falhando) > LIMITE_NO_RODAPE:
        linhas.append(f"⚠️ +{len(falhando) - LIMITE_NO_RODAPE} Fontes sem dados (/status)")
    return linhas


def _sem_dados(s: SaudeFonte, agora: datetime) -> str:
    if s.ultimo_sucesso is None:
        return "nunca respondeu"
    return f"sem dados há {_duracao(agora - s.ultimo_sucesso)}"


def _duracao(d: timedelta) -> str:
    horas = d.total_seconds() / 3600
    if horas < 1:
        return "menos de 1 h"
    if horas < 24:
        return f"{int(horas)} h"
    dias = int(horas // 24)
    return "1 dia" if dias == 1 else f"{dias} dias"


def montar_status(estado: Estado, cfg: Config, agora: datetime) -> str:
    """Mensagem do `/status` (HTML do Telegram)."""
    nomes = nomes_das_fontes(cfg)
    saudes = {s.fonte: s for s in estado.saudes() if s.fonte in nomes}
    falhando = sorted((s for s in saudes.values() if s.falhas_seguidas), key=lambda s: s.fonte)
    sem_registro = len(nomes) - len(saudes)

    linhas = ["<b>Status</b>", ""]
    linhas.append(f"<b>Última Edição</b>: {_edicao(estado)}")
    ultima_coleta = max((s.ultima_execucao for s in saudes.values()), default=None)
    linhas.append(f"<b>Última coleta</b>: {_quando(ultima_coleta) if ultima_coleta else '—'}")

    resumo = [f"{len(saudes) - len(falhando)} ok"]
    if falhando:
        resumo.append(f"{len(falhando)} falhando")
    if sem_registro:
        resumo.append(f"{sem_registro} ainda não rodaram")
    linhas.append(f"<b>Fontes</b>: {' · '.join(resumo)}")
    for s in falhando:
        vezes = "1 falha" if s.falhas_seguidas == 1 else f"{s.falhas_seguidas} falhas seguidas"
        erro = escapar((s.ultimo_erro or "")[:100])
        linhas.append(
            f"⚠️ {escapar(nomes[s.fonte])}: {vezes}, {_sem_dados(s, agora)}"
            + (f"\n   <i>{erro}</i>" if erro else "")
        )

    silencios = estado.silencios_ativos()
    if silencios:
        lista = ", ".join(escapar(s.descricao) for s in silencios)
        linhas += [
            "",
            f"<b>Silenciado</b> ({len(silencios)}): {lista}",
            "Para desfazer: /silencios",
        ]
    return "\n".join(linhas)


def _edicao(estado: Estado) -> str:
    ultima = estado.ultima_edicao()
    if ultima is None:
        return "nenhuma ainda"
    tipo = "de sábado" if ultima.tipo == "sabado" else "diária"
    texto = f"{_quando(ultima.registrada_em)}, {tipo}, {ultima.status}"
    if ultima.status == "falhou":
        entregue = estado.ultima_entregue()
        texto += f" ({escapar((ultima.erro or '')[:100])})"
        texto += f"\n   a última entregue foi {_quando(entregue.registrada_em)}" if entregue else ""
    return texto


def _quando(quando: datetime) -> str:
    local = quando.astimezone(FUSO)
    return f"{DIAS[local.weekday()]} {local:%d/%m %H:%M}"
