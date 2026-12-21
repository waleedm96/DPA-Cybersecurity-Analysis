# DPA

# Sentinal Network Intrusion Analysis

We analyze network traffic with Apache Spark to answer this question:

> How can network traffic analysis help distinguish attacks from normal activity, detect suspicious patterns as traffic arrives, and identify important hosts in network attacks?

The project has three parts. Open the instructions of the part you want to run and follow the steps:

| Part | What we do | Instructions | Notebook |
|---|---|---|---|
| **Part 1: Volume** | Clean recorded traffic, join it with IANA service names and compare normal traffic with attacks | **[README_Part1.md](README_Part1.md)** | [DPA_Volume_Part1.ipynb](notebooks/DPA_Volume_Part1.ipynb) |
| **Part 2: Velocity** | Replay traffic through Kafka and detect attacks with Spark Structured Streaming | **[README_Part2.md](README_Part2.md)** | [DPA_Velocity_Part2.ipynb](notebooks/DPA_Velocity_Part2.ipynb) |
| **Part 3: Variety** | Build a graph of hosts with GraphFrames and find the important hosts of an attack | **[README_Part3.md](README_Part3.md)** | [DPA_Variety_Part3.ipynb](notebooks/DPA_Variety_Part3.ipynb) |

All parts run in Docker and include a sample, so you can try them without downloading the full datasets. You can run Part 2 without running Part 1 first. Part 3 is built from the Part 1 tables, so run Part 1 first.

## Project folders

| Folder | Content |
|---|---|
| `notebooks/` | The notebooks of the three parts |
| `scripts/` | The Kafka producer, the Part 3 graph code and small helper scripts |
| `downloaders/` | Scripts to download the full datasets |
| `data/` | The included samples and tables. The full datasets are also saved here |
| `config/` | Spark settings |
| `reports/` | Part 1 results, created when you run the notebook |
| `streaming/` | Part 2 results, created when you run the notebook |
| `graph/` | Part 3 results, created when you run the notebook |

## Start a notebook

| Part | Compose command | JupyterLab |
|---|---|---|
| Volume | `docker compose up --build -d volume` | [localhost:8888](http://127.0.0.1:8888/lab/tree/notebooks/DPA_Volume_Part1.ipynb) |
| Velocity | `docker compose up --build -d velocity` | [localhost:8889](http://127.0.0.1:8889/lab/tree/notebooks/DPA_Velocity_Part2.ipynb) |
| Variety | `docker compose up --build -d variety` | [localhost:8890](http://127.0.0.1:8890/lab/tree/notebooks/DPA_Variety_Part3.ipynb) |

Velocity starts Kafka and initializes its topic automatically. Notebook edits and generated results are saved in the project folders on your computer. Each notebook image shares the same Spark/Jupyter base and packages its own scripts and connectors. To bring down all three parts, run `docker compose --profile "*" down`.

If the old combined `sentinel-jupyter` stack is still running, save your notebooks and run `docker compose --profile "*" down --remove-orphans` before starting the new services. This removes the old containers and ends their running notebook sessions and Kafka replay.

Dataset sources and licences are in [data/README.md](data/README.md).
