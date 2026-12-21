"""Replay the CIC-DDoS2019 flows as JSON events on Kafka."""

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
from datetime import datetime, time as clock_time, timedelta
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = Path(os.getenv("STREAM_DATA_DIR", PROJECT_FOLDER / "data" / "streaming_subset"))
TEXT_FIELDS = {"flow_id", "source_ip", "destination_ip", "source_timestamp", "label"}
# Send only the columns used by the streaming notebook.
FIELDS = TEXT_FIELDS | {
    "source_port", "destination_port", "protocol", "flow_duration", "total_fwd_packets",
    "total_backward_packets", "flow_bytes_s", "flow_packets_s",
}
MAX_DUPLICATE_DELAY = 30.0  # Seconds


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
            if name in FIELDS:
                columns[header] = name
        if not FIELDS.issubset(columns.values()):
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

            # Keep the original flow time.
            event["event_time"] = source_time.isoformat(timespec="microseconds")
            yield source_time, event


def chronological_events(paths):
    """Merge the sorted CSV files by time."""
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


def replay_events(paths, *, once, late_prob, max_lateness, duplicate_prob,
                  malformed_prob, start, end, random_source):
    """Send events in time order and delay some of them for testing."""
    while True:
        found_row = False
        waiting = []  # (release_time, sequence, key, payload)
        sequence = 0
        clock = None
        events = chronological_events(paths)

        try:
            for event in events:
                event_time = datetime.fromisoformat(event["event_time"])
                if start and event_time.time() < start:
                    continue
                if end and event_time.time() >= end:
                    break
                found_row = True
                clock = event_time

                while waiting and waiting[0][0] <= clock:
                    release, _sequence, key, payload = heapq.heappop(waiting)
                    yield release, key, payload

                key = event["flow_id"]
                is_late = random_source.random() < late_prob
                delay = random_source.uniform(0, max_lateness) if is_late else 0.0
                event["injected_delay_s"] = round(delay, 3)
                payload = json.dumps(event, allow_nan=False)

                if is_late:
                    sequence += 1
                    heapq.heappush(
                        waiting, (clock + timedelta(seconds=delay), sequence, key, payload))
                else:
                    yield clock, key, payload
                    if random_source.random() < duplicate_prob:
                        sequence += 1
                        repeat = clock + timedelta(seconds=random_source.uniform(0, MAX_DUPLICATE_DELAY))
                        heapq.heappush(waiting, (repeat, sequence, key, payload))

                # Bad messages are extra copies.
                if random_source.random() < malformed_prob:
                    yield clock, key, malformed_payload(event, payload, random_source)

            while waiting:
                release, _sequence, key, payload = heapq.heappop(waiting)
                yield release, key, payload
        finally:
            events.close()

        if not found_row:
            raise ValueError("No data rows found for the selected files and time range")
        if once:
            return


def malformed_payload(event, payload, random_source):
    """Create one of four bad messages."""
    kind = random_source.randrange(4)
    if kind == 0:
        return payload[:len(payload) // 2]  # Truncated JSON.
    bad = dict(event)
    if kind == 1:
        bad["flow_id"] = None
    elif kind == 2:
        bad["destination_port"] = 70000
    else:
        bad["event_time"] = "2035" + event["event_time"][4:]
    return json.dumps(bad, allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--bootstrap", default=os.getenv("KAFKA_BOOTSTRAP", "kafka:9092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC", "network-events"))
    parser.add_argument("--speed", type=float, default=60.0,
                        help="event-time seconds replayed per real second (60 = one hour per minute)")
    parser.add_argument("--rate", type=float, default=None,
                        help="send a fixed number of messages per second instead of using --speed")
    parser.add_argument("--start", type=clock_time.fromisoformat, help="first source time, e.g. 10:35")
    parser.add_argument("--end", type=clock_time.fromisoformat, help="stop before this source time")
    parser.add_argument("--late-prob", type=float, default=0.0, help="probability of a late event")
    parser.add_argument("--max-lateness", type=float, default=60.0, help="maximum delay in event-time seconds")
    parser.add_argument("--duplicate-prob", type=float, default=0.0, help="probability of sending an event twice")
    parser.add_argument("--malformed-prob", type=float, default=0.0, help="probability of an extra bad message")
    parser.add_argument("--seed", type=int, default=42, help="seed for reproducible late events")
    parser.add_argument("--once", action="store_true", help="stop after one pass over the CSVs")
    parser.add_argument("--limit", type=int, default=0, help="stop after N messages (0 = unlimited)")
    parser.add_argument("--dry-run", action="store_true", help="print newline-delimited JSON")
    args = parser.parse_args()
    for name in ("speed", "rate"):
        value = getattr(args, name)
        if value is not None and (not math.isfinite(value) or value <= 0):
            parser.error(f"--{name} must be a positive finite number")
    for name in ("late_prob", "duplicate_prob", "malformed_prob"):
        if not 0 <= getattr(args, name) <= 1:
            parser.error(f"--{name.replace('_', '-')} must be between 0 and 1")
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
            raise SystemExit("Install confluent-kafka from requirements-velocity.txt first.") from None
        producer = Producer({
            "bootstrap.servers": args.bootstrap,
            "client.id": "stream-producer",
            "message.timeout.ms": 1800000,  # Wait if Kafka is slow.
            "socket.timeout.ms": 30000,
            "enable.idempotence": True,
            "compression.type": "lz4",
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
        duplicate_prob=args.duplicate_prob,
        malformed_prob=args.malformed_prob,
        start=args.start,
        end=args.end,
        random_source=random.Random(args.seed),
    )
    try:
        with closing(events):
            started = time.monotonic()
            first_clock = previous_clock = None
            for replay_clock, key, value in events:
                if previous_clock is None or replay_clock < previous_clock:
                    # Start the clock for each replay.
                    first_clock, started = replay_clock, time.monotonic()
                    sent_before_pass = count
                previous_clock = replay_clock
                if args.rate:
                    due = (count - sent_before_pass) / args.rate
                else:
                    due = (replay_clock - first_clock).total_seconds() / args.speed
                wait = started + due - time.monotonic()
                if wait > 0:
                    time.sleep(wait)

                if producer is None:
                    print(value, flush=True)
                else:
                    while not failed:
                        try:
                            producer.produce(
                                args.topic, key=key, value=value, on_delivery=delivery_report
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
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, OverflowError, csv.Error) as error:
        raise SystemExit(f"Replay failed: {error}") from None
    finally:
        pending = producer.flush(1800) if producer is not None else 0

    if producer is None:
        print(f"Previewed {count} events.", file=sys.stderr)
    else:
        print(f"Kafka confirmed {count - failed - pending} of {count} events.", file=sys.stderr)
        if failed or pending:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
