import os

import pytest


@pytest.fixture(scope="session")
def spark():
    """A small local Spark session. Skipped without PySpark, unless REQUIRE_SPARK is set."""
    if not os.environ.get("REQUIRE_SPARK"):
        pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession

    session = (
        SparkSession.builder.master("local[1]")
        .appName("label-truth-tests")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    yield session
    session.stop()
