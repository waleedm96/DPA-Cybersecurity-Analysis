# Part 2: Velocity (Streaming)

[Main README](README.md) | [Part 1 instructions](README_Part1.md)

The Part 2 notebook is `notebooks/DPA_Velocity_Part2.ipynb`.

We replay recorded network traffic through Kafka and use Spark Structured Streaming to detect attacks while the traffic arrives. We answer these questions below:

### 1. Can those patterns be detected as network traffic arrives in real time?
### 2. How do different streaming time windows affect detection delay and alert quality?

#
#
#
#

"Those patterns" are the results of Part 1. You do not need to run Part 1 first, because the tables we use from it are already in the repository.

# Pre Requisites
1. Git
2. Docker
3. Docker Compose should already be installed.
4. Keep Docker running.
5. Docker should have about 8 GB of memory.
6. There should be at least 10 GB of free space for the included sample, or 30 GB if we are using the full data.

## Note
We are providing the terminal commands below, they work both in Windows PowerShell and Linux Terminal. Python, Spark and Kafka run inside Docker, so there is no need to install them.


# Step by Step Process to Run Our Code

## 1. Create a folder
If you already have the project from Part 1, open its folder in the terminal and go directly to step 3.

First we will open the PowerShell or Linux terminal, then we will run the below commands
```sh
#step 1 go to desired location For Example (cd 'C:\Users\Waleed\Desktop\Data Processing')
cd 'enter your desired locations'

#step 2 Create Directory
mkdir DPA-Project

#step 3 Go in the Directory
cd DPA-Project
```



## 2. Clone the GitHub repository using the commands mentioned below
```sh
#step 1 Clone the repository
git clone https://github.com/waleedm96/DPA-Cybersecurity-Analysis.git

#step 2 move into the repository
cd DPA-Cybersecurity-Analysis
```



## 3. Start the project by running the docker commands, it will start Kafka and Jupyter
```sh
#step 1 build and start the containers
docker compose up --build -d

#step 2 check the containers
docker compose ps -a
```

Wait for the build to finish. The first time it downloads about 2.2 GB, so it will take some time. Docker provides Python, Spark 4.2.0, Kafka, Jupyter and the required libraries.

The second command should show these three containers:

1. `sentinel-kafka` is **Up (healthy)**. It receives the messages.
2. `sentinel-kafka-init` is **Exited (0)**. It creates the Kafka topic and then stops, this is normal.
3. `sentinel-jupyter` is **Up**. It runs the notebook, Spark and the producer.



## 4. Open Jupyter via two options available

**Option 1: directly open the Part 2 notebook**

Open [DPA_Velocity_Part2.ipynb in JupyterLab](http://127.0.0.1:8888/lab/tree/notebooks/DPA_Velocity_Part2.ipynb?token=sentinel-local).

**Option 2: open the link below in the browser and type the token manually**

`http://127.0.0.1:8888/lab`

Enter the below token after opening the link, then open `notebooks/DPA_Velocity_Part2.ipynb` from the file list on the left
```text
sentinel-local
```

If the Part 1 notebook is open, select **Kernel -> Shut Down Kernel** in it first, so there is enough memory.



## 5. Choose the dataset and parameters how you want to run the code

These settings are present at the top of the first code cell of our notebook.

**Important: the saved notebook has `USE_SUBSET = False` because it shows our full data results. Change it to `True` to run the included sample.** Otherwise the first cell stops with `No CSV files found`.

**Option 1: Included sample, no need to download the dataset (recommended)**

```python
USE_SUBSET = True
DOWNLOAD_DATA = False
RESET_OUTPUT = True
```
This uses our recorded sample of 876,338 network flows. Use it to evaluate the project quickly. It takes about 10 to 15 minutes.



**Option 2: Full dataset, but need to download it before processing**

```python
USE_SUBSET = False
DOWNLOAD_DATA = True
RESET_OUTPUT = True
```
This downloads the five traffic CSVs, they need about 6.2 GB. After the download the run took us about two hours. If the download stops, run the first code cell again. Finished files are not downloaded again.



**Option 3: Full dataset already downloaded**

```python
USE_SUBSET = False
DOWNLOAD_DATA = False
RESET_OUTPUT = True
```
The full dataset files must be in `data/Dataset Network Traffic 2019 Streaming/`.

Keep `RESET_OUTPUT = True`. It deletes the old results of the selected dataset before running again.



## 6. Running the code after setting the parameters

Select **Kernel -> Restart Kernel and Run All Cells** and confirm with **Restart**, then wait for the results and charts.

We do not have to start the producer or the streaming queries, the notebook does it for us:

1. Notebook steps 1 to 5 read the settings, connect to Kafka and prepare the cleaning, the join with the Part 1 tables and the alerts.
2. Notebook step 6 starts the producer and the streaming queries. It stops the queries after two minutes, restarts them from their checkpoints and checks that no message was lost or repeated.
3. Notebook step 7 measures the late data and compares four watermarks.
4. Notebook step 8 checks the alerts, compares the two time windows and answers the questions.

**Notebook step 6 can run for several minutes without printing anything, this is normal. A cell with `[*]` is still running.**



## 7. Results

1. Sample results are saved in `streaming/run_subset/`. Full dataset results are saved in `streaming/run_full/`.
2. Inside the selected folder, `results/` contains the result tables as CSV files and `results/charts/` contains the graphs.
3. The alerts are saved as Parquet in `results/alerts_30_seconds/` and `results/alerts_1_minute/`, and the clean flows in `results/clean_events/`.
4. `bad_records/` contains the rejected messages with the reason, and `checkpoints/` is used by Spark to continue after a restart.
5. Source CSVs stay unchanged. Running the same dataset again replaces its results.

**How to check that it worked:** notebook step 6C prints `Checkpoint restart passed`. With the included sample you should get 889,249 messages, 843,775 clean flows, 93 alerts for the 30-second window and 47 alerts for the 1-minute window.



## 8. Stop Spark

The last cell contains the code to stop Spark. It runs with all the other cells and prints `Spark stopped.`



## 9. Stop the project

Save your notebook first, then run the command mentioned below

```sh
docker compose down
```



## 10. If you want to rerun (optional)

Your files and results remain saved. To start again, run `docker compose up -d` and reopen Jupyter. The messages in Kafka are deleted when we stop the project, but the notebook sends them again in the next run.



## 11. Run the producer by hand (optional)

The notebook already starts the producer. Use these commands only to look at the stream yourself and **not while the notebook is running**, because both use the same Kafka topic.

**Option 1: Replay mode, one hour of traffic per minute (about 4 minutes)**

```sh
docker compose exec jupyter python scripts/stream_producer.py --once
```

**Option 2: Live mode, original speed of the traffic (stop it with Ctrl-C)**

```sh
docker compose exec jupyter python scripts/stream_producer.py --speed 1
```

**Option 3: Replay mode with late, repeated and bad messages like in the notebook**

```sh
docker compose exec jupyter python scripts/stream_producer.py --once --late-prob 0.05 --duplicate-prob 0.01 --malformed-prob 0.005
```

**Other useful commands**

```sh
#show five messages without sending them to Kafka
docker compose exec jupyter python scripts/stream_producer.py --dry-run --limit 5

#show three messages that are stored in Kafka (run the producer first)
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9092 --topic network-events --from-beginning --max-messages 3

#show all the options of the producer
docker compose exec jupyter python scripts/stream_producer.py --help
```

Our source is a recorded dataset and not a live API, so live mode sends the recorded traffic at its original speed. The original event times are never changed. The producer does not print every message, at the end it prints how many messages Kafka received. A message that ends with `retrying` just after starting Kafka is normal.



## 12. Tables used from Part 1

1. `data/part1_traffic_baseline/` contains the packet rates of normal Part 1 traffic for TCP and UDP.
2. `data/part1_service_lookup/` contains the IANA service names.

Both are already in the repository. The first table only has to be created again after a new full Part 1 run

```sh
docker compose exec jupyter python scripts/create_part1_baseline.py
```



## 13. Common problems

1. `No CSV files found`: set `USE_SUBSET = True` in the first code cell.
2. `Cannot connect to the Docker daemon` or `error during connect`: Docker is not running. Start it and try again.
3. `Broker transport failure`: Kafka is not ready. Run `docker compose up -d`, then `docker compose ps -a`, and wait until `sentinel-kafka` is healthy.
4. `port is already allocated` or `Ports are not available`: another application uses port 8888 or 9094. Stop it and run `docker compose up -d` again.
5. `The container name "/sentinel-kafka" is already in use`: another copy of this project is running. Run `docker compose down` in its folder first.
6. The kernel dies or everything is very slow: shut down the other notebooks and give Docker about 8 GB of memory.
7. Notebook step 6C stops with an error: set `RESET_OUTPUT = True`, check that no other producer is running and run all the cells again.



## 14. Reading about dataset source and licence

Dataset sources, licence terms and details are in [data/README.md](data/README.md).
