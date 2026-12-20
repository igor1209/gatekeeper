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

> Projeto pessoal, sem vínculo com a Meta. Use dentro das [políticas da Meta](https://developers.facebook.com/docs/messenger-platform/policy/).

## Como funciona

```mermaid
flowchart TD
    A["Comentário 'GUIA' no post"] --> B["Webhook de comentários<br/>valida a assinatura"]
    B --> C{"A palavra-chave<br/>bate com o post?"}
    C -- não --> X["Ignora"]
    C -- sim --> D["Reserva no SQLite<br/>1 por pessoa por post"]
    D --> E["Responde o comentário<br/>+ DM com botão"]
    E --> F["Pessoa toca no botão<br/>webhook de postback"]
    F --> G{"Segue a conta?"}
    G -- não --> H["Pede o follow<br/>'Já estou seguindo' / 'Seguir'"]
    H --> F
    G -- sim --> I["Entrega o material"]
```

Na prática, para um post com a palavra `guia`:

```
Comentário    guia
Resposta      Te mandei na DM ✅
DM            [ ➡️ CLICA AQUI ⬅️ ]
              (não segue)  -> [ ➡️ Já estou seguindo ]  [ ➡️ Seguir @sua_conta ]
              (segue)      -> Tá na mão! Aqui está o material ⬇️
                              Guia: https://example.com/guia
```

Os textos de cada passo são configuráveis por post.

## Recursos

- **Palavra-chave tolerante.** Ignora maiúsculas, minúsculas e acentos.
- **Trava de seguidores.** Checa `is_user_follow_business` antes de liberar. Dá para desligar por post.
- **Sem duplicidade.** Índice único `(post, pessoa)` no SQLite: se o webhook chegar duas vezes, a DM sai uma só.
- **Config por post em YAML.** Palavra-chave, textos, links, mensagem livre.
- **Posts novos sem redeploy.** A regra `"*"` vale para qualquer post publicado depois de uma data de corte. Se a data do post não puder ser lida, o comentário é ignorado.
- **Mensagens longas.** Divide por parágrafo para respeitar o limite de 1000 bytes por texto.
- **Segurança.** Valida `X-Hub-Signature-256` (HMAC-SHA256 com o App Secret), responde 200 rápido e processa em segundo plano. Segredos só em variáveis de ambiente.
- **Logs.** Quem comentou, se enviou e o erro de cada tentativa, na tabela `events`.

## Começando

Você precisa de uma conta profissional do Instagram e de um app Business na Meta.

1. **App na Meta.** Crie um app Business com o caso de uso de Instagram (API setup with Unified login), adicione a conta como testadora e gere o token de usuário de sistema.
2. **Webhook.** Aponte a Callback URL para `https://SEU_DOMINIO/webhook`, use o mesmo `VERIFY_TOKEN` do `.env` e assine os campos `comments` e `messaging_postbacks`.
3. **Permissões.** `instagram_basic`, `instagram_manage_comments` e `instagram_manage_messages`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # preencha token, App Secret e verify token
cp posts.example.yaml posts.yaml  # ajuste posts, palavras e textos
python -m scripts.list_media      # pega os media_id dos seus posts
uvicorn app.main:app --port 8000
```

Para testar localmente, exponha a porta com um túnel HTTPS, por exemplo `cloudflared tunnel --url http://localhost:8000`.

## Configurando um post

Uma entrada por post em `posts.yaml`:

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

Python 3.12 · FastAPI · httpx · SQLite · PyYAML · pytest · Docker

## Estrutura

```
app/
  main.py      servidor FastAPI e fluxo (comentário -> botão -> follow -> entrega)
  webhook.py   assinatura e parser dos eventos
  meta.py      cliente da Graph API (DM, botões, resposta pública, follow)
  matcher.py   normalização e busca da palavra-chave
  posts.py     config por post e divisão de mensagens
  db.py        SQLite: dedupe e log
scripts/list_media.py    lista os posts e seus media_id
tests/                   testes do fluxo e dos parsers
deploy/                  Caddy + script de setup de VM
assets/                  logotipo (PNG e SVG, claro e escuro)
```

## Testes

```bash
pytest
```

## Deploy

**Fly.io**, uma máquina pequena e um volume para o SQLite:

```bash
cp fly.toml.example fly.toml    # troque o nome do app
fly apps create SEU_APP
fly volumes create bot_data --size 1
grep -E '^(IG_ID|IG_ACCESS_TOKEN|APP_SECRET|VERIFY_TOKEN)=' .env | fly secrets import --stage
fly deploy --ha=false
```

**VM com Docker:** `docker compose up -d --build`, com `DOMAIN` no `.env`. O Caddy cuida do HTTPS. O script `deploy/setup_vm.sh` prepara uma VM Ubuntu.

## Limites da plataforma

- Uma mensagem privada por comentário, em até 7 dias.
- Texto de até 1000 bytes por mensagem.
- Botões (button template) não aparecem na versão web do Instagram, só no celular.
- Comentários em posts de contas privadas não geram webhook.

## Privacidade

O banco guarda o @ e o ID de quem comentou, para evitar envio duplicado. Não versione o `data/`, o `.env`, o `posts.yaml` nem o `fly.toml`: todos estão no `.gitignore`.

## Licença

[MIT](LICENSE)

---

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/wordmark-dark.png">
    <img src="assets/wordmark.png" width="320" alt="Gatekeeper">
  </picture>
</p>

## Segurança

- **Webhook:** assinatura `X-Hub-Signature-256` obrigatória, corpo limitado a 256 KB e o app não inicia sem `APP_SECRET`, `VERIFY_TOKEN`, `IG_ID` e `IG_ACCESS_TOKEN`.
- **Graph API:** toda chamada leva `appsecret_proof` (HMAC-SHA256 do token com o App Secret), então um token vazado não funciona sozinho.
- **Abuso:** teto de DMs por hora (`MAX_SENDS_PER_HOUR`), freio automático após 5 falhas seguidas da Meta e interruptor de emergência (`BOT_ENABLED=false`).
- **Links:** só `https` e só domínios listados em `allowed_domains` no `posts.yaml`. Campanhas podem ter `active_until`.
- **Container:** roda sem root, imagem base fixada por digest e dependências instaladas com hash (`--require-hashes`).
- **CI:** pytest, ruff, bandit, pip-audit e gitleaks a cada push.
