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

## Limites conhecidos
- O teto de envios e o freio ficam em memória e zeram ao reiniciar.
- Backup do banco depende dos snapshots do volume do Fly; perder o banco só causa reenvio, não perda de dados de clientes.
