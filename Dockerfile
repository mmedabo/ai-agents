FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt anthropic
COPY app app
RUN python -m app.model && useradd --uid 1000 desk
ENV HR_DATA=/data HR_COMPANY=/data/company.json HR_HOST=0.0.0.0 PYTHONUNBUFFERED=1
VOLUME /data
# A new disk belongs to root. Give it to the user "desk", then run the app as that user, without root rights.
CMD ["sh", "-c", "chown desk:desk /data && exec setpriv --reuid=desk --regid=desk --init-groups --no-new-privs python -m app.server"]
