FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1
RUN useradd -m shop && chown -R shop /app
USER shop
CMD ["uvicorn", "shop.api:app", "--host", "0.0.0.0", "--port", "8000"]
