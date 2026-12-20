# Imagem base fixada por digest (python:3.12-slim); para atualizar, troque o digest.
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
WORKDIR /srv
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt \
    && useradd --system --uid 10001 --no-create-home app
COPY app ./app
COPY posts.yaml .
COPY deploy/entrypoint.sh /entrypoint.sh
EXPOSE 8000
# Começa como root só para ajustar o dono do volume; o servidor roda como o usuário "app".
ENTRYPOINT ["/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "warning", "--no-access-log", "--no-server-header"]
