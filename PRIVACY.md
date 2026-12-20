# Política de privacidade

Este projeto (Gatekeeper) responde por DM a quem comenta uma palavra-chave em um post de uma conta do Instagram.

**O que é usado:** o ID da pessoa no Instagram e o ID do comentário, apenas para enviar a mensagem pedida e não enviá-la duas vezes.

**O que é guardado:** um identificador irreversível (HMAC) do ID da pessoa, o ID do post, o ID do comentário e o status do envio. O @ e o texto do comentário **não são guardados**, e os logs também não os registram.

**Por quanto tempo:** 90 dias. Depois disso o registro é apagado automaticamente.

**Compartilhamento:** os dados não são vendidos nem compartilhados. As mensagens passam pela API oficial da Meta.

**Mensagens automáticas:** as DMs enviadas por este projeto são automáticas, em resposta ao comentário da própria pessoa.

**Dúvidas ou pedido de exclusão:** fale com o responsável pela conta pelo perfil do Instagram dela.

## Atendimento por WhatsApp (opcional, ainda não em produção)

Quando o canal de WhatsApp com agente estiver ligado:

- **O que é usado:** o número de quem escreve e o texto das mensagens, para responder e marcar horários.
- **Onde fica:** neste servidor guardamos só um identificador irreversível (HMAC) do número e o ID da sessão. O texto da conversa fica **na Anthropic (API Managed Agents), na sessão do contato, até ser apagado**. Sessões sem uso há 7 dias são apagadas automaticamente (`AGENT_SESSION_DAYS`); quem escrever *parar* tem a conversa apagada na hora.
- **Aviso:** a primeira resposta diz que o atendimento é automático e como falar com uma pessoa.
- **Limites:** o serviço de agentes não oferece retenção zero; para uso com clientes de verdade, isso precisa constar em contrato.
- **Compartilhamento:** os textos vão à Anthropic e à Meta (WhatsApp) para o serviço funcionar; não são vendidos.
