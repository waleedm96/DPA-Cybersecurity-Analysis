# Part 3: Variety (Graphs)

[Main README](README.md) | [Part 1 instructions](README_Part1.md) | [Part 2 instructions](README_Part2.md)

The Part 3 notebook is `notebooks/DPA_Variety_Part3.ipynb`. Its code is in `scripts/build_graph.py`, and the charts are made by `scripts/graph_charts.py`.

We turn the Part 1 traffic into a graph of hosts with GraphFrames: each host (IP address) is a vertex and each pair of hosts that sent flows to each other is an edge, weighted by the number of flows. We answer these questions below:

### 1. Which hosts are structurally important during the DDoS attack, and are they the attacking and attacked hosts?
### 2. How do host communication relationships change between a normal period and the attack period?
#
Only the Part 1 file of 20 February 2018 has IP addresses, so the graph covers that day. Its attack is a DDoS-LOIC-HTTP attack by 10 outside hosts on one internal server.

#
# Pre Requisites
1. Git
2. Docker
3. Docker Compose should already be installed.
4. Keep Docker running.
5. Docker should have about 8 GB of memory.
6. **The Part 1 notebook must have been run first, with the same dataset option.** The graph is built from the Part 1 Parquet tables, which are not in the repository.
7. There should be at least 1 GB of free space for the sample, or 3 GB for the full data, on top of the Part 1 files.

## Note
We are providing the terminal commands below, they work both in Windows PowerShell and Linux Terminal. Python, Spark and GraphFrames run inside Docker, so there is no need to install them.


# Step by Step Process to Run Our Code

## 1. Get the project and run Part 1
If you already ran Part 1, open its folder in the terminal and go directly to step 2.

Otherwise follow steps 1 to 6 of [README_Part1.md](README_Part1.md). Use the same option in Part 1 and Part 3:

1. `USE_SUBSET = True` in Part 1 creates `data/parquet/subset/`, used by the Part 3 sample.
2. `USE_SUBSET = False` in Part 1 creates `data/parquet/`, used by the Part 3 full data.



## 2. Start the project by running the docker commands
```sh
#step 1 build and start the containers
docker compose up --build -d

#step 2 check the containers
docker compose ps -a
```

**Run `--build` again even if you built the project for Part 1 or Part 2.** The image now also downloads GraphFrames 0.12.3 for Spark 4 (`io.graphframes:graphframes-spark4_2.13` and the Python package `graphframes-py`), so the notebook does not download it at every run. This takes less than a minute after the first build.

`sentinel-jupyter` should be **Up**. Part 3 does not use Kafka, so the state of `sentinel-kafka` does not matter here.



## 3. Open Jupyter via two options available

**Option 1: directly open the Part 3 notebook**

Open [DPA_Variety_Part3.ipynb in JupyterLab](http://127.0.0.1:8888/lab/tree/notebooks/DPA_Variety_Part3.ipynb?token=sentinel-local).

**Option 2: open the link below in the browser and type the token manually**

`http://127.0.0.1:8888/lab`

Enter the below token after opening the link, then open `notebooks/DPA_Variety_Part3.ipynb` from the file list on the left
```text
sentinel-local
```

If the Part 1 or Part 2 notebook is open, select **Kernel -> Shut Down Kernel** in it first, so there is enough memory.



## 4. Choose the dataset and parameters how you want to run the code

These settings are present at the top of the first code cell of our notebook.

**Important: the saved notebook shows our full data results, but it is set to `USE_SUBSET = True`, so Run All uses the sample. Set it to `False` for the full data.**

**Option 1: Part 1 sample (recommended)**

```python
USE_SUBSET = True
REBUILD_GRAPH = True
```
This uses the 100,394 flows with IP addresses of the Part 1 sample. It takes about 6 to 7 minutes.



**Option 2: Full Part 1 data**

```python
USE_SUBSET = False
REBUILD_GRAPH = True
```
This uses the 7,948,748 flows of 20 February 2018. It took us about 17 minutes, most of it to build the graph.



**Option 3: Graph already built**

```python
REBUILD_GRAPH = False
```
This reads the graph saved by the last run of the same dataset option and skips the building of the graph.



## 5. Running the code after setting the parameters

Select **Kernel -> Restart Kernel and Run All Cells** and confirm with **Restart**, then wait for the results.

1. Notebook steps 1 to 2 read the settings and clean the flows with the Part 1 rules.
2. Notebook steps 3 to 8 build the vertices and the edges, measure the graph, clean its structure, drop the weak edges and repair the labels with two data quality rules.
3. Notebook steps 9 to 11 explore the graph (degrees, components, motifs), compare PageRank with and without weights, and compare a normal period with the attack period.
4. Notebook step 12 links the results with Parts 1 and 2. The answers are in step 13, at the end of the notebook.

**Notebook step 2 runs for a few minutes without printing much, this is normal. A cell with `[*]` is still running.**

The graph can also be built without the notebook:

```sh
#sample
docker compose exec -u jovyan jupyter python scripts/build_graph.py --subset

#full data
docker compose exec -u jovyan jupyter python scripts/build_graph.py
```



## 6. Results

1. Sample results are saved in `graph/run_subset/`. Full dataset results are saved in `graph/run_full/`.
2. `cleaning_report.csv` shows how many flows, vertices and edges each cleaning step removed or changed, and why.
3. The graphs are saved as Parquet, one folder for vertices and one for edges at each stage: `vertices`/`edges` (built), `clean_` (structure cleaned), `strong_` (no weak edges) and `final_` (labels repaired, used for the analysis).
4. `flows/` contains the cleaned flows and `repaired_flows/` the same flows after the data quality rules, with the old label in `original_label`.
5. `charts/` contains the two charts of notebook step 13: `important_hosts.png` and `periods.png`.
6. The Part 1 Parquet files stay unchanged. Running the same dataset again replaces its results.

**How to check that it worked:** with the sample the notebook builds a final graph of 1,285 vertices and 6,298 edges, Rule 1 repairs 13 flows and Rule 2 repairs 16 flows, and both rules have 0 violations after the repair.



## 7. Stop Spark

The last cell contains the code to stop Spark. It runs with all the other cells and prints `Spark stopped.`



## 8. Stop the project

Save your notebook first, then run the command mentioned below

```sh
docker compose down
```



## 9. Tables used from Parts 1 and 2

1. `data/parquet/raw/traffic/` (or `data/parquet/subset/raw/traffic/`) is the Part 1 raw table. It is the only Part 1 table that still has the IP addresses.
2. `data/part1_service_lookup/` contains the IANA service names, used for the main service of each edge.
3. `data/part1_traffic_baseline/` contains the packet rates of normal Part 1 traffic. A flow is suspicious, as in the Part 2 alerts, when its packet rate is above the normal 95th percentile.

The last two tables are already in the repository.



## 10. Common problems

1. `... /raw/traffic is missing. Run the Part 1 notebook first.`: run Part 1 with the same `USE_SUBSET` option.
2. `No saved graph yet. Set REBUILD_GRAPH = True.`: the graph of this dataset option was never built.
3. The first cell downloads GraphFrames or fails with `graphframes` not found: the image is old. Run `docker compose up --build -d` again.
4. `Cannot connect to the Docker daemon` or `error during connect`: Docker is not running. Start it and try again.
5. `port is already allocated` or `Ports are not available`: another application uses port 8888. Stop it and run `docker compose up -d` again.
6. The kernel dies or everything is very slow: shut down the other notebooks and give Docker about 8 GB of memory.

