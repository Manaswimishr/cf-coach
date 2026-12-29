# One container is started from this image for every run, and deleted afterwards.
FROM ubuntu:24.04

RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ gdb python3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/visualizer
COPY setup.cpp runner.py tracer.py nodes.py ./
RUN g++ -std=gnu++20 -c setup.cpp -o setup.o

# Not root. The number is written out because no such user has to exist.
USER 10001:10001
CMD ["python3", "/opt/visualizer/runner.py"]
