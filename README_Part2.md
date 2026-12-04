# Part 2: Velocity (Streaming)

[Main README](README.md) | [Part 1 instructions](README_Part1.md)

In Part 2 we replay recorded network traffic through Kafka and use Spark Structured Streaming to detect attacks while the traffic arrives. We answer these questions:

1. Can those patterns be detected as network traffic arrives in real time?
2. How do different streaming time windows affect detection delay and alert quality?

"Those patterns" are the results of Part 1.

```text
CSV files -> producer -> Kafka -> Spark (clean, join Part 1 tables, windows, alerts) -> Parquet files and charts
```

**You do not need to run Part 1 or download a dataset.** The recorded sample and the Part 1 tables are already in the repository.



## 1. What you need

1. Git and Docker with Docker Compose. Docker must be running. Python, Spark and Kafka are included in the containers.
2. About 8 GB of memory for Docker.
3. About 10 GB of free space for the sample, or about 30 GB for the full data.
4. An internet connection for the first run.

All commands work in Windows PowerShell and in a Linux terminal.



## 2. Run Part 2 with the sample

### 2.1 Get the project and start it

```sh
git clone https://github.com/waleedm96/DPA-Cybersecurity-Analysis.git
cd DPA-Cybersecurity-Analysis
docker compose up --build -d
```

If you already have the project from Part 1, open its folder in the terminal and run only the last command.

The first start downloads about 2.2 GB, so it can take several minutes.

### 2.2 Check the containers

```sh
docker compose ps -a
```

You should see these three containers:

| Container | Status | Purpose |
|---|---|---|
| `sentinel-kafka` | Up (healthy) | Receives the messages |
| `sentinel-kafka-init` | Exited (0) | Creates the Kafka topic and then stops. This is normal |
| `sentinel-jupyter` | Up (healthy) | Runs the notebook, Spark and the producer |

### 2.3 Open the notebook

Open [DPA_Velocity_Part2.ipynb in JupyterLab](http://127.0.0.1:8888/lab/tree/notebooks/DPA_Velocity_Part2.ipynb?token=sentinel-local). If it asks for a token, enter `sentinel-local`.

If the Part 1 notebook is open, select **Kernel -> Shut Down Kernel** in it first, so there is enough memory.

### 2.4 Select the sample

At the top of the first code cell, change `USE_SUBSET` to `True`. The three settings should be:

```python
USE_SUBSET = True
DOWNLOAD_DATA = False
RESET_OUTPUT = True
```

> **Do not skip this step.** The saved notebook has `USE_SUBSET = False` because it shows our full data results. Without this change the first cell stops with `No CSV files found`.

### 2.5 Run all the cells

Select **Kernel -> Restart Kernel and Run All Cells** and confirm with **Restart**. It takes about 10 to 15 minutes.

You do not have to start the producer or the streaming queries. The notebook starts them.

Notebook step 6 can run for several minutes without printing anything. This is normal. A cell with `[*]` is still running.

### 2.6 Check that it worked

1. Notebook step 6C prints `Checkpoint restart passed`.
2. The last cell prints `Spark stopped.`
3. You get the same numbers as we did:

| Result with the sample | Value |
|---|---|
| Messages in Kafka | 889,249 |
| Clean flows saved | 843,775 |
| Alerts with the 30-second window | 93 |
| Alerts with the 1-minute window | 47 |



## 3. What the notebook does

| Notebook step | What happens |
|---|---|
| 1 | Reads the settings and starts Spark |
| 2 | Reads the JSON messages from Kafka |
| 3 | Finds the bad records, sets the watermark and removes duplicates |
| 4 | Joins the Part 1 tables |
| 5 | Defines the alerts |
| 6 | Starts the producer and the streaming queries, stops the queries after two minutes, restarts them from their checkpoints and checks that no message was lost or repeated |
| 7 | Measures the late data and compares four watermarks |
| 8 | Checks the alerts, compares the two windows and answers the questions |
| 9 | Stops Spark |



## 4. Find the results

The notebook shows all the tables and charts. They are also saved in `streaming/run_subset/` for the sample and in `streaming/run_full/` for the full data:

| Folder or file | Content |
|---|---|
| `results/charts/` | The three charts |
| `results/*.csv` | Cleaning counts, measured delays, watermark test, window comparison, detection delay and comparison with Part 1 |
| `results/alerts_30_seconds/` and `results/alerts_1_minute/` | Alerts (Parquet) |
| `results/clean_events/` | Clean flows (Parquet) |
| `results/cleaning_audit/` | Accepted and rejected records of each batch (Parquet) |
| `bad_records/` | Rejected messages with the reason (Parquet) |
| `checkpoints/` | Used by Spark to continue after a restart |



## 5. Run with the full data (optional)

Use these settings in the first code cell and run all the cells again:

```python
USE_SUBSET = False
DOWNLOAD_DATA = True
RESET_OUTPUT = True
```

1. This first downloads five files (about 6.2 GB) to `data/Dataset Network Traffic 2019 Streaming/`. If they are already there, use `DOWNLOAD_DATA = False`.
2. The run took us about two hours, without the download.
3. The alert limits are adjusted automatically.
4. `RESET_OUTPUT = True` deletes the old results of the selected data before running. The sample and the full data have separate folders.



## 6. Run the producer by hand (optional)

The notebook already starts the producer. Use these commands only to look at the stream yourself, and **not while the notebook is running**, because both use the same Kafka topic.

```sh
# Show five messages without sending them to Kafka
docker compose exec jupyter python scripts/stream_producer.py --dry-run --limit 5

# Replay mode: one hour of traffic per minute, about 5 minutes in total
docker compose exec jupyter python scripts/stream_producer.py --once

# Live mode: original speed, stop it with Ctrl-C
docker compose exec jupyter python scripts/stream_producer.py --speed 1

# Replay mode with late, repeated and bad messages, like in the notebook
docker compose exec jupyter python scripts/stream_producer.py --once --late-prob 0.05 --duplicate-prob 0.01 --malformed-prob 0.005

# Show three messages that are stored in Kafka (run the producer first)
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9092 --topic network-events --from-beginning --max-messages 3

# Show all the options of the producer
docker compose exec jupyter python scripts/stream_producer.py --help
```

Our source is a recorded dataset and not a live API, so live mode sends the recorded traffic at its original speed. The default is `--speed 60`, which means 60 seconds of traffic per real second. The original event times are never changed.

The producer does not print every message. At the end it prints how many messages Kafka received. A message that ends with `retrying` just after starting Kafka is normal.



## 7. Stop the project

Save the notebook, then run:

```sh
docker compose down
```

The results in the `streaming` folder are kept. The messages in Kafka are deleted, but the notebook sends them again in the next run.

To start again, run `docker compose up -d`.



## 8. Common problems

| What you see | What to do |
|---|---|
| `No CSV files found` | Set `USE_SUBSET = True` in the first code cell (see 2.4) |
| `Cannot connect to the Docker daemon` or `error during connect` | Docker is not running. Start it and try again |
| `Broker transport failure` | Kafka is not ready. Run `docker compose up -d`, then `docker compose ps -a`, and wait until `sentinel-kafka` is healthy |
| `port is already allocated` or `Ports are not available` | Another program uses port 8888 or 9094. Stop it and run `docker compose up -d` again |
| `The container name "/sentinel-kafka" is already in use` | Another copy of this project is running. Run `docker compose down` in its folder first |
| The kernel dies or everything is very slow | Shut down the other notebooks and give Docker about 8 GB of memory |
| Notebook step 6C stops with an error | Set `RESET_OUTPUT = True`, check that no other producer is running and run all the cells again |
| The full data download stops | Run the first code cell again. Finished files are not downloaded again |



## 9. Files used in Part 2

| File or folder | Purpose |
|---|---|
| `notebooks/DPA_Velocity_Part2.ipynb` | Streaming queries and analysis |
| `scripts/stream_producer.py` | Sends the recorded traffic to Kafka |
| `data/streaming_subset/` | Recorded sample of events |
| `data/part1_traffic_baseline/` | Packet rates of normal Part 1 traffic for each protocol |
| `data/part1_service_lookup/` | IANA service name for each port and protocol, from Part 1 |
| `downloaders/download_stream_datasets.py` | Downloads the full streaming data |
| `downloaders/create_streaming_subset.py` | Created the sample from the full data |
| `scripts/create_part1_baseline.py` | Created the packet rate table from Part 1 |

The packet rate table only has to be created again after a new full Part 1 run:

```sh
docker compose exec jupyter python scripts/create_part1_baseline.py
```

The data source and licence are in [data/README.md](data/README.md).
