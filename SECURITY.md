# Segurança

## Reportar uma vulnerabilidade
Abra um [security advisory privado](https://github.com/igor1209/gatekeeper/security/advisories/new) neste repositório. Não publique detalhes em issues públicas.

## Modelo de ameaças (resumo)
| Ameaça | Defesa |
|---|---|
| Webhook falso | Assinatura `X-Hub-Signature-256` obrigatória; corpo limitado a 256 KB |
| Token de acesso vazado | `appsecret_proof` em toda chamada e "Require app secret" ligado na Meta |
| Segredos no código ou no Git | Só variáveis de ambiente; `.env`, banco e config real fora do Git; gitleaks no CI |
| Abuso de envio / spam | Teto de DMs por hora, freio após falhas seguidas, interruptor `BOT_ENABLED=false` |
| Link malicioso na config | Só `https` e domínios em `allowed_domains` |
| Vazamento de dados pessoais | Banco só com HMAC do ID, sem @ nem texto; retenção de 90 dias; logs sem dados pessoais |
| Comprometimento do container | Roda sem root; imagem base por digest; dependências com hash |
| Cliente tenta manipular o agente de WhatsApp (injeção de prompt) | Agente só com 4 ferramentas fixas, sem ferramentas embutidas nem rede; entrada validada no servidor; confirmação escrita pelo código; links removidos da saída; teto de mensagens e de gasto por contato |
| Agente "confirma" reserva que não existe | A confirmação sai da resposta da agenda, não do modelo; texto do modelo que afirma agendamento sem registro é trocado por aviso |
| Cliente vê ou cancela reserva de outro | Reserva guarda o HMAC do dono; cancelar outra devolve o mesmo erro de "não encontrada" |
| Histórico de conversas retido por terceiros | Sessões apagadas após 7 dias ou com *parar*; número só como HMAC no banco |
| Agente ligado sem agenda real | A aplicação recusa iniciar (`AGENT_DEMO_CALENDAR` só para demonstração) |

## Modelo multi-cliente (etapas 1 e 2)
Vale só quando `TOKEN_ENC_KEY`, `IG_APP_ID` e `PUBLIC_BASE_URL` estão definidos; sem eles só a conta própria é atendida.

| Ameaça | Defesa |
|---|---|
| Token de um cliente vazado do banco | Token cifrado em repouso (AES-GCM) com a chave em `TOKEN_ENC_KEY`, fora do banco; o texto cifrado é preso ao cliente e à conta (`aad`), então copiá-lo para outra linha não decifra |
| Cliente A vê ou afeta o B | Tabelas e consultas levam `tenant_id`; deduplicação, contagens, campanhas, teto de envio e freio são por cliente; o webhook acha o cliente pelo ID da conta e ignora IDs desconhecidos. Coberto por `tests/test_tenancy.py` |
| Cruzar bases de clientes pelo mesmo usuário | O hash do ID da pessoa usa chave derivada por cliente; o da conta própria continua igual ao antigo |
| Link de conexão roubado ou reaproveitado | Link assinado, válido por 24 horas, uso único; o `state` do OAuth vale 10 minutos; o link não vai para log |
| Conta do Instagram ligada a dois clientes | `ig_id` é único; a segunda tentativa é recusada sem dizer de quem é |
| Ação indevida no painel do operador | Sessão do operador, checagem de origem em todo POST, cabeçalhos de segurança, confirmação digitando o nome para apagar; o cliente "own" não pode ser apagado nem pausado por ali |
| Cliente pausado, conta a reconectar ou chave ausente | Nada é enviado |

## Limites conhecidos
- Os dados do cliente apagados pelo operador saem do banco deste servidor; o que já foi enviado à Meta ou aos backups do volume não é tocado.
- Ainda não há login de cliente nem painel por cliente (etapa 4): só o operador acessa o painel.
- Em modo multi-cliente o @ e o texto do comentário ainda não são guardados; a retenção continua a do `RETENTION_DAYS`.
- O teto de envios e o freio ficam em memória e zeram ao reiniciar.
- Backup do banco depende dos snapshots do volume do Fly; perder o banco só causa reenvio, não perda de dados de clientes.
- O agente de WhatsApp ainda não rodou contra a API real: `scripts/eval_injection.py` precisa ser executado e passar antes de atender clientes.
- A agenda real (Google) não existe ainda; hoje só há a agenda em memória, usada em testes e demonstração.

## Proteção das rotas

Vale para todas as rotas do servidor (`app/hardening.py`):

- **Sem documentação aberta:** `/docs`, `/redoc` e `/openapi.json` não existem. Quem varre o servidor não vê a lista de rotas.
- **Cabeçalhos em toda resposta:** HSTS, `nosniff`, proibição de abrir dentro de outro site (`X-Frame-Options` e `frame-ancestors`), `Referrer-Policy`, `Permissions-Policy`, isolamento de origem (COOP e CORP), `Cache-Control: no-store` e `X-Robots-Tag: noindex`. As páginas do painel e da conexão mantêm a política própria, mais restrita.
- **Erros genéricos:** 400, 403, 404, 405, 413 e 500 devolvem só uma frase fixa. Nada de nome de campo, valor recebido, rota ou texto de exceção. A validação padrão do framework (422) vira 400.
- **Servidor sem nome nem versão:** o uvicorn sobe com `--no-server-header`.
- **Limite por IP:** `/admin` e `/connect` aceitam 60 pedidos por minuto por IP. Um IP que gera mais de 20 respostas 404 ou 405 em um minuto fica bloqueado por 10 minutos, o que barra varredura de rotas. `/health`, `/robots.txt` e os webhooks da Meta nunca são limitados: quem protege os webhooks é a assinatura.
- **Hosts aceitos (opcional):** com `ALLOWED_HOSTS` definido, pedidos com outro `Host` recebem 404.
- **Robôs:** `/robots.txt` proíbe indexação.
- **Dados do cliente só atrás de login:** nenhuma rota pública devolve @, texto de comentário, token ou ID de cliente. O painel exige sessão assinada, origem confirmada e cookie `HttpOnly`, `SameSite=Strict` e `Secure`.

Limites: os contadores ficam em memória e valem por máquina. Com mais de uma máquina, o limite passa a ser por máquina. O IP vem do cabeçalho `fly-client-ip`, que só o proxy do Fly define.

## Campanhas de cliente

O operador cria campanhas em `/admin/clientes/<id>`. Todo texto passa por validação antes de gravar (`check_texts` e `check_urls` em `app/posts.py`): só os marcadores `{account}` e `{links}`, limites de tamanho da Meta (1000 bytes por mensagem, 20 caracteres por botão), @ da conta no formato do Instagram, datas ISO com fuso e links só em `https`. O formulário recusa `{` e `}` na mensagem. Cada cliente tem no máximo 50 campanhas.
