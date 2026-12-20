# Contratos das etapas 1 e 2 (tenancy e conexão do Instagram)

Documento de trabalho dos 4 agentes. Cada um é dono de arquivos próprios e programa **contra estes contratos**, mesmo que o módulo do outro ainda não exista. Mudança de contrato: avisar no relatório final, nunca editar arquivo alheio.

Contexto: `docs/multitenant-panel-design.md`. Meta: vários clientes conectam o próprio Instagram por um link, sem mexer no painel da Meta. O cliente "own" (@igorswrv) continua funcionando exatamente como hoje.

## Regras gerais

- Nada de commit, push, deploy, chamada real à Meta ou à Anthropic. Testes usam `:memory:` ou `tmp_path` e `httpx.MockTransport`.
- Nunca ler nem imprimir `.env`, `data/`, `posts.yaml`, `fly.toml`. Nunca pôr segredo em código, teste, log ou relatório.
- Dado pessoal fora de log: usar `db.tag(...)`. Token, `code`, `state` e hash nunca aparecem em log nem em mensagem de erro.
- O cliente de teste "own" mantém o comportamento atual. Os 89 testes existentes continuam passando sem mudar de sentido.
- Português do Brasil em textos de usuário, comentários e docs. Estilo do código: ruff do projeto, linhas curtas, sem abstração à toa.

## Constantes e configuração (dono: agente 1, `app/config.py`)

`DEFAULT_TENANT = "own"` (em `app/db.py`). Novos campos de `Settings`, todos com valor padrão vazio:

| Campo | Variável | Uso |
|---|---|---|
| `token_enc_key` | `TOKEN_ENC_KEY` | 32 bytes em base64; cifra os tokens dos clientes |
| `ig_app_id` | `IG_APP_ID` | `client_id` do login da Meta |
| `ig_app_secret` | `IG_APP_SECRET` | padrão: `app_secret` |
| `public_base_url` | `PUBLIC_BASE_URL` | ex.: `https://exemplo.fly.dev`, sem barra final |

`Settings.connect_enabled` = `token_enc_key`, `ig_app_id` e `public_base_url` preenchidos. Sem isso as rotas `/connect/*` não existem e clientes que não sejam "own" não são atendidos.

## Banco (dono: agente 1, `app/db.py`)

Tabelas novas: `tenants`, `ig_accounts`, `campaigns`, `connect_nonces`. A tabela `events` ganha `tenant_id TEXT NOT NULL DEFAULT 'own'`; o índice único passa a `(tenant_id, media_id, user_id)`. A migração é idempotente e preserva as linhas existentes como tenant `own`.

```python
@dataclass(frozen=True)
class Tenant:  id: str; name: str; status: str; created_at: str      # status: active | paused
@dataclass(frozen=True)
class Account: tenant_id: str; ig_id: str; username: str; token_enc: str; expires_at: str; status: str; updated_at: str
# Account.status: ok | reconnect

class Database:
    # eventos: os parâmetros atuais não mudam; todos ganham tenant_id no FIM, padrão DEFAULT_TENANT
    claim(comment_id, media_id, user_id, tenant_id="own") -> bool
    mark(comment_id, status, error=None); status_of(comment_id)         # comment_id é global
    set_stage(comment_id, stage); lookup(media_id, user_id, tenant_id="own")
    tag(user_id, tenant_id="own") -> str
    stats(tenant_id: str | None = None)        # None = todos os clientes somados por post
    # clientes
    create_tenant(name: str) -> str            # id "t_" + 8 hex
    get_tenant(tenant_id) -> Tenant | None
    list_tenants() -> list[Tenant]
    set_tenant_status(tenant_id, status) -> None
    delete_tenant_data(tenant_id) -> None      # apaga eventos, campanhas, conta e o cliente; recusa "own"
    # contas do Instagram
    upsert_account(tenant_id, ig_id, username, token_enc, expires_at, status="ok") -> None
    get_account(tenant_id) -> Account | None
    get_account_by_ig(ig_id) -> Account | None
    set_account_status(tenant_id, status) -> None
    update_token(tenant_id, token_enc, expires_at) -> None
    accounts_to_refresh(before_iso: str) -> list[Account]   # status ok e expires_at <= before_iso
    # links de conexão (uso único)
    consume_connect_nonce(nonce: str, tenant_id: str) -> bool   # True só na primeira vez
    # campanhas
    save_campaign(tenant_id, media_id, config: dict) -> None
    campaigns(tenant_id) -> dict[str, PostConfig]
    delete_campaign(tenant_id, media_id) -> None
```

**Hash de ID por cliente:** `chave(tenant) = chave_mestra` se o cliente for `own` (preserva os hashes já gravados em produção), senão `HMAC(chave_mestra, b"tenant:" + id)`. O mesmo usuário em dois clientes gera hashes diferentes.

`ig_id` é único em `ig_accounts`: uma conta do Instagram não pode estar em dois clientes.

## Webhook e roteamento (dono: agente 1, `app/webhook.py`, `app/tenancy.py`, `app/main.py`)

- `Comment` e `Postback` ganham `ig_id: str = ""` no fim, preenchido com `entry[].id` do payload.
- `app/tenancy.py`:

```python
@dataclass
class TenantCtx:
    tenant_id: str; ig_id: str; meta: object; posts: dict[str, PostConfig]; paused: bool = False

class Registry:
    def __init__(self, st): ...
    def for_ig_id(self, ig_id: str) -> TenantCtx | None
    def invalidate(self, tenant_id: str) -> None
```
  `for_ig_id` devolve o contexto "own" (usa `st.meta` e `st.posts`) quando `ig_id` é vazio ou igual a `settings.ig_id`. Para os outros: busca a conta no banco, decifra o token com `vault.decrypt`, monta `MetaClient(settings, ig_id=..., token=...)` e carrega as campanhas do banco. Conta em `reconnect`, cliente pausado, ou `token_enc_key` ausente: `None` (não atende). `ig_id` desconhecido: `None`, com log do tipo `ig_id desconhecido` sem o valor.
- `handle_comment(comment, st, ctx=None)` e `handle_postback(pb, st, ctx=None)`: sem `ctx`, usam o cliente "own" (os testes atuais não mudam). O receptor do webhook resolve `ctx` por `ig_id` e ignora o evento quando for `None`.
- `State.can_send(tenant_id="own")` e `State.record(ok, tenant_id="own")`: teto por hora, freio e falhas são **por cliente**. O interruptor global `BOT_ENABLED` continua valendo para todos; cliente pausado não envia.
- O agente 1 **não liga** as rotas de conexão nem a thread de renovação em `create_app`: a integração final é feita pelo coordenador.

## Cofre (dono: agente 3, `app/vault.py`)

```python
class VaultError(Exception): ...
def load_key(b64: str) -> bytes                         # exatamente 32 bytes, senão VaultError
def encrypt(key: bytes, plaintext: str, aad: str) -> str   # AES-GCM, nonce aleatório; "v1.<nonce b64url>.<texto cifrado b64url>"
def decrypt(key: bytes, blob: str, aad: str) -> str        # VaultError se adulterado, aad errado ou formato ruim
def aad_for(tenant_id: str, ig_id: str) -> str          # f"tenant:{tenant_id}:ig:{ig_id}"
```
O token cifrado é preso ao cliente e à conta pelo `aad`: copiar o blob de um cliente para outro falha na decifragem. Dependência nova `cryptography` entra em `requirements.in` e `requirements.txt` (com hashes), só pelo agente 3.

## Links e estado do OAuth (dono: agente 3, `app/links.py`)

```python
def derive_key(secret: str, purpose: str) -> bytes       # HMAC-SHA256(secret, purpose)
def make_connect_token(key: bytes, tenant_id: str, ttl_s: int = 86400) -> str
def read_connect_token(key: bytes, token: str) -> tuple[str, str] | None     # (tenant_id, nonce)
def make_oauth_state(key: bytes, tenant_id: str, nonce: str, ttl_s: int = 600) -> str
def read_oauth_state(key: bytes, state: str) -> tuple[str, str] | None       # (tenant_id, nonce)
```
Tokens assinados, com validade, nonce aleatório e comparação em tempo constante; nada de pickle nem JSON sem assinatura. Chaves: `derive_key(settings.app_secret, "connect-link")` e `derive_key(settings.app_secret, "oauth-state")`. O uso único é aplicado em `db.consume_connect_nonce`.

## Meta e OAuth (dono: agente 2, `app/meta.py`, `app/connect.py`, `app/refresh.py`)

`MetaClient(settings, ig_id=None, token=None)`: sem argumentos extras se comporta como hoje; com eles usa a conta do cliente (inclusive o `appsecret_proof` calculado com o token dele).

Funções novas em `app/meta.py`, todas aceitando `client: httpx.Client | None = None` para teste e levantando `MetaError` sem vazar token, `code` nem URL:

```python
@dataclass(frozen=True) class Profile: user_id: str; username: str; account_type: str
@dataclass(frozen=True) class Token: access_token: str; expires_in: int; user_id: str = ""
def authorize_url(settings, state: str) -> str
def exchange_code(settings, code: str, client=None) -> Token          # token curto
def long_lived(settings, short_token: str, client=None) -> Token      # 60 dias
def refresh_token(settings, token: str, client=None) -> Token
def profile(settings, token: str, client=None) -> Profile
def subscribe_webhooks(settings, ig_id: str, token: str, fields=("comments", "messages"), client=None) -> None
```

`app/connect.py`: `add_connect_routes(app, st)`, só registra se `settings.connect_enabled`.
- `GET /connect/start?t=<token>`: valida o link, cria o `state` e redireciona (302) para a tela de login da Meta. Link inválido ou vencido: página clara, sem detalhes técnicos.
- `GET /connect/callback?code=&state=`: valida o `state`, consome o nonce (uso único), troca o código, pega o token longo, lê o perfil, exige conta profissional (senão explica como converter), assina o webhook, cifra e grava o token, mostra "Conectado". Se aquele `ig_id` já pertence a outro cliente: recusa sem revelar de quem.
- Páginas em HTML simples, mesmo visual escuro do `/admin`, cabeçalhos de segurança como em `app/admin.py`, nenhum token na tela nem na URL.

`app/refresh.py`:
```python
def refresh_due(st, now: datetime | None = None) -> dict    # {"refreshed": n, "failed": n}
def start_refresh_thread(st) -> None                        # roda refresh_due a cada 6 horas; daemon
```
Renova contas `ok` que vencem em até 10 dias e têm pelo menos 24 horas. Erro de token inválido (código 190 ou equivalente): marca `reconnect`. Erro de rede: tenta de novo na próxima volta, sem mudar o estado.

**Verificar na documentação oficial antes de codar** (e escrever em comentário `# fonte: <url>` ou `# NÃO VERIFICADO`): URLs de autorização, troca de código, token longo, renovação, perfil e `subscribed_apps`; nomes dos escopos e dos campos assinados; formato do `entry[].id` no webhook; se o login usa `IG_APP_ID` e segredo próprios do Instagram ou os do app da Meta.

## Operador (dono: agente 4, `app/admin.py`, `tests/test_tenancy.py`, docs)

Painel `/admin` ganha: lista de clientes com estado da conexão (`ok`, `reconnect`, sem conta), contagens por cliente (`db.stats(tenant_id)`), botão **Novo cliente**, botão **Gerar link de conexão** (mostra a URL `PUBLIC_BASE_URL/connect/start?t=...`, válida por 24 horas), **Pausar/Reativar** e **Apagar dados** (com confirmação por texto digitado). Toda ação é POST com a checagem de origem já existente. O link nunca é gravado em log.

## Dono por arquivo

| Agente | Arquivos |
|---|---|
| 1 Tenancy e núcleo | `app/db.py`, `app/config.py`, `app/webhook.py`, `app/tenancy.py`, `app/main.py`, `tests/test_bot.py`, `tests/test_agent.py`, `tests/test_db_tenancy.py` |
| 2 Meta e OAuth | `app/meta.py`, `app/connect.py`, `app/refresh.py`, `tests/test_meta_oauth.py`, `tests/test_connect.py`, `tests/test_refresh.py` |
| 3 Segurança e cofre | `app/vault.py`, `app/links.py`, `requirements.in`, `requirements.txt`, `scripts/gen_secret.py`, `tests/test_vault.py`, `tests/test_links.py`, `docs/security-review-tenancy.md` |
| 4 QA e operador | `app/admin.py`, `tests/test_admin.py`, `tests/test_tenancy.py`, `SECURITY.md`, `PRIVACY.md`, `docs/operator-guide.md` |
