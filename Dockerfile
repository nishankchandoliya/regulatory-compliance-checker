# one image for the api and the web page, the command decides which one it is
FROM python:3.12-slim-trixie

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# libraries first, so a change in the code does not install them again
# torch comes from the cpu index: the normal linux wheel brings a few GB of cuda files nobody uses here
COPY requirements.txt requirements-lock.txt ./
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu \
    -r requirements.txt -c requirements-lock.txt

COPY src ./src
COPY synth ./synth
COPY configs ./configs

RUN useradd --create-home checker && chown -R checker /app
USER checker
EXPOSE 8000 8501
CMD ["sh", "-c", "python -m src.db.fill_if_empty && exec uvicorn src.api.main:app --host 0.0.0.0 --port 8000"]
