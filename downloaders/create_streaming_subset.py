"""Create a small, repeatable replay sample from the selected CIC-DDoS2019 files."""

from collections import Counter
from pathlib import Path
import zlib


PROJECT_FOLDER = Path(__file__).resolve().parents[1]
SOURCE_FOLDER = PROJECT_FOLDER / "data" / "Dataset Network Traffic 2019 Streaming"
OUTPUT_FOLDER = PROJECT_FOLDER / "data" / "streaming_subset"

# Six percent gives a replay sample of roughly 300--400 MB from the selected files.
SAMPLE_PERCENT = 6
MAX_FILE_SIZE = 85 * 1024 * 1024  # Keep every CSV below GitHub's 100 MB limit.
FILES = [
    "DrDoS_NTP.csv",
    "DrDoS_DNS.csv",
    "DrDoS_LDAP.csv",
    "DrDoS_MSSQL.csv",
    "Syn.csv",
]
EXPECTED_LABELS = {
    "BENIGN",
    "DrDoS_NTP",
    "DrDoS_DNS",
    "DrDoS_LDAP",
    "DrDoS_MSSQL",
    "Syn",
}


def keep_row(flow_id: bytes) -> bool:
    """Use a stable hash so the same source always produces the same sample."""
    return zlib.crc32(flow_id) % 100 < SAMPLE_PERCENT


def open_part(source_name: str, part_number: int, header: bytes):
    name = Path(source_name).stem
    output_path = OUTPUT_FOLDER / f"streaming subset - {name} - part {part_number}.csv"
    output = output_path.open("wb")
    output.write(header)
    return output, output_path, len(header)


def create_subset(source_name: str):
    source_path = SOURCE_FOLDER / source_name
    if not source_path.is_file():
        raise FileNotFoundError(f"Missing source file: {source_path}")

    input_rows = 0
    output_rows = 0
    labels = Counter()
    part_number = 0
    output = None
    output_path = None
    output_size = 0

    with source_path.open("rb") as source:
        header = source.readline()
        for line in source:
            input_rows += 1
            fields = line.split(b",", 2)
            if len(fields) < 3 or not keep_row(fields[1]):
                continue

            if output is None or output_size + len(line) > MAX_FILE_SIZE:
                if output is not None:
                    output.close()
                part_number += 1
                output, output_path, output_size = open_part(source_name, part_number, header)
                print(f"Writing {output_path.name}")

            output.write(line)
            output_size += len(line)
            output_rows += 1
            label = line.rstrip(b"\r\n").rsplit(b",", 1)[-1].decode("utf-8", "replace").strip()
            labels[label] += 1

    if output is not None:
        output.close()

    print(f"{source_name}: {input_rows:,} input rows -> {output_rows:,} sampled rows")
    print(f"Labels kept: {dict(labels)}")
    return labels


def main():
    OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
    old_files = list(OUTPUT_FOLDER.glob("streaming subset - *.csv"))
    if old_files:
        raise FileExistsError("Remove old streaming subset CSVs before creating a new subset.")

    labels = Counter()
    for source_name in FILES:
        labels.update(create_subset(source_name))

    missing_labels = EXPECTED_LABELS - set(labels)
    if missing_labels:
        raise ValueError(f"Subset is missing labels: {sorted(missing_labels)}")


if __name__ == "__main__":
    main()
