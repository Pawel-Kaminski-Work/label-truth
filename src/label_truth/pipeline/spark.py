"""A Spark session that behaves the same on a laptop, a CI runner and Databricks."""

import os

from pyspark.sql import SparkSession


def get_spark(app_name: str = "label-truth") -> SparkSession:
    """Reuse the active session (Databricks, tests) or start a local one."""
    active = SparkSession.getActiveSession()
    if active is not None:
        return active
    return (
        SparkSession.builder.appName(app_name)
        .master(os.environ.get("LABEL_TRUTH_SPARK_MASTER", "local[*]"))
        .config("spark.driver.memory", os.environ.get("LABEL_TRUTH_DRIVER_MEMORY", "4g"))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
