FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/club

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY sql/ sql/
COPY init_db.py manage_users.py ./

# A new named volume is populated from this directory on the first start.
RUN install -d -o 10001 -g 10001 data
USER 10001:10001
RUN python init_db.py --seed

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
