from pathlib import Path
import gdown
from gdown.exceptions import DownloadError

FOLDER_URL = "https://drive.google.com/drive/folders/1w95EiHmKsnRvOl1hpMEEDzsSd0y3PubX"
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "data" / "Dataset Network Traffic 2019 Streaming"


if __name__ == "__main__":
    try:
        gdown.download_folder(
            url=FOLDER_URL,
            output=str(OUTPUT_DIR),
            use_cookies=False,
            resume=True,
            timeout=60,
            retries=3,
        )
    except (DownloadError, OSError) as error:
        raise SystemExit(f"Download failed: {error}") from None

    print(f"Files are in {OUTPUT_DIR}")
