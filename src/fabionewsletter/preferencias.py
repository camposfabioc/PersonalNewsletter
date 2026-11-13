"""Preferências do leitor que moldam a Edição (spec 8.4, passo 3.3).

Duas fontes, ambas no SQLite:
- **Silêncios** (🔇): o que não aparece mais. Três alvos: um Seguido num Assunto, um veículo
  num Assunto ou um Assunto inteiro. Reversíveis (aviso com Desfazer e `/silencios`).
- **Votos** (👍/👎): o saldo de cada item vale para o Seguido (se o item tem) ou para o
  Assunto. Seguido com saldo maior vem antes dentro do Assunto na hora de cortar; Assunto
  desce ou sobe uma posição a cada `VOTOS_POR_POSICAO` votos líquidos.
- **Afinidade** (passo 3.4, `afinidade.py`): notícias parecidas com as que o leitor reagiu
  sobem (👍) ou descem (👎) no corte. Calculada na Edição, com os embeddings.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .config import Config
from .estado import Estado
from .novidade import Novidade

VOTOS_POR_POSICAO = 3


@dataclass(frozen=True)
class Preferencias:
    silencios: frozenset[tuple[str, str, str]] = frozenset()  # (assunto, tipo, alvo)
    saldos: Mapping[tuple[str, str | None], int] = field(default_factory=dict)
    afinidades: Mapping[str, float] = field(default_factory=dict)  # chave da Novidade → ±

    @classmethod
    def do_estado(cls, estado: Estado) -> Preferencias:
        return cls(
            silencios=frozenset((s.assunto, s.tipo, s.alvo) for s in estado.silencios_ativos()),
            saldos=estado.saldos_de_feedback(),
        )

    def silencia(self, n: Novidade) -> bool:
        if (n.assunto, "assunto", n.assunto) in self.silencios:
            return True
        if n.seguido and (n.assunto, "seguido", n.seguido) in self.silencios:
            return True
        return bool(n.noticia and (n.assunto, "veiculo", n.noticia.veiculo) in self.silencios)

    def peso_do_seguido(self, n: Novidade) -> int:
        """Saldo de votos do Seguido da Novidade (0 se ela não tem Seguido)."""
        return self.saldos.get((n.assunto, n.seguido), 0) if n.seguido else 0

    def afinidade(self, n: Novidade) -> float:
        """Quanto a Novidade se parece com o que o leitor curtiu (+) ou não (−)."""
        return self.afinidades.get(n.chave, 0.0)

    def aplicar(self, cfg: Config) -> Config:
        """A Config com os Assuntos reordenados pelos votos (os empates ficam como no YAML)."""

        def posicao(item: tuple[int, str]) -> tuple[float, int]:
            indice, assunto = item
            saldo = self.saldos.get((assunto, None), 0)
            return (indice - saldo / VOTOS_POR_POSICAO, indice)

        ordem = [a for _, a in sorted(enumerate(cfg.prioridade), key=posicao)]
        return cfg.model_copy(update={"prioridade": ordem})
