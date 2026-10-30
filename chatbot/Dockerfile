# Container for the chatbot. Cloud Build builds it when you run scripts/deploy_chatbot.sh.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PORT=8080
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD streamlit run app.py \
    --server.port=${PORT} --server.address=0.0.0.0 \
    --server.headless=true --browser.gatherUsageStats=false
