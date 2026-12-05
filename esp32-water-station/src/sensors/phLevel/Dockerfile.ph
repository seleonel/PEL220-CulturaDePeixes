FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY sensors/phLevel/requirements-ph.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY sensors/phLevel/phLevel.py /app/phLevel.py
COPY sensors/shared/ /app/shared/
EXPOSE 8003
CMD ["uvicorn", "phLevel:app", "--host", "0.0.0.0", "--port", "8003", "--workers", "1"]
