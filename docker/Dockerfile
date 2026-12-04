# Изолированный прогон eval: внутри контейнера агент видит только то, что скопировал run_golden.py.
# Харнес (claude, codex, opencode) устанавливается отдельно — см. docker/README.md.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git nodejs npm && rm -rf /var/lib/apt/lists/*
WORKDIR /work
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Код и данные монтируются при запуске (только чтение), результаты пишутся в evals/runs
CMD ["python3", "scripts/evaluate_answers.py", "--help"]
