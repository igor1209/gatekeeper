<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.png">
    <img src="assets/logo.png" width="200" alt="Gatekeeper, o guarda de bigode de morsa">
  </picture>
</p>

<h1 align="center">Gatekeeper</h1>

<p align="center">
  <em>Ele não sorri. Ele confere se você segue. Aí abre a porta.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12-111111?style=flat-square" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-111111?style=flat-square" alt="FastAPI">
  <img src="https://img.shields.io/badge/SQLite-111111?style=flat-square" alt="SQLite">
  <img src="https://img.shields.io/badge/Docker-111111?style=flat-square" alt="Docker">
  <img src="https://img.shields.io/badge/API%20oficial%20da%20Meta-111111?style=flat-square" alt="API oficial da Meta">
  <img src="https://img.shields.io/badge/licen%C3%A7a-MIT-111111?style=flat-square" alt="Licença MIT">
</p>

---

Você conhece o cara. Boné preto, bigode de morsa, uma sobrancelha sempre erguida. Fica na porta e não deixa ninguém passar sem saber se a pessoa segue a conta.

O Gatekeeper põe esse cara no seu Instagram. A pessoa comenta uma palavra-chave no post, ele responde o comentário, manda uma DM com um botão, confere se ela segue o perfil e só então entrega o material.

Tudo pela API oficial da Meta: webhooks e Graph API. Sem scraping, sem login por senha.

> Projeto aberto, feito para estudo e portfólio, sem vínculo com a Meta. Use por sua conta e dentro das [políticas da Meta](https://developers.facebook.com/docs/messenger-platform/policy/). Não há suporte garantido.

**Veja funcionando, sem instalar nada:** [site e simulação interativa](https://igor1209.github.io/gatekeeper/) · [painel de demonstração](https://igor1209.github.io/gatekeeper/demo/) (dados fictícios, tudo no navegador).

## O que tem aqui

1. **O bot do Instagram.** Comentário com palavra-chave, DM com botão, checagem de follow e entrega. É a parte mais madura.
2. **Modo vários clientes.** Cada cliente conecta o próprio Instagram por um link, tem campanhas e números separados, e entra num painel só dele. O operador gerencia tudo em `/admin`.
3. **Um canal de WhatsApp e um agente de agendamento** em protótipo, sobre o Managed Agents da Anthropic.
4. **O site de apresentação** e uma demo interativa, em `site/`.

## Telas

Dados de exemplo, todos fictícios.

| Painel do operador | Clientes |
|---|---|
| ![Visão geral do operador](docs/img/operator-overview.jpg) | ![Lista de clientes](docs/img/operator-clients.jpg) |
| **Campanhas da conta própria** | **Formulário com prévia da conversa** |
| ![Campanhas](docs/img/own-campaigns.jpg) | ![Formulário de campanha](docs/img/campaign-form.jpg) |

**Painel do cliente**, aberto por um link de uso único gerado pelo operador:

![Painel do cliente](docs/img/client-panel.jpg)

## Estado atual

| Parte | Estado |
|---|---|
| Comentário -> DM com botão -> checagem de follow -> entrega (Instagram) | Implementado, testado e rodou em produção com uma conta própria |
| Privacidade e proteções (HMAC dos IDs, retenção de 90 dias, teto de envio, freio, `appsecret_proof`, CI de segurança) | Implementado |
| Painel do operador (`/admin`) e painel do cliente (`/painel`), campanhas com busca, edição, duplicação, pausa e CSV | Implementado e testado. **Nunca rodou com clientes reais** |
| Conectar o Instagram do cliente por link (OAuth), cofre de tokens, renovação | Implementado e testado **só com a Meta simulada** |
| Canal de WhatsApp com resposta fixa de teste (M1) | Implementado; só responde "modo de teste" |
| Agente de WhatsApp no Managed Agents (M2) | **Protótipo.** Testado só com cliente falso: nunca rodou contra a API real, e o `scripts/eval_injection.py` nunca foi executado |
| Agenda do Google (M3) | **Não existe.** Só há agenda em memória, para teste e demonstração |
| Abrir para clientes de verdade | **Não feito.** Exige App Review e Business Verification da Meta, que pedem uma empresa registrada |

Desenho do agente em [docs/whatsapp-agent-design.md](docs/whatsapp-agent-design.md), do modo multi-cliente em [docs/multitenant-panel-design.md](docs/multitenant-panel-design.md), revisão de segurança em [docs/security-review-tenancy.md](docs/security-review-tenancy.md) e revisão de textos em [docs/ux-review.md](docs/ux-review.md).

## Como funciona

```mermaid
flowchart TD
    A["Comentário 'GUIA' no post"] --> B["Webhook de comentários<br/>valida a assinatura"]
    B --> C{"A palavra-chave<br/>bate com o post?"}
    C -- não --> X["Ignora"]
    C -- sim --> D["Reserva no SQLite<br/>1 por pessoa por post"]
    D --> E["DM com botão<br/>+ resposta pública"]
    E --> F["Pessoa toca no botão<br/>webhook de postback"]
    F --> G{"Segue a conta?"}
    G -- não --> H["Pede o follow<br/>'Já segui' / 'Seguir'"]
    H --> F
    G -- sim --> I["Entrega o material"]
```

O mesmo fluxo em texto, para um post com a palavra `guia`:

```
Pessoa       comenta "guia"
Gatekeeper   1. confere assinatura, post e palavra-chave
             2. reserva (post, pessoa) no banco: segundo comentário não gera segunda DM
             3. manda DM com um botão e responde o comentário
Pessoa       toca no botão
Gatekeeper   4. pergunta à Meta se ela segue a conta
             5a. não segue: manda "Já segui" e "Seguir @conta" (volta ao passo 4)
             5b. segue: entrega os links e marca como entregue
```

Os textos de cada passo são configuráveis por post.

## Recursos

- **Palavra-chave tolerante.** Ignora maiúsculas, minúsculas e acentos.
- **Trava de seguidores.** Checa `is_user_follow_business` antes de liberar. Dá para desligar por campanha.
- **Sem duplicidade.** Índice único `(cliente, post, pessoa)` no SQLite: se o webhook chegar duas vezes, a DM sai uma só.
- **Campanhas pelo painel ou em YAML.** Palavra-chave, resposta pública, mensagem, links, todos os textos da conversa (botões, pedido de follow), data de encerramento e pausa.
- **Prévia da conversa** no formulário, montada com os textos salvos ou os padrões.
- **Posts novos sem redeploy.** A regra `"*"` no YAML vale para qualquer post publicado depois de uma data de corte.
- **Mensagens longas.** Divide por parágrafo para respeitar o limite de 1000 bytes por texto.
- **Painéis sem JavaScript**, com a fonte servida pelo próprio app e uma política de conteúdo (CSP) restrita.
- **Logs sem dados pessoais.** Os IDs aparecem só como HMAC.

## Decisões de arquitetura

- **FastAPI com tarefas em segundo plano.** A Meta reenvia o webhook se a resposta demorar, então o servidor devolve 200 e processa depois.
- **SQLite em um volume.** Uma máquina, poucos escritores, nenhum serviço extra para manter. O custo: sem alta disponibilidade e sem backup próprio.
- **Idempotência no banco.** A garantia de "uma DM por pessoa por post" vem de um índice único, não de lógica em memória.
- **Vários clientes por `tenant_id`.** Toda linha de dados leva o cliente. O cliente de uma sessão vem só do cookie assinado, nunca de um campo de formulário, e há testes de que um cliente não alcança os dados do outro. A chave do HMAC é derivada por cliente; a conta própria mantém a chave mestra para preservar os hashes que já existiam.
- **Tokens dos clientes cifrados.** AES-GCM, com o cliente e a conta no AAD, então um token copiado para outra linha do banco não decifra.
- **Painéis em HTML do servidor.** Sem build de front-end, sem JavaScript, uma página por pedido. Operador e cliente usam o mesmo código de lista e formulário de campanhas.
- **Agente de WhatsApp com poder mínimo.** O modelo só chama 4 ferramentas fixas; quem confirma uma reserva é o código, a partir da resposta da agenda, nunca o texto do modelo.

## Decisões de segurança e privacidade

- **Webhook:** assinatura `X-Hub-Signature-256` obrigatória, corpo limitado a 256 KB e o app não inicia sem `APP_SECRET`, `VERIFY_TOKEN`, `IG_ID` e `IG_ACCESS_TOKEN`.
- **Graph API:** toda chamada leva `appsecret_proof` (HMAC-SHA256 do token com o App Secret), então um token vazado não funciona sozinho.
- **Rotas:** sem `/docs` nem `/openapi.json`, erros genéricos, cabeçalhos de segurança em toda resposta (HSTS, `nosniff`, sem iframe, `no-store`, `noindex`), limite de pedidos por IP e bloqueio de quem varre rotas inexistentes.
- **Login do operador:** senha com scrypt, cookie `HttpOnly`/`SameSite=Strict`, 5 tentativas por 10 minutos por IP e checagem de `Origin`. O par `admin`/`admin` só existe com `APP_ENV=dev` e a partir da própria máquina.
- **Login do cliente:** link de uso único de 24 horas; a prévia de link do WhatsApp não gasta o acesso.
- **Abuso:** teto de DMs por hora, freio após 5 falhas seguidas da Meta e interruptor de emergência (`BOT_ENABLED=false`).
- **Links:** só `https` e só domínios listados em `allowed_domains`.
- **Container:** roda sem root, imagem base fixada por digest e dependências instaladas com hash (`--require-hashes`).
- **CI:** pytest, ruff, bandit, pip-audit e gitleaks a cada push.
- **Dados:** o banco guarda um HMAC do ID da pessoa, não o @ nem o texto do comentário, e apaga registros com mais de 90 dias. Ver [PRIVACY.md](PRIVACY.md) e [SECURITY.md](SECURITY.md).

## Começando

### Ver os painéis em 2 minutos, sem Meta

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # valores de teste servem; veja o comentário de cada variável
APP_ENV=dev uvicorn app.main:app --port 8000
```

Abra `http://localhost:8000/admin/login` (`admin` / `admin`, só em `APP_ENV=dev` e só da própria máquina). Crie um cliente, gere o link de acesso ao painel e abra em outra janela anônima.

### Com uma conta própria do Instagram

Você precisa de uma conta profissional e de um app Business na Meta.

1. **App na Meta.** Crie um app Business com o caso de uso de Instagram (API setup with Unified login), adicione a conta como testadora e gere o token.
2. **Webhook.** Aponte a Callback URL para `https://SEU_DOMINIO/webhook`, use o mesmo `VERIFY_TOKEN` do `.env` e assine os campos `comments` e `messaging_postbacks`.
3. **Permissões.** `instagram_basic`, `instagram_manage_comments` e `instagram_manage_messages`.
4. **Ative "Require app secret"** no app. O código já manda o `appsecret_proof` em toda chamada.

```bash
cp posts.example.yaml posts.yaml  # ou crie as campanhas em /admin/conta
python -m scripts.list_media      # pega os media_id dos seus posts
```

Para receber webhooks localmente, exponha a porta com um túnel HTTPS, por exemplo `cloudflared tunnel --url http://localhost:8000`.

### Vários clientes (precisa de app aprovado pela Meta)

Defina `TOKEN_ENC_KEY` (`python -m scripts.gen_secret`), `IG_APP_ID`, `IG_APP_SECRET` e `PUBLIC_BASE_URL`, e cadastre `PUBLIC_BASE_URL/connect/callback` como endereço de retorno em "Business login settings". Sem o App Review da Meta, só contas adicionadas como testadoras conseguem conectar. Passo a passo do operador em [docs/operator-guide.md](docs/operator-guide.md).

## Configurando uma campanha

Pelo painel (`/admin/conta` ou `/painel/campanhas`) ou, para a conta própria, em `posts.yaml`:

```yaml
posts:
  - name: exemplo-guia
    media_id: "17900000000000000"   # rode scripts/list_media.py
    keyword: "guia"
    gate: true                      # true = botão -> checa follow -> entrega
    account: "seu_usuario"          # conta que a pessoa precisa seguir
    public_reply: "Te mandei na DM ✅"
    links_text: "Tá na mão! Aqui está o material ⬇️"
    links:
      - "Guia: https://example.com/guia"
      - "Checklist: https://example.com/checklist"
```

Mais exemplos em [posts.example.yaml](posts.example.yaml): mensagem final livre, post sem trava (`gate: false`) e posts novos com `media_id: "*"`.

## Stack

Python 3.12 · FastAPI · httpx · SQLite · PyYAML · cryptography · pytest · Docker. Site em HTML, CSS e JavaScript puros, sem build.

## Estrutura

```
app/
  main.py           servidor FastAPI e o fluxo comentário -> botão -> follow -> entrega
  webhook.py        assinatura e parser dos eventos do Instagram
  meta.py           cliente da Graph API (DM, botões, resposta pública, follow)
  matcher.py        normalização e busca da palavra-chave
  posts.py          configuração de campanha e divisão de mensagens
  db.py             SQLite: clientes, contas, campanhas, dedupe, estatísticas e retenção
  tenancy.py        contexto por cliente e roteamento do webhook pela conta do Instagram
  connect.py        conectar o Instagram do cliente (OAuth) por link assinado
  vault.py          cofre AES-GCM dos tokens dos clientes
  links.py          links assinados de uso único
  refresh.py        renovação dos tokens
  admin.py          painel do operador e login
  client_panel.py   painel do cliente
  campaign_form.py  lista, formulário, prévia e CSV de campanhas (compartilhado)
  admin_ui.py       CSS e estrutura das páginas dos dois painéis
  hardening.py      cabeçalhos, limites por IP e erros genéricos
  whatsapp.py       canal de WhatsApp
  agent/            agente de agendamento (Managed Agents): ferramentas, sessões, agenda
agents/, environments/   definição do agente para o `ant apply`
scripts/                 list_media, stats, gen_secret, hash_password, eval_injection
tests/                   testes do fluxo, do isolamento entre clientes, dos painéis e do agente
docs/                    desenhos, revisões e guia do operador
site/                    site de apresentação e demo interativa (HTML/CSS/JS puros)
deploy/                  Caddy e script de setup de VM
assets/                  logotipo (PNG e SVG, claro e escuro)
```

## Testes

```bash
BOT_NO_AUTOSTART=1 pytest -q
node --test site/demo/tests/logic.test.js   # lógica da demo
```

Os testes usam uma Meta simulada: nada aqui chama a API de verdade.

## Deploy

**Fly.io**, uma máquina pequena e um volume para o SQLite:

```bash
cp fly.toml.example fly.toml    # troque o nome do app
fly apps create SEU_APP
fly volumes create bot_data --size 1
grep -E '^(IG_ID|IG_ACCESS_TOKEN|APP_SECRET|VERIFY_TOKEN)=' .env | fly secrets import --stage
fly deploy --ha=false
```

**VM com Docker:** `docker compose up -d --build`, com `DOMAIN` no `.env`. O Caddy cuida do HTTPS. O script `deploy/setup_vm.sh` prepara uma VM Ubuntu. O build do Docker foi usado no Fly, mas o `docker-compose.yml` não foi testado de ponta a ponta.

## Limites da plataforma

- Uma mensagem privada por comentário, em até 7 dias.
- Texto de até 1000 bytes por mensagem.
- Botões (button template) não aparecem na versão web do Instagram, só no celular.
- Comentários em posts de contas privadas não geram webhook.
- Para conectar contas de terceiros, a Meta exige App Review e Business Verification.

## Limites conhecidos do projeto

- O fluxo de vários clientes nunca rodou contra a Meta real. Não sei se a Meta assina o webhook das contas dos clientes com o mesmo `APP_SECRET`; se não assinar, os eventos deles seriam recusados.
- O login do cliente é por link que o operador envia. Não há pedido de link por e-mail.
- Pausar um cliente bloqueia o bot, mas não encerra a sessão dele no painel até ela expirar (14 dias).
- Apagar os dados de um cliente não revoga o token nem desassina o webhook na Meta.
- O teto de envios e o freio ficam em memória e zeram ao reiniciar.
- Quem comenta enquanto o bot está pausado não entra em fila e não recebe nada.
- Botão tocado de novo, comentário repetido e falha na entrega não geram mensagem para a pessoa, só log. Veja [docs/ux-review.md](docs/ux-review.md).
- Falha ao consultar o follow na Meta é tratada como "não segue".
- Uma única máquina e um único SQLite; o backup depende dos snapshots do volume.
- No WhatsApp, só mensagens de texto são lidas, e o agente ainda não avisa o dono nem pausa para atendimento humano.
- A lista de campanhas da conta própria mostra só as criadas no painel, não as do `posts.yaml`.

## Roadmap

1. Rodar `scripts/eval_injection.py` contra o agente real e corrigir o que falhar. Sem isso, o agente não atende ninguém.
2. Agenda real do Google (hoje só em memória).
3. Aviso ao dono e pausa do agente quando alguém pede atendimento humano.
4. Responder o que hoje fica em silêncio no Instagram (botão repetido, campanha encerrada, falha de entrega).
5. Pedir o link de acesso por e-mail e revogar a sessão do cliente ao pausá-lo.
6. Persistir o teto de envios no SQLite.

Nada disso está pronto: a lista é intenção, não promessa de data.

## Contribuindo

Veja o [CONTRIBUTING.md](CONTRIBUTING.md). Falhas de segurança seguem o [SECURITY.md](SECURITY.md).

## Privacidade

Política completa em [PRIVACY.md](PRIVACY.md). Não versione o `data/`, o `.env`, o `posts.yaml` nem o `fly.toml`: todos estão no `.gitignore`.

## Licença

[MIT](LICENSE)

---

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/wordmark-dark.png">
    <img src="assets/wordmark.png" width="320" alt="Gatekeeper">
  </picture>
</p>
