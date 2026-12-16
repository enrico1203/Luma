# sim-hostd: luma-hostd finto per lo stack di sviluppo.
# Contesto di build: la radice della repository, perché il protocollo è quello
# vero di host/hostd/luma_hostd (nessuna copia da tenere allineata).
#   docker build -f simulators/sim_hostd/Dockerfile -t luma-sim-hostd .
FROM python:3.15-alpine

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
COPY host/hostd/luma_hostd/__init__.py host/hostd/luma_hostd/errors.py \
     host/hostd/luma_hostd/protocol.py host/hostd/luma_hostd/server.py \
     host/hostd/luma_hostd/netstate.py /app/luma_hostd/
COPY simulators/sim_hostd/sim_hostd /app/sim_hostd

EXPOSE 8091
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import json,os,socket;s=socket.socket(socket.AF_UNIX);s.settimeout(2);s.connect(os.environ.get('SIM_HOSTD_SOCKET','/run/luma/hostd.sock'));s.sendall(b'{\"id\":1,\"cmd\":\"host_info\"}\\n');assert json.loads(s.makefile().readline())['ok']"]
CMD ["python", "-m", "sim_hostd"]
