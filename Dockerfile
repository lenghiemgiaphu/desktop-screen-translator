# Linux, headless: Qt-free tests and the experiments that need no Windows. UNVERIFIED (could not run Docker where this was written).
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-dev.txt ./
# PyQt5 / keyboard are Windows-oriented; the Qt-free suite and experiments do not need them.
RUN pip install --no-cache-dir Pillow numpy pytesseract thefuzz rapidfuzz pypinyin deep-translator openpyxl pytest
COPY . .
CMD ["sh", "-c", "python -m unittest discover -s tests -t . && python -m experiments.run_all --seed 1234 --quick"]
