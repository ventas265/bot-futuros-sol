FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY config.py fapi.py brokers.py estrategias.py bot.py servidor_http.py ./
# Sin claves en la imagen: todo llega por variables de entorno. Modo papel por defecto.
EXPOSE 10000
CMD ["python3","servidor_http.py"]
