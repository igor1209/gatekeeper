## O que muda e por quê

## Como testei

- [ ] `BOT_NO_AUTOSTART=1 pytest -q`
- [ ] `ruff check app tests scripts` e `bandit -q -r app scripts`
- [ ] Mudança de comportamento tem teste
- [ ] Nenhum segredo, ID real ou dado de pessoa no diff
