FROM python:3.12-slim

# Install Qt5 system dependencies and X11 client libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
        libdbus-1-3 \
        libxcb-icccm4 \
        libxcb-image0 \
        libxcb-keysyms1 \
        libxcb-randr0 \
        libxcb-render-util0 \
        libxcb-shape0 \
        libxcb-xinerama0 \
        libxcb-xkb1 \
        libxkbcommon-x11-0 \
        libfontconfig1 \
        libfreetype6 \
        libx11-6 \
        libx11-xcb1 \
        libxext6 \
        libxfixes3 \
        libxi6 \
        libxrender1 \
        libxtst6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY annotator/ ./annotator/
COPY icons/     ./icons/
COPY main.py    .

# Schemas and datasets are mounted at runtime — see docker-compose.yml
VOLUME ["/app/schemas", "/app/dataset"]

# Qt platform plugin — use xcb (X11 forwarding)
ENV QT_QPA_PLATFORM=xcb

ENTRYPOINT ["python", "main.py"]
CMD ["/app/dataset"]
