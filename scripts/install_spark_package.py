"""Resolve a Spark package at image build time and configure its local JARs."""

import os
import sys
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession


def install_spark_package(coordinate):
    conf_dir = Path(os.environ["SPARK_CONF_DIR"])
    jars_dir = conf_dir / "jars"
    jars_dir.mkdir(exist_ok=True)

    with TemporaryDirectory() as ivy_dir:
        spark = (SparkSession.builder.master("local[1]")
                 .appName("ResolveSparkPackage")
                 .config("spark.driver.memory", "1g")
                 .config("spark.jars.ivy", ivy_dir)
                 .config("spark.jars.packages", coordinate)
                 .getOrCreate())
        spark.stop()

        jars = sorted((Path(ivy_dir) / "jars").glob("*.jar"))
        if not jars:
            raise RuntimeError(f"No JARs resolved for {coordinate}")

        for jar in jars:
            copyfile(jar, jars_dir / jar.name)

    jar_paths = ",".join(str(jars_dir / jar.name) for jar in jars)
    with (conf_dir / "spark-defaults.conf").open("a", encoding="utf-8") as conf:
        conf.write(f"\nspark.jars {jar_paths}\n")


if __name__ == "__main__":
    install_spark_package(sys.argv[1])
