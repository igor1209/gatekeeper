# Revisão de segurança: etapas 1 e 2 (multi-cliente e conexão do Instagram)

Revisão estática, sem editar código alheio. Feita sobre o estado da árvore em 20/12/2026.
Ferramentas: `bandit -r app scripts` (sem achados), `ruff check app tests scripts` (limpo), suíte completa (206 testes passando).
Peças próprias (cofre e links): `app/vault.py`, `app/links.py`, com testes em `tests/test_vault.py` e `tests/test_links.py`.

## Alta

### A1. Conexão forçada da conta de outra pessoa (login CSRF do OAuth)
- Arquivo: `app/connect.py`, linhas 58-65 (`start`) e 67-106 (`callback`). Dono: agente 2.
- Problema: o `state` é assinado, mas não está preso ao navegador que abriu o link. Nada é gravado em cookie no `start`.
- Ataque: o atacante é um cliente legítimo (ou tem um link). Abre o próprio `/connect/start`, copia a URL da Meta com o `state` dele e manda para a vítima ("entre aqui para liberar"). A vítima entra com o Instagram dela, o `callback` valida o `state` do atacante e grava o token da vítima no cliente do atacante. O atacante passa a montar campanhas e disparar DMs pela conta da vítima.
- Correção: no `start`, gerar um valor aleatório, gravar em cookie `HttpOnly; Secure; SameSite=Lax; Path=/connect` e embutir seu hash no `state` (ou usar o próprio nonce com HMAC). No `callback`, exigir que o cookie bata com o `state` (comparar com `hmac.compare_digest`) e apagá-lo. O `state` precisa de campo extra: `app/links.py` aceita só tenant e nonce; se preferir, o `start` usa `nonce_do_state = nonce_do_link + "-" + cookie_curto` (ids aceitam `[A-Za-z0-9_-]`, até 64 caracteres) sem mudar `links.py`.

## Média

### M1. Eventos do cliente "own" descartados com connect ligado
- Arquivo: `app/tenancy.py:171-182`. Dono: agente 1.
- Problema: com `connect_enabled`, só o `ig_id` exato de `settings.ig_id` é "own". O próprio comentário do código admite que o `entry[].id` da Meta pode ser outro ID da mesma conta (comportamento observado até hoje, que por isso aceitava qualquer valor). Ao ligar `TOKEN_ENC_KEY`, `IG_APP_ID` e `PUBLIC_BASE_URL` em produção, os comentários da conta própria podem passar a cair em `ig_id desconhecido` e o bot parar sem erro visível.
- Correção: antes de ligar em produção, conferir nos logs o `entry[].id` real contra `IG_ID`; se divergir, aceitar também um `IG_WEBHOOK_ID` configurável, em vez de cair no "desconhecido".

### M2. Corpo sem limite real quando não há `Content-Length`
- Arquivos: `app/admin.py:142-152` (login, sem sessão) e `app/admin.py:181-187` (`form_of`); `app/webhook.py:339-350` (`read_signed_json`, preexistente). Donos: agente 4 (admin) e agente 1 (webhook).
- Problema: o limite olha o cabeçalho `Content-Length`, mas `await request.body()` lê tudo antes da checagem do tamanho real. Um pedido com `Transfer-Encoding: chunked` passa pelo cabeçalho e é carregado inteiro na memória. No login e no webhook isso vale sem autenticação (a assinatura do webhook só é conferida depois da leitura).
- Correção: ler com `async for chunk in request.stream()` somando o tamanho e abortando acima do teto (4 KB no admin, 256 KB no webhook). Ver também M3.

### M3. `int(content-length)` estoura em valor não numérico
- Arquivo: `app/admin.py:142` e `:182`. Dono: agente 4.
- Problema: `Content-Length: abc` dá `ValueError` e erro 500 (o login não tem sessão). Sem vazamento, só ruído e traceback no log.
- Correção: o mesmo `try/except ValueError` que `read_signed_json` já usa.

### M4. Colisão no `ig_id` vira erro 500 depois de queimar o link
- Arquivo: `app/connect.py:86-101`. Dono: agente 2 (a exceção vem de `db.upsert_account`, agente 1).
- Problema: a checagem `get_account_by_ig` e o `upsert_account` não são atômicos. Duas conexões simultâneas do mesmo `ig_id` por clientes diferentes fazem o segundo `upsert` levantar `sqlite3.IntegrityError`, que o `callback` não captura. O nonce já foi consumido, então o cliente fica com um 500 e um link morto. A trava de unicidade do banco impede a tomada de conta (bom), só falta tratar o erro.
- Correção: capturar `sqlite3.IntegrityError` e responder `_fail("Esta conta do Instagram já está conectada em outro lugar.")`.

## Baixa

### B1. O nonce é consumido antes de a Meta responder
- Arquivo: `app/connect.py:75-83`. Dono: agente 2.
- Problema: se a troca do código falhar por rede, o link fica "já usado" e o operador precisa gerar outro. Também permite queimar um link: quem tem o `state` (visível na URL da Meta durante 10 minutos) chama o `callback` com um `code` falso. O `start` também não avisa que o link já foi usado e deixa a pessoa passar pelo login da Meta à toa.
- Correção: marcar o nonce como usado só depois de `upsert_account` (a corrida é resolvida pela chave primária), e consultar o estado do nonce no `start` sem consumir.

### B2. `delete_tenant_data` não desassina o webhook nem revoga o token na Meta
- Arquivo: `app/db.py:295-304`. Dono: agente 1 (a chamada de rede caberia ao agente 2/operador).
- Problema: "Apagar dados" remove o banco, mas a assinatura do app na conta do Instagram continua. A Meta segue enviando eventos (descartados como `ig_id desconhecido`). Para a LGPD, convém documentar que a revogação final é do titular em Instagram > Configurações > Apps e sites.
- Correção: documentar no guia do operador; opcionalmente chamar `DELETE /{ig-id}/subscribed_apps` antes de apagar.

### B3. Campanhas por cliente sem validação completa de texto e link (relevante na etapa do painel)
- Arquivos: `app/tenancy.py:124-138` e `app/posts.py:83-90`, `:46-47`. Dono: agente 1 (tenancy), posts é código preexistente.
- Problema: `check_urls` só olha `final_message`, `dm_text`, `links_text` e os botões de `links`. Campos como `gate_text`, `follow_text`, `links_more_text` aceitam `http://` e domínios quaisquer. `post.fmt` usa `str.format` com texto do cliente: `{x}` ou `{0}` levanta exceção no envio (em `handle_postback` só `MetaError` é capturado). Hoje as campanhas só entram pelo código, então não é explorável; vira risco quando o formulário do cliente existir.
- Correção: no painel, validar todos os campos de texto por `https` e por lista de domínios do cliente, e trocar `fmt` por substituição simples de `{account}` (`text.replace("{account}", self.account)`).

### B4. Chaves de sessão e de links derivadas todas do `APP_SECRET`
- Arquivos: `app/admin.py:124`, `app/connect.py:50-51`, `app/config.py` (`pii_key` cai em `app_secret`). Donos: agentes 4, 2 e 1.
- Problema: um único segredo (que também fica no painel da Meta e com quem administra o app) assina a sessão do operador, os links e o `state`. Quem o obtém forja sessão do operador. As derivações têm rótulos distintos, então um token de um uso não vale em outro (testado).
- Correção: quando houver chance, um `SESSION_SECRET` próprio; por ora, tratar `APP_SECRET` como segredo de operador e rodar o rodízio dele quando alguém sair da equipe.

### B5. Perda de chave de cifragem não tem aviso nem rotação
- Arquivos: `app/vault.py`, `app/tenancy.py:191-196`. Dono: agente 3 (vault) e agente 1.
- Problema: trocar `TOKEN_ENC_KEY` torna todos os tokens ilegíveis; o `Registry` só registra `token do cliente ... ilegível` e deixa de atender, sem marcar `reconnect`. O formato `v1` permite versionar, mas não há suporte a duas chaves. Não é falha de confidencialidade.
- Correção: se vier a ser preciso rodar a chave, aceitar uma lista de chaves em `decrypt` e regravar com a nova; guardar a chave fora do volume do banco (segredo do Fly, não arquivo em `data/`).

### B6. Clientes HTTP novos sem fechar a cada chamada do OAuth
- Arquivo: `app/meta.py:184`, `:193`, `:201`, `:208`, `:222`. Dono: agente 2.
- Problema: `client or httpx.Client(timeout=15)` cria um cliente por chamada e não fecha. Vaza sockets em volume alto; sem relação com segredos. `follow_redirects` está desligado (bom).
- Correção: `with httpx.Client(...) as http:` quando o cliente não for injetado.

## O que está bem (conferido)

- Token do cliente só cifrado no banco: o `callback` grava `vault.encrypt` com `aad` `tenant:<id>:ig:<ig_id>`; `Registry` e `refresh` decifram com o mesmo `aad`. Copiar o blob de outro cliente falha (testado em `tests/test_vault.py`).
- Nenhum log, página ou exceção do fluxo OAuth imprime `code`, `state`, token ou URL: `_oauth_json` só leva status e código; `httpx` está em `WARNING`; o `uvicorn` roda com `--no-access-log` no Dockerfile (a URL do `callback` leva `code` e `state`; se alguém tirar a flag, vira vazamento).
- Sem open redirect: o destino do `/connect/start` é a constante `AUTH_URL` e o `redirect_uri` vem de `PUBLIC_BASE_URL`, não do pedido.
- `state` e link: HMAC-SHA256, validade, nonce aleatório, `compare_digest`, chaves por propósito; link e `state` trocados entre si são recusados. Uso único em `db.consume_connect_nonce` (chave primária).
- Isolamento: `claim`, `lookup` e `stats` filtram por `tenant_id`; hash por cliente com chave derivada (`own` mantém a mestra); cache de data de post por `(tenant, media)`; teto, freio e falhas por cliente; `BOT_ENABLED` global vale para todos.
- Tomada de conta pelo `ig_id`: o `ig_id` vem do perfil devolvido pela Meta com o token do próprio usuário, não de campo do cliente, e `ig_accounts.ig_id` é único.
- Rotas do operador: toda ação passa por `gate()` (sessão + origem); `tenant_of` recusa `own`; "Apagar dados" exige o nome digitado; o link de conexão não vai para log e sai com `no-store`.
- Existência de cliente: `/connect/start` responde igual para link inválido, vencido, pausado ou cliente apagado.

## Não verificado

- Se o `entry[].id` do webhook com o Instagram Login é igual ao `user_id` do `/me` (o próprio `app/meta.py` marca como NÃO VERIFICADO), e com qual segredo a Meta assina esse webhook (`APP_SECRET` ou o segredo do app do Instagram, que podem ser distintos): se diferirem, o `read_signed_json` recusaria os eventos dos clientes.
- Cabeçalhos de produção do Fly (HSTS, redirecionamento para HTTPS): `fly.toml` não foi lido.
- Comportamento real da Meta (nenhuma chamada de rede foi feita), inclusive a grafia de `account_type`.
- Rodízio do `PII_HASH_KEY` e impacto no dedupe.

## Estado depois da integração (20/12/2026)

Corrigidos pelo coordenador, com teste:

- **A1 (alta):** `/connect/start` grava um cookie `HttpOnly`, `SameSite=Lax` e `Secure` (quando `PUBLIC_BASE_URL` é https) e o `state` carrega a marca desse cookie; o callback recusa outro navegador. Testes: `test_oauth_state_is_bound_to_the_browser` e os de `tests/test_connect.py`.
- **M2:** `read_capped` lê o corpo com teto também em pedidos chunked (webhook, login e formulários do operador).
- **M3:** `Content-Length` inválido no login do operador agora dá 413, não 500.
- **M4:** `sqlite3.IntegrityError` ao gravar a conta vira a página "já conectada em outro lugar".
- **B1:** o nonce do link só é consumido depois que a Meta respondeu e as checagens passaram, então falha de rede não queima o link.

Em aberto:

- **M1:** confirmar o `entry[].id` real do webhook antes de ligar `TOKEN_ENC_KEY`, `IG_APP_ID` e `PUBLIC_BASE_URL` em produção; sem isso, com a conexão ligada, comentários do cliente "own" podem ser descartados.
- **B2:** apagar dados de um cliente não desassina o webhook nem revoga o token na Meta.
- **B3:** `check_urls` não cobre todos os textos de campanha, e `str.format` com texto do cliente pode lançar exceção. Tratar antes do formulário de campanhas do cliente.
- **B4:** `APP_SECRET` assina sessão do operador, links e `state`, e é o padrão do `pii_key`. Separar chaves antes de abrir para clientes.
- **B5:** trocar `TOKEN_ENC_KEY` deixa os tokens ilegíveis; não há rotação de chave.
- **B6:** um `httpx.Client` por chamada em `app/meta.py`.
- Não verificado: com qual segredo a Meta assina o webhook do Instagram Login (se não for `APP_SECRET`, os eventos dos clientes seriam recusados) e se `entry[].id` é igual ao `user_id` do perfil.
