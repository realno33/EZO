FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home ezo && mkdir -p instance && chown ezo instance
USER ezo
# Uploads and the SQLite database live here. Mount a persistent disk on it.
VOLUME /app/instance
CMD ["sh", "start.sh"]
