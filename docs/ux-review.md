# Revisão de experiência e de produto

Escrita em 20/12/2026 a partir da leitura do código (`app/main.py`, `app/posts.py`, `app/whatsapp.py`, `app/agent/`). Nada aqui foi testado em conta real do Instagram ou do WhatsApp. Os textos novos são **proposta**: nenhum arquivo de código foi alterado.

## 1. Fluxo visto pela pessoa que comenta

| Situação | O que acontece hoje (confirmado no código) | Problema |
|---|---|---|
| Comenta a palavra-chave pela primeira vez | Reserva no banco, DM com botão, depois resposta pública | Caminho feliz. Se a DM falhar, a resposta pública **não** sai e a pessoa não vê nada |
| Comenta de novo no mesmo post | `db.claim` devolve falso, só entra no log | Silêncio total. Quem não achou a DM comenta de novo e continua sem resposta |
| Já recebeu e toca no botão de novo | `stage == "delivered"`, só entra no log | O botão "não faz nada". Quem perdeu a mensagem dos links não tem como pedir de novo |
| Não segue a conta | Mensagem com "Já estou seguindo" e "Seguir" | Funciona. O texto padrão diz "Ainda não vi o follow" mesmo quando a checagem falhou por erro da Meta (`follows_business` com erro vira `False`) |
| Conta privada | Meta não manda webhook de comentário (README, limites) | Silêncio. A pessoa não sabe por quê |
| DM cai em Solicitações de mensagem | A resposta pública diz só "Te mandei na DM" | Pode parecer que o bot não funcionou. Não verifiquei em conta real quando isso acontece, mas o texto não prepara a pessoa |
| Post expirado (`active_until`) ou palavra-chave de campanha encerrada | Comentário ignorado | Silêncio. Para quem chegou tarde, parece defeito |
| Bot pausado (`BOT_ENABLED=false`, teto por hora, freio de 15 min) | Evento descartado ou envio bloqueado, só log | Silêncio, e **sem fila**: quem comentou durante a pausa nunca recebe |
| Toca no botão depois que a campanha acabou | `handle_postback` não chama `expired()` nem `can_send()` | Quem já comentou ainda recebe. Provavelmente intencional, mas o teto por hora não vale para entregas |
| Falha ao entregar os links | Marca erro no banco, só log | A pessoa fica sem resposta. Tocar no botão de novo funciona (o estágio não vira `delivered`), mas ninguém avisa isso |
| Toca no botão sem registro (banco apagado após 90 dias, ou deploy novo) | "postback sem comentário prévio", só log | Silêncio |
| Escreve "parar" no Instagram | Nada trata isso no canal do Instagram | Quem pedir para parar não recebe confirmação nenhuma |
| Muitos comentários iguais | A mesma `public_reply` para todos | Texto idêntico repetido em vários comentários tende a parecer spam para pessoas e para o Instagram. Hoje só dá para configurar uma frase por post |

## 2. Fluxo visto pelo cliente no WhatsApp

| Situação | O que acontece hoje | Problema |
|---|---|---|
| Primeira mensagem | `NOTICE` + resposta do agente | Bom: avisa que é automático. O texto é longo e frio |
| Manda áudio, imagem ou figurinha | `parse_inbound` descarta tudo que não é `text` | **Silêncio total.** Pelo WhatsApp, áudio é comum. Maior buraco do canal |
| Escreve "parar" | Apaga a sessão e confirma | Bom. Só aceita a palavra exata; "pare", "sair", "cancelar" caem no agente |
| Pede "falar com uma pessoa" | O agente chama `atendimento_humano`; o código acrescenta `HANDOFF` | O texto promete uma pessoa, mas **não há aviso ao dono** e **nada impede o agente de continuar respondendo** (confirmado: nenhuma notificação nem flag de "humano" no código). Promessa sem mecanismo |
| Estoura o limite diário | `LIMIT_REPLY` ("uma pessoa continua em breve") | Mesma promessa sem mecanismo. Cada mensagem acima do limite recebe a mesma frase de novo (o código responde `LIMIT_REPLY` sem chamar o modelo) |
| Agente falha | `FALLBACK` | Evita silêncio (bom), mas diz "uma pessoa vai continuar" sem mecanismo |
| Agente tenta confirmar horário que a agenda não registrou | `UNCONFIRMED` | Boa proteção. Texto pode ser mais direto |
| Teto por hora ou freio ativo | `can_send()` falso, só log | Silêncio |
| Modo de teste (M1) | `TEST_REPLY` | Qualquer cliente real que escrever no número vê "modo de teste" |

## 3. Riscos de parecer spam

1. A resposta pública é igual para todos. Sugestão: lista de variações por post (exige código; fica no roadmap).
2. A DM só sai porque a pessoa comentou, e é uma por comentário. Isso está dentro do modelo da Meta; o ponto fraco é o texto não deixar isso claro na DM.
3. Nenhum caminho de "não quero mais receber" no Instagram. Mesmo sendo uma DM única, vale uma linha final do tipo "Não era isso? Pode ignorar a conversa."
4. Os textos de follow pedem o follow como condição. É permitido, mas o tom "falta só uma coisa" soa como cobrança. Mantenha curto e sem pressão.

## 4. Textos propostos

Tom: português do Brasil, "você", frases curtas, sem gritar. Emojis só onde ajudam (um por mensagem, no máximo). Onde aparece `{account}`, o código já substitui pela conta do post.

### 4.1 Instagram: padrões em `app/posts.py` e textos de `posts.yaml`

| Campo | Texto atual | Texto novo | Motivo |
|---|---|---|---|
| `gate_text` | "Opa! Vi seu comentário 👀\n\nToque no botão abaixo que eu libero o material pra você." | "Oi! Vi seu comentário.\n\nToca no botão abaixo e eu libero o material." | Mais curto, sem "Opa" e sem emoji de vigia; "toca" é como se fala |
| `gate_button` | "➡️ CLICA AQUI ⬅️" | "Liberar material" | Botão com verbo e sem caixa alta; mais claro e menos cara de isca. Limite de 20 caracteres do botão: 16 |
| `follow_text` | 'Falta só uma coisa 👀\nPara liberar o material, segue @{account} no Instagram.\n\nDepois toque em "Já estou seguindo" no botão abaixo que eu libero na hora.' | 'Para liberar, você precisa seguir @{account}.\n\nDepois toca em "Já segui" que eu libero na hora.' | Diz a regra de uma vez, sem rodeio, e o nome do botão bate com o texto |
| `not_following_text` | 'Ainda não vi o follow por aqui 👀\nSegue @{account} e toque em "Já estou seguindo" de novo.' | 'Ainda não consigo ver que você segue @{account}. Segue e toca em "Já segui" de novo.\n\nSe já segue e continua assim, espera uns minutos e tenta outra vez.' | Cobre o caso de erro da checagem ou de atraso, sem acusar a pessoa |
| `follow_check_button` | "➡️ Já estou seguindo" | "Já segui" | Curto, sem seta |
| `follow_button` | "➡️ Seguir @{account}" | "Seguir @{account}" | Sem seta; a conta pode estourar 20 caracteres, então conferir o tamanho do @ real |
| `links_text` | "Tá na mão! Aqui estão os links ⬇️" | "Pronto! Aqui está o material:" | Sem seta; frase direta |
| `links_more_text` | "E mais ⬇️" | "E tem mais:" | Mesmo tom |
| `public_reply` (exemplo) | "Te mandei na DM ✅" | "Te mandei na DM! Se não aparecer, olha em Solicitações de mensagem." | Prepara a pessoa para o caso das Solicitações, sem afirmar quando acontece |
| `public_reply` (variações, futuro) | uma frase só | 3 a 4 frases alternadas: "Mandei na DM!", "Enviei na DM, confere lá.", "Te chamei na DM." | Evita texto idêntico repetido. Exige trocar `str` por `list[str]` no código |

### 4.2 Instagram: o que hoje fica sem texto

Hoje são silêncios. Se o código ganhar um caminho de resposta, os textos seriam:

| Situação | Texto proposto | Motivo |
|---|---|---|
| Botão tocado de novo após a entrega | "Já te enviei o material acima. Se não achar, é só rolar a conversa para cima." | Hoje o botão parece quebrado |
| Campanha encerrada (em postback) | "Essa campanha já terminou. Fica de olho nos próximos posts." | Fim claro em vez de silêncio |
| Falha ao entregar | "Não consegui enviar agora. Toca no botão de novo em alguns minutos." | A pessoa sabe que pode tentar de novo |
| Erro na checagem de follow | "Não consegui conferir agora. Toca em \"Já segui\" de novo em instantes." | Separa "não segue" de "erro nosso" |

### 4.3 WhatsApp: `app/agent/service.py`

| Constante | Texto atual | Texto novo | Motivo |
|---|---|---|---|
| `NOTICE` | "Olá! Sou um assistente automático: tiro dúvidas e marco horários. Para falar com uma pessoa, é só pedir. Para encerrar, escreva *parar*." | "Oi! Sou o assistente automático daqui. Tiro dúvidas e marco horários. Quer falar com uma pessoa? É só pedir. Para encerrar, escreva *parar*." | Mesmo conteúdo, ritmo mais falado, o aviso de automação continua na primeira linha |
| `STOP_REPLY` | "Atendimento automático encerrado e conversa apagada. Se precisar, é só escrever de novo." | "Pronto, encerrei e apaguei a conversa. Se precisar de novo, é só escrever." | Mais curto e mais humano |
| `LIMIT_REPLY` | "Chegamos ao limite de mensagens de hoje. Uma pessoa continua com você em breve." | "Por hoje chegamos ao limite de mensagens do assistente. Amanhã a gente continua por aqui." | **Troca a promessa** de "uma pessoa" (sem mecanismo no código) por algo verdadeiro. Se o aviso ao dono existir, voltar para o texto original |
| `FALLBACK` | "Desculpe, não consegui responder agora. Uma pessoa vai continuar o atendimento." | "Desculpa, não consegui responder agora. Tenta de novo em alguns minutos." | Mesma razão: não promete humano que ninguém avisou |

### 4.4 WhatsApp: `app/agent/guard.py` e `app/whatsapp.py`

| Constante | Texto atual | Texto novo | Motivo |
|---|---|---|---|
| `UNCONFIRMED` | "Ainda não consegui confirmar isso na agenda. Quer que eu tente de novo ou prefere falar com uma pessoa?" | "Não consegui confirmar na agenda, então esse horário ainda **não** está reservado. Quer que eu tente de novo ou prefere falar com uma pessoa?" | Diz o estado real (não reservado) antes da pergunta |
| `HANDOFF` | "Uma pessoa vai continuar o atendimento por aqui." | "Certo, vou passar para uma pessoa. Ela responde por aqui assim que puder." | Só usar se o aviso ao dono existir. Sem isso, trocar por "Não consigo chamar uma pessoa por aqui agora. Quer deixar seu recado e um telefone?" |
| `TEST_REPLY` | "Recebi sua mensagem ✅ (modo de teste)" | "Recebi sua mensagem. Este número ainda está em testes e não responde dúvidas." | Explica por que não responde mais nada, em vez de parecer quebrado |
| Mensagem que não é texto (hoje silêncio) | sem texto | "Por enquanto só leio mensagens de texto. Pode escrever o que precisa?" | Cobre áudio, imagem e figurinha. Exige tratar tipos não-texto em `parse_inbound` |

### 4.5 Instagram: mensagens fixas dentro de `app/main.py`

Não há texto de usuário embutido em `app/main.py`: tudo vem do `PostConfig`. As únicas strings visíveis (`f"get:{media_id}"` e `chk:`) são payloads internos de botão. Portanto a tabela 4.1 cobre o que o usuário recebe.

## 5. Achados por gravidade

**Alta**
1. Promessa de "uma pessoa vai continuar" (`HANDOFF`, `LIMIT_REPLY`, `FALLBACK`) sem aviso ao dono e sem parar o agente. Pode deixar cliente esperando para sempre.
2. Áudio, imagem e figurinha no WhatsApp ficam sem resposta.
3. Botão tocado de novo, comentário repetido e erro de entrega no Instagram ficam em silêncio.

**Média**
4. Erro da checagem de follow é tratado como "não segue" e a pessoa recebe texto que a acusa.
5. Durante pausa do bot (interruptor, teto por hora, freio) não há fila nem aviso; quem comentou perde a vez.
6. `public_reply` idêntica para todos e sem menção a Solicitações.
7. `TEST_REPLY` aparece para cliente real se o canal for ligado antes do agente.
8. `handle_postback` ignora teto por hora e fim da campanha.

**Baixa**
9. "parar" só reconhece a palavra exata no WhatsApp e não existe no Instagram.
10. Limites de 20 caracteres nos botões não são validados (o token real do @ pode estourar).

## 6. O que não verifiquei

- Comportamento real do Instagram para Solicitações de mensagem e contas privadas (só o que o README e o código dizem).
- Limite exato de caracteres dos botões na Graph API.
- Se a Meta reenvia o webhook em falha e como isso afeta o `claim` (duplicado).
- Execução dos testes (`pytest`) nesta revisão.
