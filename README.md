# DPA  

# Sentinal Network Intrusion Analysis

We use Spark to clean network traffic data, join it with IANA service names and we answer these questions below:

1. What traffic patterns distinguish normal activity from attacks?
2. Which network services and traffic characteristics are associated with different attack categories?

# Pre Requisities
1. Git 
2. Docker
3. Docker Compose should already be installed. 
4. Keep Docker running.
5. There should be at least 50 GB space present in the directory if we are downloading full data
 
## Note
We are providing the terminal commands below they work both in Windows PowerShell and Linux Terminal.


# Step by Step Process to Run Our Code

## 1. Create a folder
First we will open the Powershell or Linux terminal then we will run the below commands
```sh

#step 1 go to desired location For Example (cd 'C:\Users\Waleed\Desktop\Data Processing')
cd 'enter your desired locations'

#step 2 Create Directory
mkdir DPA-Project

#step 3 Go in the Directory
cd DPA-Project
```



## 2. We will clone the github repository using the commands mentioned below on the terminal or PowerShell
```sh
#step 1 Clone the repository
git clone https://github.com/waleedm96/DPA-Cybersecurity-Analysis.git

#step 2 move into the repository
cd DPA-Cybersecurity-Analysis
```




## 3. We will start the project by running docker command it will build our container

```sh
#Step 1: build the container as we are runing it the first time
docker compose up --build -d
```

Wait for the build to finish. Docker provides Python, Spark 4.2.0, Jupyter and the required libraries. It will take sometime to complete




## 4. Open Jupyter via two options available

**Option 1: directly run the below command to go directly to container**

Open [JupyterLab](http://127.0.0.1:8888/lab?token=sentinel-local).

**Option 2: Run the below mentioned command in browser and type the token manually**
 
 `http://127.0.0.1:8888/lab`

Enter the below token after opening the link  
```text
sentinel-local
```


## 5. Choose the dataset and parameters how you want to run the code

These settings are present in the first cell of our jupiter code

**Option1: Included subset no need to download the dataset**

```python
USE_SUBSET = True
DOWNLOAD_DATA = False
```
This uses about one million uncleaned network traffic records and full IANA Service and Port Data. Use it to evaluate the project quickly.



**Option2: Using Full datasets but need to download it before processing**

```python
USE_SUBSET = False
DOWNLOAD_DATA = True
```
This downloads all ten original traffic CSVs and IANA. The original traffic files need about 6.89 GB, plus space for Parquet and temporary files. Download time depends on the connection almost 30-40 mins. Interrupted downloads are retried and resumed when the server supports it and it using the code present in the `/downloaders` folder.

`There are separate bash and powerShell script to download the directly also they are present in /downloaders folder`



**Option3: Full datasets already downloaded:**

```python
USE_SUBSET = False
DOWNLOAD_DATA = False
```
The full dataset files must be in `data/Dataset Network Traffic/` and `data/Dataset Service and Port/`.



## 6. Runing the Code after setting the Parameters

Select **Kernel -> Restart Kernel and Run All Cells**, then wait for the results and charts. our we can run all the cell individually

we have repeat this after changing the dataset options. Use the subset to check the project and the full data for final results. The subset includes dirty records, so its percentages differ from the full dataset.




## 7. Results

1. So our Subset results are saved in `reports/subset/`. Full dataset results are saved in `reports/`.
2. Inside the selected results folder, `cleaning/original/` contains the cleaning log, `analysis/`  contains the result tables, and `charts/` contains the graphs that we make for analysis.
3. Parquet files are saved in `data/parquet/subset/` for the subset of data  and `data/parquet/` for full data.
4. Source CSVs stay unchanged. Running the same mode again replaces its generated results.



## 8. Stop Spark

Last cell contain code to stop the spark, run the command to stop it



## 9. Stop the project

Save your notebook first then run the commands mentioned below

```sh
docker compose down
```



## 10. If you want to rerun (optional)

Your files remain saved. To start again, run `docker compose up -d` and reopen Jupyter.
If port 8888 is already in use, stop the other application or container using it.
We can change Spark settings present  in `config/spark-defaults.conf` the defaults use two cores and 4 GB of driver memory.



## 11. Reading about set source and licence

Dataset sources, licence terms and download details are in [data/README.md](data/README.md).


---

# Part 2: Velocity (Streaming)

The Part 2 notebook is `notebooks/DPA_Velocity_Part2.ipynb`. It answers these questions:

1. Can those patterns be detected as network traffic arrives in real time?
2. How do different streaming time windows affect detection delay and alert quality?

```text
CIC-DDoS2019 CSV -> scripts/stream_producer.py -> Kafka (network-events)
    -> Spark: parse, clean, deduplicate, join Part 1 tables, event-time windows -> Parquet
```

Everything needed for the subset run is in the repository. You do not have to run Part 1 first.

## 1. Start Kafka and Jupyter

```sh
docker compose up --build -d
docker compose ps
```

`sentinel-kafka` must be healthy. `sentinel-kafka-init` creates the topic and then stops, which is normal. Docker should have about 8 GB of memory. Shut down the Part 1 notebook kernel before starting Part 2.

## 2. Run the streaming notebook

Open `notebooks/DPA_Velocity_Part2.ipynb` in [JupyterLab](http://127.0.0.1:8888/lab?token=sentinel-local) and set `USE_SUBSET = True` in the first code cell, then select **Kernel -> Restart Kernel and Run All Cells**. The subset takes about 10 to 15 minutes.

The saved notebook shows our full data results, so it has `USE_SUBSET = False`. The full files are not in the repository.

The notebook starts the producer, stops and restarts the queries from their checkpoints, checks that no message was lost or repeated, tests four watermarks and prints the results.

- `USE_SUBSET = True` replays the recorded sample in `data/streaming_subset/` (more than four hours of event time).
- `USE_SUBSET = False` replays the full files. Set `DOWNLOAD_DATA = True` if they are missing (about 6.2 GB). The full run took us about two hours and needs about 20 GB of free space. The alert limits are adjusted automatically.

Results, charts, rejected records and checkpoints are saved in `streaming/run_subset/` or `streaming/run_full/`.

## 3. Run the producer by hand (optional)

The notebook already does this. These commands are useful to look at the stream yourself.

```sh
# Replay the sample once, one hour of data per minute
docker compose exec jupyter python scripts/stream_producer.py --once

# Two hours per minute, with late, repeated and bad messages
docker compose exec jupyter python scripts/stream_producer.py --once --speed 120 --late-prob 0.05 --max-lateness 60 --duplicate-prob 0.01 --malformed-prob 0.005

# Replay in real time, repeating until Ctrl-C
docker compose exec jupyter python scripts/stream_producer.py --speed 1

# Print five events without Kafka
docker compose exec jupyter python scripts/stream_producer.py --dry-run --limit 5
```

The source is a recorded dataset, not a live API, so the producer always replays. `--speed` is the number of event-time seconds sent per real second, and the original timestamps are never changed. Do not run the producer by hand while the notebook is running, because both use the same topic.

## 4. Tables from Part 1

- `data/part1_traffic_baseline/`: median and 95th percentile packet rate of normal Part 1 traffic, per protocol.
- `data/part1_service_lookup/`: IANA service name per port and protocol.

To build the baseline again after a full Part 1 run:

```sh
docker compose exec jupyter python scripts/create_part1_baseline.py
```
