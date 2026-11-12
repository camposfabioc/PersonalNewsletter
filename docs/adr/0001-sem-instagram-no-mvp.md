# O MVP não lê o Instagram

O projeto existe para substituir os perfis seguidos no Instagram, mas no MVP ele não busca nada no Instagram: cada Seguido e cada Assunto é atendido por uma Fonte estruturada (API de placares da ESPN, Deezer, Resident Advisor) ou pelo feed RSS do site que o perfil espelhava. O Instagram não tem API para ler perfis de terceiros, e scraping é frágil e arrisca a conta. Por isso a lista de perfis seguidos (export de dados do Instagram) é usada só uma vez, na triagem inicial, para descobrir *o que* acompanhar, nunca como Fonte.

## Considered Options

- RSSHub/RSS-Bridge rodando no Pi: fica reservado para um Seguido que não tenha nenhuma alternativa.
- Graph API Business Discovery: oficial, mas exige conta profissional ligada a uma Página do Facebook e só lê contas comerciais.
- Apify (scraping pago): custo recorrente e mesma fragilidade.
