FROM python:3.13-slim
WORKDIR /uygulama
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sigorta_hasar sigorta_hasar
COPY veri veri
RUN useradd --system program && mkdir /kayitlar && chown program /kayitlar
USER program
ENV VERI_KLASORU=/kayitlar TZ=Europe/Istanbul PYTHONUNBUFFERED=1
VOLUME /kayitlar
EXPOSE 5002
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:5002/saglik', timeout=3)"
CMD ["python", "-m", "sigorta_hasar", "--acik"]
