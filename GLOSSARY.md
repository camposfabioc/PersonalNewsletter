# PersonalNewsletter

Um resumo diário que substitui o ato de seguir perfis em redes sociais: em vez de abrir o feed, o leitor recebe só as novidades que importam, agrupadas por assunto, num orçamento de ~5 minutos de leitura.

## Language

**Assunto**:
Um tema nomeado pelo leitor que agrupa o que ele acompanha (ex.: "Futebol", "Música eletrônica"). É a unidade de organização da Edição e o alvo principal do Feedback.
_Avoid_: Categoria, tópico, tag

**Seguido**:
Algo específico que o leitor acompanha dentro de um Assunto (ex.: o Chelsea, o San Antonio Spurs, um DJ). Substitui o "perfil que eu sigo" na rede social.
_Avoid_: Perfil, conta, entidade, alvo

**Fonte**:
Uma origem de onde o sistema obtém Novidades (ex.: uma API de placares, o feed de um site de notícias, um catálogo de lançamentos). Pertence a um Seguido (a API de placares → Chelsea) ou diretamente a um Assunto (o feed da ESA → Espaço). Pode ser trocada sem alterar o Seguido ou o Assunto.
_Avoid_: Feed, canal, origem

**Filtro**:
Os termos de inclusão e exclusão de um Assunto que decidem se um conteúdo de uma Fonte vira Novidade (ex.: em Milhas, excluir "trocar pontos por produtos").
_Avoid_: Regra, palavra-chave

**Novidade**:
Um fato novo sobre um Seguido ou um Assunto que ainda não apareceu em nenhuma Edição entregue (ex.: um resultado de jogo, um lançamento, um anúncio de show). Pode ser confirmada por várias Fontes, mas aparece uma única vez.
_Avoid_: Item, post, notícia, evento

**Orçamento de Leitura**:
O tempo máximo de leitura de uma Edição. Novidades que não cabem nele são omitidas por ordem de Preferência, e a Edição informa quantas ficaram de fora.
_Avoid_: Limite, tamanho

**Feedback**:
Uma manifestação do leitor sobre a Edição, por botão em um item ou por texto livre na conversa. Texto livre só vira Preferência depois que o leitor confirma a interpretação.

**Preferência**:
Um ajuste persistente que molda as próximas Edições: a prioridade de um Assunto ou Seguido, o silenciamento de um tipo de novidade, ou a inclusão/remoção de um Seguido.
_Avoid_: Regra, configuração, peso

**Edição**:
Uma entrega da newsletter num dia específico, contendo as Novidades desde a última Edição entregue, limitada pelo Orçamento de Leitura (~5 minutos).
_Avoid_: Digest, resumo, newsletter (para uma entrega individual)

**Edição Diária**:
A Edição enviada toda manhã com as novidades curtas (ex.: resultados de jogos).

**Edição de Sábado**:
A Edição que substitui a Edição Diária aos sábados: traz o conteúdo do dia mais os Assuntos de ritmo lento (ex.: lançamentos musicais, anúncios de shows), com Orçamento de Leitura maior (~15 minutos).
_Avoid_: Edição semanal, weekly
