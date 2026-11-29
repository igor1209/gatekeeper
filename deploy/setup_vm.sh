#!/usr/bin/env bash
# Rode UMA vez na VM Ubuntu da Oracle:  bash setup_vm.sh
set -euo pipefail

# Docker + compose
sudo apt-get update -y
sudo apt-get install -y docker.io docker-compose-v2 iptables-persistent
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"

# Firewall do Ubuntu (imagens da Oracle bloqueiam tudo além do SSH): libera 80 e 443
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save

# Swap de 1 GB (a VM grátis tem só 1 GB de RAM)
if ! swapon --show | grep -q swapfile; then
  sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
echo "Pronto. Saia e entre de novo no SSH para o grupo docker valer."
