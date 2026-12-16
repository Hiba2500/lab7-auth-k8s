FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8081
CMD python manage.py migrate && python manage.py seed_demo && python manage.py runserver 0.0.0.0:8081