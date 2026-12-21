# The pinned base provides Spark 4.2.0 and Jupyter.
FROM quay.io/jupyter/pyspark-notebook:c9ecde976a5f AS base

ENV PYTHONUNBUFFERED=1
ENV SPARK_CONF_DIR=/home/jovyan/spark-conf
ENV PYTHONPATH=/usr/local/spark/python:/usr/local/spark/python/lib/py4j-0.10.9.9-src.zip
WORKDIR /home/jovyan/Dpa-Cybersecurity-Analysis

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY --chown=1000:100 config/spark-defaults.conf ${SPARK_CONF_DIR}/spark-defaults.conf

FROM base AS volume
COPY --chown=1000:100 downloaders/download_data.py ./downloaders/
COPY --chown=1000:100 scripts/create_part1_baseline.py scripts/test_spark.py ./scripts/
COPY --chown=1000:100 notebooks/DPA_Volume_Part1.ipynb ./notebooks/

FROM base AS spark-package-builder
COPY scripts/install_spark_package.py /tmp/install_spark_package.py

FROM spark-package-builder AS velocity
COPY requirements-velocity.txt /tmp/requirements-velocity.txt
RUN pip install --no-cache-dir -r /tmp/requirements-velocity.txt \
    && python /tmp/install_spark_package.py org.apache.spark:spark-sql-kafka-0-10_2.13:4.2.0
COPY --chown=1000:100 downloaders/download_stream_datasets.py downloaders/create_streaming_subset.py ./downloaders/
COPY --chown=1000:100 scripts/stream_producer.py ./scripts/
COPY --chown=1000:100 notebooks/DPA_Velocity_Part2.ipynb ./notebooks/

FROM spark-package-builder AS variety
COPY requirements-variety.txt /tmp/requirements-variety.txt
RUN pip install --no-cache-dir -r /tmp/requirements-variety.txt \
    && python /tmp/install_spark_package.py io.graphframes:graphframes-spark4_2.13:0.12.3
ENV GRAPHFRAMES_PREINSTALLED=1
COPY --chown=1000:100 scripts/build_graph.py scripts/graph_charts.py ./scripts/
COPY --chown=1000:100 notebooks/DPA_Variety_Part3.ipynb ./notebooks/
