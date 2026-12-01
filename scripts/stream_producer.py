"""Replay the streaming subset as JSON events on Kafka."""

import argparse
import csv
import json
import math
import os
import random
import sys
import time
from contextlib import ExitStack, closing
from datetime import datetime, timedelta, timezone
from itertools import zip_longest
from pathlib import Path

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "streaming_subset"
TEXT_FIELDS = {
    "flow_id", "source_ip", "destination_ip", "capture_timestamp", "simillarhttp", "label"
}


def numeric_value(value):
   
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        number = float(value)
        return number if math.isfinite(number) else None


def read_flows(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames:
            return

        columns = {}
        for header in reader.fieldnames:
            name = header.strip().lower()
            if name.startswith("unnamed:"):  # Exported CSV row index.
                continue
            name = name.replace(" ", "_").replace(".", "_")
            if name == "timestamp":
                name = "capture_timestamp"
            columns[header] = name
        if not TEXT_FIELDS.issubset(columns.values()):
            raise ValueError(f"{path.name}: missing expected flow columns")

        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path.name}:{reader.line_num}: unexpected column count")

            event = {"source_file": path.name}
            for header, name in columns.items():
                value = row[header].strip()
                try:
                    event[name] = (value or None) if name in TEXT_FIELDS else numeric_value(value)
                except ValueError as error:
                    raise ValueError(
                        f"{path.name}:{reader.line_num}: invalid number in {header.strip()}"
                    ) from error
            yield event


def replay_events(paths, *, once, late_prob, max_lateness):
    """Take one row from each CSV per round while keeping its internal order."""
    while True:
        found_row = False
        with ExitStack() as stack:
            readers = [stack.enter_context(closing(read_flows(path))) for path in paths]
            for batch in zip_longest(*readers):
                for event in batch:
                    if event is None:
                        continue
                    found_row = True
                    delay = random.uniform(0, max_lateness) if random.random() < late_prob else 0
                    timestamp = datetime.now(timezone.utc) - timedelta(seconds=delay)
                    event["event_time"] = timestamp.isoformat(timespec="milliseconds").replace(
                        "+00:00", "Z"
                    )
                    yield event
        if not found_row:
            raise ValueError("The streaming subset contains no data rows")
        if once:
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--bootstrap", default=os.getenv("KAFKA_BOOTSTRAP", "kafka:9092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC", "network-events"))
    parser.add_argument("--rate", type=float, default=5.0, help="messages per second")
    parser.add_argument("--late-prob", type=float, default=0.0, help="probability of a late event")
    parser.add_argument("--max-lateness", type=float, default=60.0, help="maximum delay in seconds")
    parser.add_argument("--once", action="store_true", help="stop after one pass over the CSVs")
    parser.add_argument("--limit", type=int, default=0, help="stop after N messages (0 = unlimited)")
    parser.add_argument("--dry-run", action="store_true", help="print newline-delimited JSON")
    args = parser.parse_args()
    if not math.isfinite(args.rate) or args.rate <= 0:
        parser.error("--rate must be a positive finite number")
    if not 0 <= args.late_prob <= 1:
        parser.error("--late-prob must be between 0 and 1")
    if not math.isfinite(args.max_lateness) or args.max_lateness < 0:
        parser.error("--max-lateness must be a nonnegative finite number")
    if args.limit < 0:
        parser.error("--limit must be nonnegative")

    paths = sorted(args.data_dir.glob("*.csv"))
    if not paths:
        parser.error(f"no CSV files found in {args.data_dir}")

    producer = None
    if not args.dry_run:
        try:
            from confluent_kafka import Producer
        except ModuleNotFoundError as error:
            if error.name != "confluent_kafka":
                raise
            raise SystemExit("Install confluent-kafka from requirements.txt first.") from None
        producer = Producer({
            "bootstrap.servers": args.bootstrap,
            "client.id": "stream-producer",
            "message.timeout.ms": 10000,
            "enable.idempotence": True,
        })
        print(f"Publishing to {args.topic} on {args.bootstrap}. Ctrl-C to stop.", file=sys.stderr)

    count = 0
    failed = 0

    def delivery_report(error, _message):
        nonlocal failed
        if error is not None:
            failed += 1
            if failed == 1:
                print(f"Kafka delivery failed: {error}", file=sys.stderr)

    events = replay_events(
        paths, once=args.once, late_prob=args.late_prob, max_lateness=args.max_lateness
    )
    try:
        with closing(events):
            for event in events:
                value = json.dumps(event, allow_nan=False)
                if producer is None:
                    print(value, flush=True)
                else:
                    while not failed:
                        try:
                            producer.produce(
                                args.topic, key=event["flow_id"], value=value, on_delivery=delivery_report
                            )
                        except BufferError:
                            producer.poll(1)
                        else:
                            break
                    if failed:
                        break
                    producer.poll(0)
                count += 1
                if failed or (args.limit and count >= args.limit):
                    break
                time.sleep(1 / args.rate)
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, OverflowError, csv.Error) as error:
        raise SystemExit(f"Replay failed: {error}") from None
    finally:
        pending = producer.flush(12) if producer is not None else 0

    if producer is None:
        print(f"Previewed {count} events.", file=sys.stderr)
    else:
        print(f"Kafka confirmed {count - failed - pending} of {count} events.", file=sys.stderr)
        if failed or pending:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
