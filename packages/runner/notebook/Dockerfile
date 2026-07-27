FROM python@sha256:423ed6ab25b1921a477529254bfeeabf5855151dc2c3141699a1bfc852199fbf

COPY requirements.lock /tmp/requirements.lock
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r /tmp/requirements.lock \
    && rm /tmp/requirements.lock

COPY execute_notebook.py /opt/academy/execute_notebook.py

USER 1000:1000
WORKDIR /workspace
CMD ["python", "/opt/academy/execute_notebook.py"]
