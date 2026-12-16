# Modello AI finto per Luma Agent. Contesto di build: la radice della repository.
FROM python:3.14-alpine
COPY simulators/sim_llm/sim_llm.py /app/sim_llm.py
USER nobody
EXPOSE 8092
HEALTHCHECK CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8092/"]
CMD ["python", "/app/sim_llm.py"]
