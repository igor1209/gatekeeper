# Contribuindo

Projeto aberto, feito para estudo e portfólio. Contribuições pequenas e focadas são bem-vindas. Não há garantia de prazo para resposta.

## Rodando localmente

```bash
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env            # preencha com valores seus; nunca commite o .env
BOT_NO_AUTOSTART=1 .venv/bin/pytest -q
```

Para ver os painéis sem token da Meta: `APP_ENV=dev .venv/bin/uvicorn app.main:app --port 8000`, depois abra `http://localhost:8000/admin/login`. O login `admin` / `admin` só funciona em `APP_ENV=dev` e a partir da própria máquina.

## Antes de abrir um pull request

O CI roda estes quatro comandos. Rode-os antes:

```bash
BOT_NO_AUTOSTART=1 .venv/bin/pytest -q
ruff check app tests scripts
bandit -q -r app scripts
pip-audit -r requirements.txt
```

- Toda mudança de comportamento leva teste. Mudança de isolamento entre clientes leva teste de que um cliente não alcança os dados do outro.
- Dependência nova precisa de motivo. Se entrar, atualize `requirements.in` e regenere o `requirements.txt` com hashes.
- Mantenha o painel sem JavaScript e sem recursos externos: a política de segurança de conteúdo (CSP) do painel proíbe os dois.

## O que nunca vai para o repositório

`.env`, `data/`, `posts.yaml`, `fly.toml`, tokens, App Secret, IDs reais de conta ou de post, prints com dados de pessoas reais. Veja o `.gitignore` e use os arquivos `*.example`.

## Segurança

Falha de segurança não vira issue pública. Siga o [SECURITY.md](SECURITY.md).

## Conduta

Seja respeitoso. Veja o [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
