# Guia do operador

Painel: `/admin` (entre com o usuário e a senha do operador).

## Criar um cliente
1. Em **Clientes**, digite o nome e toque em **Criar cliente**.
2. O cliente aparece na lista como "Sem conta conectada".

## Gerar o link de conexão
1. No cartão do cliente, toque em **Gerar link de conexão**.
2. Copie o endereço e envie ao cliente. O link vale 24 horas e só funciona uma vez; gere outro se vencer.
3. Se aparecer "Conexão ainda desligada", faltam no servidor `PUBLIC_BASE_URL`, `IG_APP_ID` ou `TOKEN_ENC_KEY`.

O cliente abre o link, entra no Instagram pela tela da própria Meta, autoriza e vê a confirmação de conectado. Ele não vê token nem configura a Meta. A conta precisa ser profissional (comercial ou criadora).

## Acompanhar
Cada cartão mostra: Conectado, Precisa reconectar (token vencido: gere um link novo) ou Sem conta conectada, mais as contagens de comentários, DMs, entregues e erros.

## Pausar e reativar
**Pausar** faz o servidor parar de responder àquele cliente; **Reativar** volta ao normal. Não afeta os outros.

## Apagar dados de um cliente
1. Abra **Apagar dados** no cartão.
2. Digite o nome do cliente exatamente como está e toque em **Apagar tudo deste cliente**.
3. Some tudo dele: eventos, campanhas, conta conectada e cadastro. Não dá para desfazer.

A conta própria (@igorswrv) não aparece nessa lista e não pode ser apagada por aqui.

## Ainda não existe
Painel de login para o cliente, criação de campanha pelo cliente (hoje as campanhas ficam no banco, sem tela) e aviso por e-mail.

## Campanhas de um cliente

1. No painel, abra o cliente e toque em **Campanhas**.
2. Escolha o post. Com o Instagram do cliente conectado, a lista mostra os últimos 12 posts. Se a Meta não responder, cole o número do post.
3. Preencha a palavra-chave, a mensagem entregue e, se quiser, os links (um por linha, no formato `Título: https://…`).
4. Deixe marcada a trava de seguidores para entregar só a quem segue a conta. Ela exige a conta conectada.
5. Salve. A campanha vale na hora para esse cliente e para nenhum outro.

Para encerrar uma campanha, apague-a na mesma tela.
