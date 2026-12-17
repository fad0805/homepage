FROM python:3.11-alpine

# ffmpeg decodes short illustration clips before Pillow assembles them into
# animated WebP files.
RUN apk add --no-cache ffmpeg

# Install python and pip
WORKDIR /app

COPY requirements.txt .
RUN pip3 install --break-system-packages -r requirements.txt
COPY . .

RUN adduser -D -u 1000 homepage \
    && mkdir -p /app/uploads /app/security-logs \
    && chown -R homepage:homepage /app/uploads /app/security-logs
USER homepage

EXPOSE 8000

CMD ["sh", "-c", "./entrypoint.sh uvicorn main:app --host 0.0.0.0 --port 8000"]
