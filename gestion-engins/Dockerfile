# Image pour héberger le logiciel sur n'importe quel serveur (VPS, Railway, Fly.io…).
#   docker build -t gestion-parc .
#   docker run -p 8000:8000 -v parc-donnees:/donnees -e GESTION_ENGINS_EN_LIGNE=1 \
#     -e GESTION_ENGINS_DOMAINES=parc.exemple.ci -e GESTION_ENGINS_ADMIN_IDENTIFIANT=admin \
#     -e GESTION_ENGINS_ADMIN_MOT_DE_PASSE=... gestion-parc
# Placez devant un serveur HTTPS (Caddy, Nginx) ou le proxy de l'hébergeur.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GESTION_ENGINS_DONNEES=/donnees PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
VOLUME ["/donnees"]
EXPOSE 8000
CMD ["python", "manage.py", "serveur", "--threads", "8"]
