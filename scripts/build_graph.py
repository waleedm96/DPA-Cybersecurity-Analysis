"""Build the Part 3 host graph from the Part 1 tables.

Vertices are hosts (IP addresses) and edges are hosts that sent flows to each other.
Only the Part 1 file of 20 February 2018 has IP addresses, so the graph covers that day.
"""

import argparse
import csv
import os
from pathlib import Path

from pyspark import StorageLevel
from pyspark.sql import SparkSession, functions as F

PROJECT_FOLDER = Path(__file__).resolve().parents[1]
GRAPHFRAMES_PACKAGE = "io.graphframes:graphframes-spark4_2.13:0.12.3"

# The same research columns as the Part 1 cleaning, plus the host columns.
NUMERIC_COLUMNS = ["dst_port", "protocol", "flow_duration", "tot_fwd_pkts", "tot_bwd_pkts",
                   "totlen_fwd_pkts", "totlen_bwd_pkts", "flow_byts_s", "flow_pkts_s"]
HOST_COLUMNS = ["flow_id", "src_ip", "src_port", "dst_ip"]
FLOW_COLUMNS = HOST_COLUMNS + NUMERIC_COLUMNS + ["timestamp", "label", "source_file"]

# The victim network of the dataset (an AWS network). All other addresses are outside hosts.
INTERNAL_NETWORK = "172.31."

# Weak edges: a pair of hosts with a single flow is one contact, not a relation (see Part 8).
MIN_EDGE_FLOWS = 2

# Labels used by the data quality rules (see Part 9).
HTTP_ATTACK = "DDoS attacks-LOIC-HTTP"
UDP_ATTACK = "DDoS attacks-LOIC-UDP"

# Periods of the same length (65 minutes) for Part 12. The attack period is the documented
# DDoS-LOIC-HTTP time; the first normal period is the hour before it, the second one is in the afternoon.
PERIODS = {"normal (09:00-10:05)": ("2018-02-20 09:00:00", "2018-02-20 10:05:00"),
           "attack (10:12-11:17)": ("2018-02-20 10:12:00", "2018-02-20 11:17:00"),
           "normal (14:00-15:05)": ("2018-02-20 14:00:00", "2018-02-20 15:05:00")}


def start_spark(app_name="DPA-Graph"):
    builder = SparkSession.builder.appName(app_name).config("spark.sql.shuffle.partitions", "16")
    if os.getenv("GRAPHFRAMES_PREINSTALLED") != "1":
        builder.config("spark.jars.packages", GRAPHFRAMES_PACKAGE)
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def output_folder(use_subset):
    return PROJECT_FOLDER / "graph" / ("run_subset" if use_subset else "run_full")


class Audit:
    """Save how many rows each step removes or changes, like the Part 1 cleaning audit."""

    def __init__(self):
        self.rows = []

    def step(self, table, step, before, after, reason, modified=0):
        self.rows.append((table, step, before, before - after, modified, after, reason))
        print(f"{table} | {step}: {before:,} -> {after:,}; removed {before - after:,}; modified {modified:,}")
        return after

    def save(self, path):
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["table", "step", "input", "removed", "modified", "output", "reason"])
            writer.writerows(self.rows)


def clean_flows(spark, use_subset, audit):
    """Read the Part 1 raw table and clean the flows that have IP addresses with the Part 1 rules."""
    parquet = PROJECT_FOLDER / "data" / "parquet"
    raw_folder = (parquet / "subset" if use_subset else parquet) / "raw" / "traffic"
    if not raw_folder.is_dir():
        raise FileNotFoundError(f"{raw_folder} is missing. Run the Part 1 notebook first.")

    raw = spark.read.parquet(str(raw_folder))
    flows = raw.filter(F.col("src_ip").isNotNull() | F.col("dst_ip").isNotNull())
    count = audit.step("flows", "Rows with IP addresses", raw.count(), flows.count(),
                       "Only the 20 February file has source and destination IPs")

    # Part 1 rule 1: rows that did not match the CSV schema.
    flows = flows.filter(F.col("_corrupt_record").isNull()).drop("_corrupt_record")
    count = audit.step("flows", "Malformed records", count, flows.count(),
                       "Same as Part 1: rows that did not match the schema")

    # Part 1 rule 2: exact duplicates, compared on all source columns before selecting columns.
    flows = flows.dropDuplicates().select(*FLOW_COLUMNS).persist(StorageLevel.DISK_ONLY)
    count = audit.step("flows", "Duplicate records", count, flows.count(),
                       "Same as Part 1: keep one copy of identical source rows")

    # Part 1 rule 3: trim text and turn blank text into null.
    text_columns = ["src_ip", "dst_ip", "label", "timestamp", "flow_id"]
    needs_change = F.lit(False)
    for column in text_columns:
        needs_change = needs_change | (F.col(column) != F.trim(column)) | (F.trim(column) == "")
    changed = flows.filter(needs_change).count()
    for column in text_columns:
        flows = flows.withColumn(column, F.when(F.trim(column) != "", F.trim(column)))
    audit.step("flows", "Normalize text", count, count, "Same as Part 1: trim text, blank text becomes null", changed)

    # Part 1 rule 4: missing required values. A flow without both hosts cannot be an edge.
    required = HOST_COLUMNS + NUMERIC_COLUMNS + ["timestamp", "label"]
    flows = flows.na.drop(subset=required)
    count = audit.step("flows", "Missing required values", count, flows.count(),
                       "Same as Part 1, plus both IP addresses are required for an edge")

    # Part 1 rule 5: infinite measurements.
    finite = F.lit(True)
    for column in NUMERIC_COLUMNS:
        finite = finite & (F.abs(F.col(column).cast("double")) != F.lit(float("inf")))
    flows = flows.filter(finite)
    count = audit.step("flows", "Infinite measurements", count, flows.count(), "Same as Part 1")

    # Part 1 rule 6: impossible values. The source port is checked like the destination port.
    valid = (F.col("dst_port").between(0, 65535) & F.col("src_port").between(0, 65535)
             & F.col("protocol").between(0, 255))
    for column in ["flow_duration", "tot_fwd_pkts", "tot_bwd_pkts", "totlen_fwd_pkts", "totlen_bwd_pkts",
                   "flow_byts_s", "flow_pkts_s"]:
        valid = valid & (F.col(column) >= 0)
    valid = valid & ((F.col("tot_fwd_pkts") > 0) | (F.col("totlen_fwd_pkts") == 0))
    valid = valid & ((F.col("tot_bwd_pkts") > 0) | (F.col("totlen_bwd_pkts") == 0))
    flows = flows.filter(valid)
    count = audit.step("flows", "Impossible measurements or codes", count, flows.count(),
                       "Same as Part 1, plus the source port range")

    # Part 1 rule 7: timestamps. The files use a 12-hour clock without AM or PM.
    # Traffic runs from 08:00 to about 18:00, so the hours 01 to 07 are afternoon hours.
    clock = F.coalesce(F.try_to_timestamp("timestamp", F.lit("dd/MM/yyyy HH:mm:ss")),
                       F.try_to_timestamp("timestamp", F.lit("dd/MM/yyyy HH:mm:ss.SSSSSS")))
    flows = flows.withColumn("clock_time", clock)
    afternoon = F.hour("clock_time") < 8
    changed = flows.filter(afternoon).count()
    flows = (flows.withColumn("event_time", F.when(afternoon, F.col("clock_time") + F.expr("INTERVAL 12 HOURS"))
                              .otherwise(F.col("clock_time")))
             .filter(F.col("event_time").isNotNull()
                     & (F.to_date("event_time") == F.lit("2018-02-20").cast("date")))
             .drop("clock_time", "timestamp"))
    count = audit.step("flows", "Parse timestamps (12-hour clock)", count, flows.count(),
                       "Same date check as Part 1; hours 01-07 are afternoon hours (+12 h)", changed)

    # Same protocol names as Part 1, then the two Part 1 tables.
    flows = flows.withColumn("transport_protocol",
                             F.when(F.col("protocol") == 6, "tcp").when(F.col("protocol") == 17, "udp"))
    services = (spark.read.parquet(str(PROJECT_FOLDER / "data" / "part1_service_lookup"))
                .withColumnRenamed("port_number", "dst_port"))
    baseline = (spark.read.parquet(str(PROJECT_FOLDER / "data" / "part1_traffic_baseline"))
                .select("transport_protocol", "normal_p95_packet_rate"))
    flows = (flows.join(F.broadcast(services), ["dst_port", "transport_protocol"], "left")
             .join(F.broadcast(baseline), "transport_protocol", "left")
             .withColumn("is_attack", F.col("label") != "Benign")
             # Same rule as the Part 2 alerts: faster than 95% of normal Part 1 traffic.
             .withColumn("is_suspicious", F.coalesce(F.col("flow_pkts_s") > F.col("normal_p95_packet_rate"),
                                                     F.lit(False)))
             .drop("normal_p95_packet_rate"))
    return flows


def build_vertices(flows):
    """One row per host. Attack counts come from the labels and are only used to check results."""
    sent = (flows.groupBy(F.col("src_ip").alias("id"))
            .agg(F.count("*").alias("flows_sent"),
                 F.sum(F.col("is_attack").cast("int")).alias("attack_flows_sent"),
                 F.sum(F.col("is_suspicious").cast("int")).alias("suspicious_flows_sent"),
                 F.min("event_time").alias("first_sent"), F.max("event_time").alias("last_sent")))
    received = (flows.groupBy(F.col("dst_ip").alias("id"))
                .agg(F.count("*").alias("flows_received"),
                     F.sum(F.col("is_attack").cast("int")).alias("attack_flows_received"),
                     F.sum(F.col("is_suspicious").cast("int")).alias("suspicious_flows_received"),
                     F.countDistinct("dst_port").alias("ports_received"),
                     F.min("event_time").alias("first_received"), F.max("event_time").alias("last_received")))
    counts = ["flows_sent", "attack_flows_sent", "suspicious_flows_sent",
              "flows_received", "attack_flows_received", "suspicious_flows_received", "ports_received"]
    return (sent.join(received, "id", "full_outer")
            .fillna(0, subset=counts)
            .withColumn("host_type", F.when(F.col("id").startswith(INTERNAL_NETWORK), "internal")
                        .otherwise("external"))
            .withColumn("first_seen", F.least("first_sent", "first_received"))
            .withColumn("last_seen", F.greatest("last_sent", "last_received"))
            .select("id", "host_type", *counts, "first_seen", "last_seen"))


def build_edges(flows, start=None, end=None):
    """One directed edge per (source host, destination host), weighted by the number of flows.

    All flows between the same two hosts are added together. start and end select a time period.
    """
    if start is not None:
        flows = flows.filter(F.col("event_time") >= F.lit(start).cast("timestamp"))
    if end is not None:
        flows = flows.filter(F.col("event_time") < F.lit(end).cast("timestamp"))
    return (flows.groupBy(F.col("src_ip").alias("src"), F.col("dst_ip").alias("dst"))
            .agg(F.count("*").alias("flows"),
                 F.sum(F.col("tot_fwd_pkts") + F.col("tot_bwd_pkts")).alias("packets"),
                 F.sum(F.col("totlen_fwd_pkts") + F.col("totlen_bwd_pkts")).alias("bytes"),
                 F.sum(F.col("is_attack").cast("int")).alias("attack_flows"),
                 F.sum(F.col("is_suspicious").cast("int")).alias("suspicious_flows"),
                 F.countDistinct("dst_port").alias("ports"),
                 F.mode("dst_port").alias("main_port"),
                 F.mode("service_name").alias("main_service"),
                 F.min("event_time").alias("first_seen"),
                 F.max("event_time").alias("last_seen"),
                 # Attack label and protocol of the attack flows, for example "DDoS attacks-LOIC-HTTP/tcp".
                 F.array_sort(F.collect_set(F.when(F.col("is_attack"),
                                                   F.concat_ws("/", "label", "transport_protocol"))))
                 .alias("attack_types"))
            .withColumn("relationship", F.lit("sends_flows")))


def make_graph(vertices, edges):
    from graphframes import GraphFrame
    return GraphFrame(vertices, edges)


def structural_cleaning(vertices, edges, flow_count, audit, min_component_size=3):
    """Check the structural problems of the assignment and count what each step removes."""
    v, e = vertices.count(), edges.count()

    # Dangling edges: the source or destination is not a vertex.
    ids = vertices.select("id")
    edges = (edges.join(ids.withColumnRenamed("id", "src"), "src", "left_semi")
             .join(ids.withColumnRenamed("id", "dst"), "dst", "left_semi"))
    e = audit.step("edges", "Dangling edges", e, edges.count(), "Both ends must be vertices")

    # Self-loops: a host sending to itself is not a relation between two hosts.
    edges = edges.filter(F.col("src") != F.col("dst"))
    e = audit.step("edges", "Self-loops", e, edges.count(), "Dropped: a host talking to itself is not a link")

    # Duplicate edges: the same (src, dst) twice. Parallel flows were already added into one edge.
    edges = edges.dropDuplicates(["src", "dst"])
    parallel = edges.filter(F.col("flows") > 1).count()
    e = audit.step("edges", "Duplicate and parallel edges", e, edges.count(),
                   f"Duplicates dropped; {flow_count:,} flows were added into one edge per pair", parallel)

    # Isolated vertices: hosts left without any edge.
    linked = edges.select(F.col("src").alias("id")).union(edges.select(F.col("dst").alias("id"))).distinct()
    vertices = vertices.join(linked, "id", "left_semi")
    v = audit.step("vertices", "Isolated vertices", v, vertices.count(), "Dropped: a host without edges")

    # Very small components: checked with connected components (directions ignored).
    components = make_graph(vertices, edges).connectedComponents()
    sizes = components.groupBy("component").agg(F.count("*").alias("size"))
    keep = components.join(sizes.filter(F.col("size") >= min_component_size), "component").select("id")
    vertices = vertices.join(keep, "id", "left_semi")
    edges = edges.join(keep.withColumnRenamed("id", "src"), "src", "left_semi")
    v = audit.step("vertices", f"Components smaller than {min_component_size} hosts", v, vertices.count(),
                   "Dropped: the only one is 8.6.0.1-8.0.6.4, ARP frames (protocol 0, no bytes), not IP hosts")
    e = audit.step("edges", f"Components smaller than {min_component_size} hosts", e, edges.count(),
                   "The edge of the dropped component")
    return vertices, edges


def threshold_table(graph, thresholds=(1, 2, 3, 5, 10)):
    """What each minimum number of flows per edge would keep."""
    edges = graph.edges.cache()
    total = edges.agg(F.sum("flows"), F.sum("suspicious_flows")).first()
    rows = []
    for minimum in thresholds:
        kept = edges.filter(F.col("flows") >= minimum)
        hosts = kept.select(F.col("src").alias("id")).union(kept.select(F.col("dst").alias("id"))).distinct()
        kept_vertices = graph.vertices.join(hosts, "id", "left_semi")
        sums = kept.agg(F.sum("flows"), F.sum("suspicious_flows")).first()
        components = make_graph(kept_vertices, kept).connectedComponents().select("component").distinct().count()
        rows.append({"min_flows": minimum, "edges": kept.count(), "hosts": kept_vertices.count(),
                     "internal_hosts": kept_vertices.filter(F.col("host_type") == "internal").count(),
                     "flows_kept_%": round(100 * sums[0] / total[0], 2),
                     "suspicious_kept_%": round(100 * (sums[1] or 0) / total[1], 2),
                     "attack_edges": kept.filter(F.col("attack_flows") > 0).count(),
                     "components": components})
    edges.unpersist()
    return rows


def drop_weak_edges(vertices, edges, audit, min_flows=MIN_EDGE_FLOWS):
    """Keep the edges with at least min_flows flows, then drop the hosts left without edges."""
    e, v = edges.count(), vertices.count()
    edges = edges.filter(F.col("flows") >= min_flows)
    audit.step("edges", f"Weak edges (fewer than {min_flows} flows)", e, edges.count(),
               "Dropped: a single flow between two hosts is one contact, not a relation")
    linked = edges.select(F.col("src").alias("id")).union(edges.select(F.col("dst").alias("id"))).distinct()
    vertices = vertices.join(linked, "id", "left_semi")
    audit.step("vertices", "Hosts left without edges", v, vertices.count(), "Dropped: only weak edges")
    return vertices, edges


def rule1_violations(graph):
    """Rule 1. Pattern (a)-[e]->(b): if e has HTTP attack flows, they use TCP (HTTP runs over TCP)."""
    return (graph.find("(a)-[e]->(b)")
            .filter(F.array_contains("e.attack_types", f"{HTTP_ATTACK}/udp"))
            .select(F.col("a.id").alias("src"), F.col("b.id").alias("dst"),
                    F.col("e.flows").alias("flows"), F.col("e.attack_types").alias("attack_types")))


def rule2_violations(graph):
    """Rule 2. Pattern (a)-[e1]->(b); (b)-[e2]->(a): if e1 is an attack, the replies on e2 have its label.

    This gives the candidate pairs; reply_flows then keeps the flows of e2 sent during the attack.
    """
    return (graph.find("(a)-[e1]->(b); (b)-[e2]->(a)")
            .filter((F.size("e1.attack_types") > 0) & (F.col("e2.attack_flows") < F.col("e2.flows")))
            .select(F.col("a.id").alias("src"), F.col("b.id").alias("dst"),
                    F.col("e1.attack_types").alias("attack_types"),
                    F.col("e2.flows").alias("reply_flows"), F.col("e2.attack_flows").alias("reply_attack_flows")))


def reply_flows(flows, pairs):
    """Benign flows sent back on (b)->(a), with the same protocol and during the attack on b.

    The time of the attack is taken over all attackers of b, because a sample keeps only a few
    attack flows of each pair.
    """
    pairs = pairs.selectExpr("src AS src_ip", "dst AS dst_ip")
    attacked = (flows.filter("is_attack").join(F.broadcast(pairs), ["src_ip", "dst_ip"], "left_semi")
                .groupBy("dst_ip", "transport_protocol")
                .agg(F.mode("label").alias("attack_label"), F.min("event_time").alias("attack_start"),
                     F.max("event_time").alias("attack_end")))
    replies = (pairs.join(attacked, "dst_ip")                     # (attacker, victim) with the attack times
               .selectExpr("dst_ip AS src_ip", "src_ip AS dst_ip", "transport_protocol", "attack_label",
                           "attack_start", "attack_end"))
    return (flows.filter(~F.col("is_attack"))
            .join(F.broadcast(replies), ["src_ip", "dst_ip", "transport_protocol"])
            .filter(F.col("event_time").between(F.col("attack_start"), F.col("attack_end"))))


def repair_labels(flows, graph, audit):
    """Find the flows that break the two rules with motifs on the graph and give them the right label."""
    flows = flows.withColumn("original_label", F.col("label"))
    count = flows.count()

    # Rule 1: the UDP flows labelled as the HTTP attack are the documented LOIC-UDP attack (13:13-13:32).
    pairs = rule1_violations(graph).select("src", "dst").withColumn("rule1", F.lit(True))
    fix = (F.coalesce(F.col("rule1"), F.lit(False)) & (F.col("label") == HTTP_ATTACK)
           & (F.col("transport_protocol") == "udp"))
    flows = (flows.join(F.broadcast(pairs.withColumnRenamed("src", "src_ip").withColumnRenamed("dst", "dst_ip")),
                        ["src_ip", "dst_ip"], "left")
             .withColumn("label", F.when(fix, F.lit(UDP_ATTACK)).otherwise(F.col("label"))).drop("rule1"))
    changed = flows.filter(F.col("label") != F.col("original_label")).count()
    audit.step("flows", "Rule 1: HTTP attack flows use TCP", count, count,
               "UDP flows labelled LOIC-HTTP get the LOIC-UDP label", changed)

    # Rule 2: the replies of the victim to the attackers were labelled Benign.
    pairs = rule2_violations(graph).select("src", "dst")
    replies = (reply_flows(flows, pairs).select("src_ip", "dst_ip", "flow_id", "event_time", "attack_label")
               .dropDuplicates(["src_ip", "dst_ip", "flow_id", "event_time"]).withColumn("rule2", F.lit(True)))
    flows = (flows.join(replies, ["src_ip", "dst_ip", "flow_id", "event_time"], "left")
             .withColumn("label", F.when(F.col("rule2") & (F.col("label") == "Benign"), F.col("attack_label"))
                         .otherwise(F.col("label")))
             .drop("rule2", "attack_label")
             .withColumn("is_attack", F.col("label") != "Benign"))
    changed_now = flows.filter(F.col("label") != F.col("original_label")).count()
    audit.step("flows", "Rule 2: replies to an attack have its label", count, flows.count(),
               "Benign flows sent back to the attackers during the attack get the attack label", changed_now - changed)
    return flows


def degree_table(graph):
    """Number of links (degree) and number of flows (weighted degree) of each host."""
    flows_in = graph.edges.groupBy(F.col("dst").alias("id")).agg(F.sum("flows").alias("flows_in"))
    flows_out = graph.edges.groupBy(F.col("src").alias("id")).agg(F.sum("flows").alias("flows_out"))
    return (graph.vertices.select("id", "host_type", "attack_flows_sent", "attack_flows_received")
            .join(graph.inDegrees, "id", "left").join(graph.outDegrees, "id", "left")
            .join(flows_in, "id", "left").join(flows_out, "id", "left")
            .fillna(0, subset=["inDegree", "outDegree", "flows_in", "flows_out"]))


def heavy_graph(graph, quantile=0.999):
    """The heaviest edges only (top 0.1% by flows), so motifs stay small around hubs."""
    threshold = graph.edges.approxQuantile("flows", [quantile], 0.0)[0]
    return threshold, make_graph(graph.vertices, graph.edges.filter(F.col("flows") >= threshold))


def fan_in(graph):
    """Motif (a)-[e1]->(c); (b)-[e2]->(c): several hosts sending to the same host."""
    pairs = (graph.find("(a)-[e1]->(c); (b)-[e2]->(c)").filter("a.id < b.id")
             .groupBy(F.col("c.id").alias("id"), F.col("c.host_type").alias("host_type"))
             .agg(F.count("*").alias("sender_pairs"),
                  F.sum(((F.col("a.host_type") == "external") & (F.col("b.host_type") == "external")).cast("int"))
                  .alias("external_pairs")))
    senders = graph.edges.groupBy(F.col("dst").alias("id")).agg(F.count("*").alias("senders"),
                                                               F.sum("flows").alias("flows"),
                                                               F.sum("attack_flows").alias("attack_flows"))
    return pairs.join(senders, "id").orderBy(F.desc("senders"))


def reciprocal_pairs(graph):
    """Motif (a)-[e1]->(b); (b)-[e2]->(a): two hosts that both send flows to each other."""
    return graph.find("(a)-[e1]->(b); (b)-[e2]->(a)").filter("a.id < b.id")


def weighted_pagerank(graph, weight="flows", reset=0.15, iterations=10, reverse=False):
    """PageRank where a host gives its rank to its destinations in proportion to the edge weight.

    GraphFrames pageRank ignores edge weights, so we write the power iteration with DataFrames.
    weight=None gives every edge the same weight (normal PageRank). reverse=True turns the edges
    around, so a host is important when it sends to important hosts. The ranks add up to 1.
    """
    edges = graph.edges.select("src", "dst", (F.lit(1) if weight is None else F.col(weight)).alias("w"))
    if reverse:
        edges = edges.select(F.col("dst").alias("src"), F.col("src").alias("dst"), "w")
    vertices = graph.vertices.select("id")
    n = vertices.count()
    out_weight = edges.groupBy("src").agg(F.sum("w").alias("out_w"))
    links = edges.join(out_weight, "src").select("src", "dst", (F.col("w") / F.col("out_w")).alias("share")).cache()
    senders = out_weight.select(F.col("src").alias("id"))
    ranks = vertices.withColumn("pagerank", F.lit(1.0 / n))
    for _ in range(iterations):
        # Hosts that send nothing give their rank to all hosts, as in the usual PageRank.
        dangling = ranks.join(senders, "id", "left_anti").agg(F.sum("pagerank")).first()[0] or 0.0
        received = (links.join(ranks.withColumnRenamed("id", "src"), "src")
                    .groupBy(F.col("dst").alias("id"))
                    .agg(F.sum(F.col("pagerank") * F.col("share")).alias("received")))
        ranks = (vertices.join(received, "id", "left").fillna(0.0, subset=["received"])
                 .select("id", (F.lit(reset / n) + (1 - reset) * (F.col("received") + F.lit(dangling / n)))
                         .alias("pagerank"))
                 .localCheckpoint())                               # keeps the plan short at each iteration
    links.unpersist()
    return ranks


def period_graph(flows, hosts, start, end):
    """Graph of one time period, with the same rules as the final graph (same hosts, at least 2 flows)."""
    period = flows.filter((F.col("event_time") >= F.lit(start).cast("timestamp"))
                          & (F.col("event_time") < F.lit(end).cast("timestamp")))
    edges = (build_edges(period).filter(F.col("flows") >= MIN_EDGE_FLOWS)
             .join(hosts.withColumnRenamed("id", "src"), "src", "left_semi")
             .join(hosts.withColumnRenamed("id", "dst"), "dst", "left_semi"))
    linked = edges.select(F.col("src").alias("id")).union(edges.select(F.col("dst").alias("id"))).distinct()
    vertices = build_vertices(period).join(linked, "id", "left_semi")
    return make_graph(vertices.cache(), edges.cache())


def period_summary(graph):
    """Size and shape of a period graph."""
    hosts, edges = graph.vertices.count(), graph.edges.count()
    sums = graph.edges.agg(F.sum("flows"), F.sum("attack_flows")).first()
    degrees = degree_table(graph).agg(F.avg("inDegree"), F.max("inDegree")).first()
    return {"hosts": hosts, "edges": edges, "flows": sums[0], "attack_flows": sums[1],
            "density": round(edges / (hosts * (hosts - 1)), 5),
            "mean_in_degree": round(degrees[0], 2), "max_in_degree": degrees[1],
            "reciprocal_edges_%": round(200 * reciprocal_pairs(graph).count() / edges, 1)}


def edge_overlap(first, second):
    """How many hosts and edges two period graphs share (Jaccard: shared / all)."""
    rows = {}
    for name, a, b in [("hosts", first.vertices.select("id"), second.vertices.select("id")),
                       ("edges", first.edges.select("src", "dst"), second.edges.select("src", "dst"))]:
        shared, total = a.intersect(b).count(), a.union(b).distinct().count()
        rows[f"shared_{name}"] = shared
        rows[f"{name}_jaccard"] = round(shared / total, 3)
    new = second.edges.join(first.edges.select("src", "dst"), ["src", "dst"], "left_anti")
    sums = new.agg(F.count("*"), F.sum("flows"), F.sum("attack_flows")).first()
    rows.update({"new_edges": sums[0], "flows_on_new_edges": sums[1], "attack_flows_on_new_edges": sums[2] or 0})
    return rows


def folder_size_mb(path):
    return sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file()) / 1024 ** 2


def size_report(graph, folder):
    """Vertices, edges, density and degree distribution of a graph."""
    vertices, edges = graph.vertices.count(), graph.edges.count()
    density = edges / (vertices * (vertices - 1))              # directed graph without self-loops
    degrees = (graph.vertices.select("id")
               .join(graph.inDegrees, "id", "left").join(graph.outDegrees, "id", "left")
               .fillna(0, subset=["inDegree", "outDegree"])
               .withColumn("degree", F.col("inDegree") + F.col("outDegree")))
    rows = []
    for column in ["inDegree", "outDegree", "degree"]:
        q = degrees.approxQuantile(column, [0.5, 0.9, 0.99], 0.0)
        stats = degrees.agg(F.avg(column).alias("mean"), F.max(column).alias("max"),
                            F.sum((F.col(column) == 0).cast("int")).alias("zero")).first()
        rows.append((column, round(stats["mean"], 2), int(q[0]), int(q[1]), int(q[2]), int(stats["max"]),
                     int(stats["zero"])))
    distribution = (degrees.groupBy("degree").count().orderBy("degree"))
    summary = {"vertices": vertices, "edges": edges, "density": density,
               "edges_mb": round(folder_size_mb(folder / "edges"), 1),
               "vertices_mb": round(folder_size_mb(folder / "vertices"), 1)}
    return summary, rows, distribution, degrees


def run_build(spark, use_subset):
    """Clean the flows, build the vertices and edges, clean the structure and save everything."""
    folder = output_folder(use_subset)
    folder.mkdir(parents=True, exist_ok=True)
    audit = Audit()

    flows = clean_flows(spark, use_subset, audit)
    flows.write.mode("overwrite").parquet(str(folder / "flows"))
    flows = spark.read.parquet(str(folder / "flows"))

    vertices = build_vertices(flows)
    vertices.write.mode("overwrite").parquet(str(folder / "vertices"))
    vertices = spark.read.parquet(str(folder / "vertices"))
    hosts = vertices.count()
    assert hosts == vertices.select("id").distinct().count(), "A host id is repeated."
    audit.step("vertices", "One vertex per host", hosts, hosts, "Every IP seen as a source or a destination")

    flow_count = flows.count()
    edges = build_edges(flows)
    edges.write.mode("overwrite").parquet(str(folder / "edges"))
    edges = spark.read.parquet(str(folder / "edges"))
    pairs = edges.count()
    assert edges.agg(F.sum("flows")).first()[0] == flow_count, "Flows were lost when building the edges."
    audit.step("edges", "One edge per host pair", flow_count, pairs,
               "All flows from the same source to the same destination become one weighted edge", flow_count)

    spark.sparkContext.setCheckpointDir("/tmp/graph-checkpoints")   # needed by connected components
    vertices, edges = structural_cleaning(vertices, edges, flow_count, audit)
    vertices.write.mode("overwrite").parquet(str(folder / "clean_vertices"))
    edges.write.mode("overwrite").parquet(str(folder / "clean_edges"))

    vertices, edges = drop_weak_edges(spark.read.parquet(str(folder / "clean_vertices")),
                                      spark.read.parquet(str(folder / "clean_edges")), audit)
    vertices.write.mode("overwrite").parquet(str(folder / "strong_vertices"))
    edges.write.mode("overwrite").parquet(str(folder / "strong_edges"))

    # Data quality rules: find with motifs, repair the labels, then build the attack counts again.
    strong = load_graph(spark, folder, "strong")
    repaired = repair_labels(flows, strong, audit)
    repaired.write.mode("overwrite").parquet(str(folder / "repaired_flows"))
    repaired = spark.read.parquet(str(folder / "repaired_flows"))
    vertices = build_vertices(repaired).join(strong.vertices.select("id"), "id", "left_semi")
    edges = build_edges(repaired).join(strong.edges.select("src", "dst"), ["src", "dst"], "left_semi")
    vertices.write.mode("overwrite").parquet(str(folder / "final_vertices"))
    edges.write.mode("overwrite").parquet(str(folder / "final_edges"))
    final = load_graph(spark, folder)
    assert final.vertices.count() == strong.vertices.count() and final.edges.count() == strong.edges.count()
    before, after = rule1_violations(strong).count(), rule1_violations(final).count()
    audit.step("edges", "Rule 1 check with motifs", before, after, "Edges that break the rule, before and after")
    before = reply_flows(flows, rule2_violations(strong).select("src", "dst")).count()
    after = reply_flows(repaired, rule2_violations(final).select("src", "dst")).count()
    audit.step("flows", "Rule 2 check with motifs", before, after, "Flows that break the rule, before and after")
    audit.save(folder / "cleaning_report.csv")
    return folder


def load_graph(spark, folder, stage="final"):
    """Read a saved graph: "raw" (before cleaning), "clean" (structure cleaned), "strong" (no weak edges)
    or "final" (labels repaired by the data quality rules)."""
    prefix = {"raw": "", "clean": "clean_", "strong": "strong_", "final": "final_"}[stage]
    return make_graph(spark.read.parquet(str(folder / f"{prefix}vertices")),
                      spark.read.parquet(str(folder / f"{prefix}edges")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subset", action="store_true", help="use the Part 1 subset tables")
    args = parser.parse_args()

    spark = start_spark()
    folder = run_build(spark, args.subset)
    graph = load_graph(spark, folder)
    print(f"GraphFrame: {graph.vertices.count():,} vertices, {graph.edges.count():,} edges")
    graph.vertices.groupBy("host_type").count().show()
    print("Saved:", folder)
    spark.stop()


if __name__ == "__main__":
    main()
