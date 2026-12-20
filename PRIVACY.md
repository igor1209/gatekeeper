# Política de privacidade

Este projeto (Gatekeeper) responde por DM a quem comenta uma palavra-chave em um post de uma conta do Instagram.

**O que é usado:** o ID da pessoa no Instagram e o ID do comentário, apenas para enviar a mensagem pedida e não enviá-la duas vezes.

**O que é guardado:** um identificador irreversível (HMAC) do ID da pessoa, o ID do post, o ID do comentário e o status do envio. O @ e o texto do comentário **não são guardados**, e os logs também não os registram.

**Por quanto tempo:** 90 dias. Depois disso o registro é apagado automaticamente.

**Compartilhamento:** os dados não são vendidos nem compartilhados. As mensagens passam pela API oficial da Meta.

**Mensagens automáticas:** as DMs enviadas por este projeto são automáticas, em resposta ao comentário da própria pessoa.

**Dúvidas ou pedido de exclusão:** fale com o responsável pela conta pelo perfil do Instagram dela.

## Quando o serviço atende várias contas (multi-cliente)

- **Quem é quem:** cada cliente (dono de uma conta do Instagram conectada) decide para que usa as mensagens e é o controlador dos dados de quem comenta na conta dele; quem opera o Gatekeeper atua como operador, tratando esses dados só para prestar o serviço. O contrato de tratamento ainda precisa ser escrito.
- **O que fica guardado por cliente:** o token de acesso da conta do cliente, **cifrado**, e as campanhas dele. Do público, continua só o identificador irreversível (HMAC), o ID do post, o ID do comentário e o status.
- **Separação:** o identificador de uma mesma pessoa é diferente em cada cliente, então não dá para cruzar as bases.
- **Apagar:** o operador apaga os dados de um cliente (eventos, campanhas, conta conectada e o cadastro) a pedido dele. O cliente também pode revogar o acesso em Configurações do Instagram.
- **Ainda não existe:** painel do cliente, exportação de dados e a política pública exigida pela Meta para o modo Live.

## Atendimento por WhatsApp (opcional, ainda não em produção)

Quando o canal de WhatsApp com agente estiver ligado:

- **O que é usado:** o número de quem escreve e o texto das mensagens, para responder e marcar horários.
- **Onde fica:** neste servidor guardamos só um identificador irreversível (HMAC) do número e o ID da sessão. O texto da conversa fica **na Anthropic (API Managed Agents), na sessão do contato, até ser apagado**. Sessões sem uso há 7 dias são apagadas automaticamente (`AGENT_SESSION_DAYS`); quem escrever *parar* tem a conversa apagada na hora.
- **Aviso:** a primeira resposta diz que o atendimento é automático e como falar com uma pessoa.
- **Limites:** o serviço de agentes não oferece retenção zero; para uso com clientes de verdade, isso precisa constar em contrato.
- **Compartilhamento:** os textos vão à Anthropic e à Meta (WhatsApp) para o serviço funcionar; não são vendidos.
