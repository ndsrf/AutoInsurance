FROM python:3.12-slim
WORKDIR /app
COPY servicio.py datos.json ./
USER nobody
CMD ["python", "servicio.py"]
