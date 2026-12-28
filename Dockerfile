FROM debian:trixie

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        ffmpeg \
        gir1.2-gstreamer-1.0 \
        gir1.2-gst-plugins-base-1.0 \
        gir1.2-gtk-3.0 \
        libgstreamer1.0-0 \
        librsvg2-common \
        gstreamer1.0-gl \
        gstreamer1.0-libav \
        gstreamer1.0-plugins-bad \
        gstreamer1.0-plugins-base \
        gstreamer1.0-plugins-good \
        gstreamer1.0-plugins-ugly \
        gstreamer1.0-tools \
        gstreamer1.0-vaapi \
        gstreamer1.0-x \
        va-driver-all \
        python3 \
        python3-cairo \
        python3-gi \
        python3-venv \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ADD . /voctomix
WORKDIR /voctomix
RUN uv venv /opt/venv --python python3 --system-site-packages \
 && uv pip install --python /opt/venv/bin/python --requirements pyproject.toml
ENV PATH="/opt/venv/bin:${PATH}"
ENTRYPOINT ["/opt/venv/bin/python", "-m", "voctocore"]
