"""Replay the streaming subset as JSON events on Kafka."""

import argparse
import csv
import heapq
import json
import math
import os
import random
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = Path(os.getenv("STREAM_DATA_DIR", PROJECT_FOLDER / "data" / "streaming_subset"))
TEXT_FIELDS = {
    "flow_id", "source_ip", "destination_ip", "source_timestamp", "simillarhttp", "label"
}
MAX_LATE_BUFFER = 1000


def numeric_value(value):
   
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        number = float(value)
        return number if math.isfinite(number) else None


def parse_timestamp(value, path, line_number):
    try:
        return datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{path.name}:{line_number}: invalid timestamp") from error


def read_flows(path):
    """Read one CSV in source event-time order."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames:
            return

        columns = {}
        for header in reader.fieldnames:
            name = header.strip().lower()
            if name.startswith("unnamed:"):  # Exported CSV row index.
                continue
            name = name.replace(" ", "_").replace(".", "_").replace("/", "_")
            if name == "timestamp":
                name = "source_timestamp"
            columns[header] = name
        if not TEXT_FIELDS.issubset(columns.values()):
            raise ValueError(f"{path.name}: missing expected flow columns")

        previous_time = None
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
            source_time = parse_timestamp(event["source_timestamp"], path, reader.line_num)
            if previous_time is not None and source_time < previous_time:
                raise ValueError(f"{path.name}:{reader.line_num}: timestamps are not ordered")
            previous_time = source_time

            # Keep the original source time for Spark event-time processing.
            event["event_time"] = source_time.isoformat(timespec="microseconds")
            yield source_time, event


def chronological_events(paths):
    """Merge the already sorted CSV files without loading them into memory."""
    readers = [read_flows(path) for path in paths]
    queue = []

    try:
        for index, reader in enumerate(readers):
            try:
                event_time, event = next(reader)
            except StopIteration:
                continue
            heapq.heappush(queue, (event_time, index, event))

        while queue:
            _event_time, index, event = heapq.heappop(queue)
            yield event
            try:
                next_time, next_event = next(readers[index])
            except StopIteration:
                continue
            heapq.heappush(queue, (next_time, index, next_event))
    finally:
        for reader in readers:
            reader.close()


def replay_events(paths, *, once, late_prob, max_lateness, random_source):
    """Replay source-time-ordered events and delay some deliveries on purpose."""
    while True:
        found_row = False
        delayed = []
        sequence = 0
        events = chronological_events(paths)

        try:
            for event in events:
                found_row = True
                now = time.monotonic()
                is_late = random_source.random() < late_prob

                if is_late:
                    delay = random_source.uniform(0, max_lateness)
                    event["injected_delay_s"] = round(delay, 3)
                    heapq.heappush(delayed, (now + delay, sequence, event))
                    sequence += 1

                    # Do not let a run with many delayed events grow without limit.
                    if len(delayed) < MAX_LATE_BUFFER:
                        continue

                    release_time, _sequence, delayed_event = delayed[0]
                    wait = release_time - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    heapq.heappop(delayed)
                    yield delayed_event
                    continue
                else:
                    event["injected_delay_s"] = 0.0
                    yield event

                while delayed and delayed[0][0] <= time.monotonic():
                    _release_time, _sequence, delayed_event = heapq.heappop(delayed)
                    yield delayed_event

            while delayed:
                release_time, _sequence, delayed_event = delayed[0]
                wait = release_time - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                heapq.heappop(delayed)
                yield delayed_event
        finally:
            events.close()

        if not found_row:
            raise ValueError("The streaming subset contains no data rows")
        if once:
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--bootstrap", default=os.getenv("KAFKA_BOOTSTRAP", "kafka:9092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC", "network-events"))
    parser.add_argument("--rate", type=float, default=2500.0, help="messages per second")
    parser.add_argument("--late-prob", type=float, default=0.0, help="probability of a late event")
    parser.add_argument("--max-lateness", type=float, default=60.0, help="maximum delay in seconds")
    parser.add_argument("--seed", type=int, default=42, help="seed for reproducible late events")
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
        paths,
        once=args.once,
        late_prob=args.late_prob,
        max_lateness=args.max_lateness,
        random_source=random.Random(args.seed),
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
