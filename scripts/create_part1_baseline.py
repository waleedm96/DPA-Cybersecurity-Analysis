"""Save the normal packet rates from Part 1 for the Part 2 stream."""

import argparse
from pathlib import Path

from pyspark.sql import SparkSession, functions as F

PROJECT_FOLDER = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subset", action="store_true", help="use the Part 1 subset tables")
    args = parser.parse_args()

    parquet = PROJECT_FOLDER / "data" / "parquet"
    source = (parquet / "subset" if args.subset else parquet) / "enriched" / "traffic"
    if not source.is_dir():
        parser.error(f"{source} is missing. Run the Part 1 notebook first.")

    spark = (SparkSession.builder.appName("DPA-Part1-Baseline")
             .config("spark.driver.memory", "2g").getOrCreate())
    baseline = (spark.read.parquet(str(source))
        .filter((F.col("label") == "Benign") & F.col("transport_protocol").isNotNull())
        .groupBy("transport_protocol")
        .agg(
            F.count("*").alias("normal_flows"),
            F.percentile_approx("flow_pkts_s", 0.50, 10000).alias("normal_median_packet_rate"),
            F.percentile_approx("flow_pkts_s", 0.95, 10000).alias("normal_p95_packet_rate"),
        ))
    output = PROJECT_FOLDER / "data" / "part1_traffic_baseline"
    baseline.coalesce(1).write.mode("overwrite").parquet(str(output))
    spark.read.parquet(str(output)).show(truncate=False)
    print("Saved:", output)
    spark.stop()


if __name__ == "__main__":
    main()
