# Gatekeeper para clientes: painel privado, login e conexão em um clique

Estado: as etapas 1 a 5 estão implementadas e testadas com a Meta simulada. As etapas 6 e 7 (App Review e abertura pública) não existem. Escrito em 20/12/2026.

## Objetivo

Hoje o Gatekeeper é um bot de uma conta só: o operador edita `posts.yaml`, mexe no painel da Meta e faz o deploy.
O alvo é o inverso: **o cliente entra, conecta o Instagram com um botão, escolhe o post, escreve a mensagem em um formulário e acompanha os resultados no painel dele. Toda a parte difícil (app da Meta, webhook, token, renovação, limites, segurança) fica comigo e é invisível para ele.**

## O que o cliente vê (e só isso)

1. **Criar conta.** E-mail, sem senha: recebe um link de acesso.
2. **Conectar Instagram.** Um botão. Abre a tela de login da própria Meta, ele aprova e volta. Sem colar token, sem painel de desenvolvedor, sem webhook.
3. **Escolher o post.** O painel lista os posts recentes dele com a miniatura (a API devolve a lista). Ele toca em um.
4. **Montar a campanha.** Palavra-chave, texto do botão, mensagem de entrega (texto ou links), trava de seguidores ligada ou não. Há uma prévia da conversa ao lado, igual à da demo.
5. **Ativar.** Um botão. Pausar e encerrar também são botões.
6. **Acompanhar.** Painel "Entregas do post" com os números dele.

Se algo precisar de ação dele (token vencido, conta que não é profissional), o painel mostra **um aviso com um botão**, não uma mensagem de erro técnica.

## O que o servidor faz sozinho

- Troca o código do login pelo token de longa duração e guarda criptografado.
- Assina o webhook daquela conta (`POST /{ig-id}/subscribed_apps` com `comments` e `messages`).
- Renova o token antes de vencer; se falhar, marca "reconectar" e avisa por e-mail.
- Recebe todos os webhooks em **uma URL só**, descobre de qual cliente é pelo ID da conta e roda o fluxo atual com a config daquele cliente.
- Aplica teto de envio, freio e interruptor **por cliente**.

## O que a documentação da Meta confirma (conferido em 20/12/2026)

- **Login do cliente:** o fluxo "Business Login for Instagram" abre uma janela de autorização e redireciona com um `code`, válido por 1 hora e de uso único. O servidor troca por um token curto (1 hora) e depois por um de **60 dias**, e essa troca precisa ser no servidor porque usa o App Secret.
- **Renovação:** o token pode ser renovado se tiver pelo menos 24 horas, não estiver vencido e a permissão `instagram_business_basic` tiver sido concedida. Cada renovação vale mais 60 dias.
- **Assinatura por conta:** com Instagram Login, o app assina os campos chamando o edge `subscribed_apps` da conta, com o token dela. `comments` pede `instagram_business_manage_comments` e `messages` pede `instagram_business_manage_messages`.
- **Níveis de acesso:** *Standard Access* serve só contas que você é dono ou administra e adicionou no painel do app. Contas de terceiros exigem **Advanced Access**, que exige **App Review e Business Verification**. A documentação de webhooks também diz que `comments` exige Advanced Access, e que o app precisa estar em modo **Live**.

Fontes: [Business Login for Instagram](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login), [Refresh Access Token](https://developers.facebook.com/docs/instagram-platform/reference/refresh_access_token/), [Instagram Webhooks](https://developers.facebook.com/documentation/instagram-platform/webhooks), [Webhook fields and permissions](https://developers.facebook.com/documentation/instagram-platform/webhooks/fields), [Comment moderation](https://developers.facebook.com/documentation/instagram-platform/comment-moderation).

**Não verificado:** quanto tempo o App Review leva, se ele costuma ser recusado e que documentos a Business Verification exige de uma pessoa física ou MEI. Também não confirmei o nome exato do campo de postbacks sob Instagram Login e se Standard Access recusa de fato contas sem papel no app (a documentação só diz "contas que você possui ou administra").

## O gargalo: a Meta, não o código

Sem Advanced Access, **só contas adicionadas como testadoras ou administradoras funcionam**. Para cliente real, o App Review (com vídeo mostrando o uso de cada permissão) e a Business Verification são obrigatórios, e o tempo deles não depende de mim. Enquanto isso, o piloto roda com 2 ou 3 contas conhecidas adicionadas como testadoras.

**Sem CNPJ não há caminho para clientes reais.** A documentação da Meta diz que a Business Verification é exigida de todo app que pede Advanced Access, e que a verificação individual deixa de valer depois que a de empresa é concluída. Não encontrei nenhum caminho para uma pessoa sem empresa registrada obter Advanced Access em um app que atende terceiros. O caminho usual no Brasil é abrir um **MEI** (o registro é feito no portal gov.br) e usar o Cartão CNPJ e o CCMEI na verificação, com o nome da empresa exatamente igual ao dos documentos. Os documentos aceitos vêm de guias de terceiros e não da Meta: confirme no Centro de Segurança do Gerenciador de Negócios. Antes de abrir o MEI, vale falar com um contador sobre custos e obrigações, porque isso é uma decisão sua e eu não dou aconselhamento financeiro ou legal.

Fontes: [Access Levels](https://developers.facebook.com/docs/graph-api/overview/access-levels), [Business Verification obrigatória para Advanced Access](https://developers.facebook.com/blog/post/2023/02/01/developer-platform-requiring-business-verification-for-advanced-access/), [App Review for Instagram API](https://developers.secure.facebook.com/documentation/instagram-platform/app-review).

## Arquitetura

Mesma aplicação FastAPI no Fly, com novas rotas. Sem segundo deploy.

```
Meta ──webhook──► /webhook (1 URL) ─► tenant pelo ig_id ─► fluxo atual (config do tenant)
Cliente ─► /app (painel, login) ─► /connect (OAuth) ─► /campaigns ─► /dashboard
```

### Dados (tabelas novas)

| Tabela | Guarda |
|---|---|
| `tenants` | id, nome, plano, estado (ativo, pausado), criado em |
| `users` | id, tenant_id, e-mail, criado em |
| `login_links` | hash do token de uso único, e-mail, expira em, usado em |
| `ig_accounts` | tenant_id, ig_id, token criptografado, vence em, estado (ok, reconectar) |
| `campaigns` | tenant_id, media_id, palavra-chave, textos, links, trava de seguidores, estado, `active_until` |
| `events` | o que já existe, com `tenant_id` e a chave de hash derivada do tenant, mais `username` e `comment_text` criptografados e com `expires_at` (30 dias) |

`campaigns` substitui o `posts.yaml`. O arquivo continua existindo só para a conta própria durante a migração.

### Isolamento entre clientes

- Toda consulta leva `tenant_id`, passado por uma única função de contexto. **Teste obrigatório:** o cliente A nunca lê, altera nem vê contagem do cliente B (rotas, webhook e painel).
- A chave do hash do ID da pessoa é derivada por cliente (`HMAC(chave-mestra, tenant_id)`). A mesma pessoa em dois clientes gera hashes diferentes, então não há como cruzar bases.
- Token do Instagram criptografado em repouso (AES-GCM), com a chave num segredo do Fly, nunca no banco nem em log. O token vai ao banco só criptografado e sai só para a chamada da Meta.

### Login

- **Link por e-mail** (sem senha para guardar ou vazar). Token de uso único, 15 minutos, guardado só como hash, com limite de pedidos por e-mail e por IP.
- Sessão em cookie `HttpOnly`, `Secure`, `SameSite=Lax`, com CSRF em todo formulário que altera dado.
- Recomendação: passkeys como segunda etapa, depois.
- Isso exige um serviço de e-mail transacional (conta nova, quase certamente com plano gratuito para esse volume, mas não conferi preço).

### Painel (o que o cliente vê)

- **Entregas do post:** igual ao painel da imagem de referência: quatro contadores (comentários, DMs enviadas, aguardando follow, liberados) e quatro colunas com um cartão por pessoa, mostrando o @, o texto do comentário e o estado ("Reservado", "Aguardando clique", "Não segue", "Entregue"). Há também as abas **Posts**, **Eventos** e **Config**.
- **De onde vêm os dados:** quase tudo chega pelo **webhook** da Meta, que já traz o @ e o texto do comentário e o toque no botão. A **Graph API** entra em três pontos: listar os posts do cliente com a miniatura, checar se a pessoa segue a conta e enviar a DM. Não há consulta periódica nem raspagem.
- **Campanhas:** lista, criar, pausar, encerrar, duplicar para outro post.
- **Conta:** estado da conexão, reconectar, exportar contagens, **apagar tudo** (revoga o token e apaga os dados daquele cliente).
- Visual igual ao site e à demo (Bigodudo, fundo escuro), em HTML renderizado pelo servidor com um pouco de JavaScript, para não criar um segundo sistema de front-end.

### Painel do operador (eu)

Lista de clientes, estado de cada conexão, erros e contagens por cliente, interruptor por cliente e global. Acesso só com sessão de operador e e-mail na lista permitida.

## Segurança e privacidade

- Assinatura do webhook, limite de corpo, interruptor e freio já existem e passam a ser por cliente.
- **Abuso:** um cliente pode usar o bot para spam. Teto de DMs por hora e por dia por cliente, pausa automática ao exceder, Termos de uso que proíbem spam.
- Links permitidos: `https`, e lista de domínios por cliente que o operador pode ampliar.
- **LGPD:** o cliente é o controlador e quem opera o serviço é o operador dos dados. Precisa de Termos, Política de Privacidade, contrato de tratamento e as URLs que a Meta exige para apps em modo Live (política de privacidade e **URL de exclusão de dados**, que o app precisa implementar). A política atual (`PRIVACY.md`) vira a base.
- **Decisão tomada: o painel mostra o @ e o texto do comentário.** Hoje o banco guarda só um hash, então isso volta a guardar dados pessoais de quem comentou. Regras para manter isso defensável: guardar só o que o painel mostra (@, texto, estado); **prazo padrão de 30 dias, depois apagar** (o hash de duplicidade continua pelos 90 dias já definidos); colunas do @ e do texto criptografadas; acesso só com o `tenant_id` do cliente; o cliente pode apagar tudo a qualquer momento; `PRIVACY.md`, a política pública e o contrato de tratamento passam a dizer isso. Atenuante: o comentário e o @ já são públicos no post do cliente.
- Log de auditoria de ações do cliente e do operador, sem dados pessoais.
- Banco: SQLite basta para o piloto. Passar para Postgres quando houver mais de algumas dezenas de clientes ativos ou quando for preciso mais de uma máquina.

## Etapas

0. **Pré-requisito, fora do código:** uma empresa registrada (MEI) para a Business Verification, mais política de privacidade pública, URL de exclusão de dados e vídeo de uso para o App Review. Sem isso as etapas 6 e 7 não andam.
1. **Tenancy no código atual:** `tenant_id` em tudo, contexto por cliente, `campaigns` no banco, os 79 testes continuando a passar e novos testes de isolamento. A conta própria vira o primeiro tenant.
2. **Conectar Instagram:** OAuth, troca de token, cofre criptografado, assinatura do webhook por conta, renovação e estado "reconectar".
3. **Campanhas:** seletor de post pela API, formulário com prévia, pausar, encerrar.
4. **Login e painel:** link por e-mail, sessão, painel de entregas, tela da conta, exclusão de dados.
5. **Endurecimento e piloto:** testes de isolamento e de abuso, painel do operador, 2 ou 3 contas testadoras.
6. **App Review:** envio com vídeo; ajustes conforme a resposta.
7. **Abertura pública:** termos e onboarding. Fora do escopo deste projeto aberto, que é de portfólio.

As etapas 1 a 5 não dependem da aprovação da Meta e podem ser feitas e testadas com contas testadoras.

## Decisões

Tomadas em 20/12/2026:

1. **Login por link no e-mail.** Exige uma conta num serviço de e-mail transacional, a ser criada por quem opera. A chave de API vai só para o segredo do servidor e nunca para o repositório.
2. **Painel com @ e texto do comentário**, com retenção de 30 dias, como descrito acima.
3. **Sem empresa registrada.** As etapas 1 a 5 seguem com contas testadoras. As etapas 6 e 7 (App Review e abertura) ficam bloqueadas até existir uma empresa para a Business Verification.

Em aberto:

4. **Quem são os primeiros clientes** do piloto (precisam ser contas profissionais e aceitar ser testadoras do app).
5. **Cobrança:** decidir antes da etapa 7.
