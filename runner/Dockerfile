FROM python:3.13-slim
# The runner starts containers through the Docker of the host, so it needs only the docker command.
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
COPY sandbox.py server.py /runner/
CMD ["python", "/runner/server.py"]
