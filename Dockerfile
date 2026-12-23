FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
RUN python -m app.model
RUN useradd --uid 1000 desk && mkdir /data && chown desk /data
USER desk
ENV HR_DATA=/data HR_COMPANY=/data/company.json HR_HOST=0.0.0.0 PYTHONUNBUFFERED=1
VOLUME /data
CMD ["python", "-m", "app.server"]
