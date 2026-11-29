# Gatekeeper

Bot que transforma comentários do Instagram em DMs. A pessoa comenta uma palavra-chave num post, o bot responde o comentário e libera o material na DM, **só para quem segue a conta**.

Usa a API oficial da Meta (webhooks + Graph API). Sem scraping e sem login por senha.

> Projeto pessoal, sem vínculo com a Meta. Use dentro das [políticas da Meta](https://developers.facebook.com/docs/messenger-platform/policy/).

## Como funciona

```
comentário "SKILLS" no post
        |
        v
  webhook (comments) --> valida assinatura --> acha o post na config
        |
        v
  palavra-chave bate? --> reserva no SQLite (1 por pessoa por post)
        |
        v
  DM com botão  +  resposta pública no comentário
        |
   pessoa toca no botão (webhook messaging_postbacks)
        |
        v
  segue a conta?  --não--> pede o follow (botões "Já estou seguindo" / "Seguir")
        |sim
        v
  entrega o material (texto, dividido se passar de 1000 bytes)
```

## Recursos

- **Palavra-chave tolerante:** ignora maiúsculas, minúsculas e acentos.
- **Trava de seguidores:** checa `is_user_follow_business` antes de liberar. Pode ser desligada por post.
- **Sem duplicidade:** índice único `(post, pessoa)` no SQLite. Entregas repetidas do webhook não geram DM repetida.
- **Config por post** em YAML: palavra-chave, textos, links, mensagem livre.
- **Posts novos sem redeploy:** regra `"*"` com data de corte. Se a data do post não puder ser lida, o comentário é ignorado.
- **Mensagens longas:** divide por parágrafo para respeitar o limite de 1000 bytes por texto.
- **Segurança:** valida `X-Hub-Signature-256` (HMAC-SHA256 com o App Secret), responde 200 rápido e processa em segundo plano. Segredos só em variáveis de ambiente.
- **Logs:** quem comentou, se enviou e o erro de cada tentativa, na tabela `events`.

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
```

## Configuração

1. **App na Meta:** crie um app Business com o caso de uso de Instagram (API setup with Unified login), adicione a conta como testadora e gere o token de usuário de sistema.
2. **Webhook:** aponte a Callback URL para `https://SEU_DOMINIO/webhook`, use o mesmo `VERIFY_TOKEN` do `.env` e assine os campos `comments` e `messaging_postbacks`.
3. **Permissões:** `instagram_basic`, `instagram_manage_comments` e `instagram_manage_messages`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # preencha token, App Secret e verify token
cp posts.example.yaml posts.yaml  # ajuste posts, palavras e textos
python -m scripts.list_media    # pega os media_id dos seus posts
```

## Rodar

```bash
uvicorn app.main:app --port 8000
```

Para testar localmente, exponha a porta com um túnel HTTPS (por exemplo `cloudflared tunnel --url http://localhost:8000`).

## Testes

```bash
pytest
```

## Deploy

**Fly.io** (uma máquina pequena e um volume para o SQLite):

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

O banco guarda o @ e o ID de quem comentou, para evitar envio duplicado. Não versione o `data/`, o `.env`, o `posts.yaml` nem o `fly.toml`, todos no `.gitignore`.

## Licença

MIT
