FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/user FLASK_ENV=production PORT=7860
RUN useradd -m -u 1000 user
WORKDIR /home/user/app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt
ARG SEMANTIC_SEARCH=0
ENV SEMANTIC_SEARCH=${SEMANTIC_SEARCH}
RUN if [ "$SEMANTIC_SEARCH" = "1" ]; then pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -r requirements-semantic.txt; fi
USER user
RUN if [ "$SEMANTIC_SEARCH" = "1" ]; then python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"; fi
COPY --chown=user:user app ./app
COPY --chown=user:user migrations ./migrations
COPY --chown=user:user run.py start.sh ./
EXPOSE 7860
CMD ["bash", "start.sh"]
