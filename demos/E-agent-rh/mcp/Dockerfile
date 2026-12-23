# VÉRIFIER : épingler par digest (python:3.12-slim@sha256:…), comme le modèle d'équipe.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py paie.py preuve.py ./
USER 65532:65532
EXPOSE 8080
CMD ["python", "server.py"]
