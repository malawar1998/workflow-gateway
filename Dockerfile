FROM python:3.11-slim
WORKDIR /app
COPY . .
RUN useradd -m app && chown -R app:app /app
USER app
EXPOSE 8080
CMD ["python", "gateway.py", "--host", "0.0.0.0"]
