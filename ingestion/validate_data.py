
from pathlib import Path
import zipfile
import pandas as pd

RAW_DIR = Path("data/raw")

for zip_path in sorted(RAW_DIR.glob("*.zip")):
    print("\n" + "=" * 60)
    print("FILE:", zip_path.name)
    print(f"Compressed size: {zip_path.stat().st_size / (1024**2):.2f} MB")

    with zipfile.ZipFile(zip_path) as archive:
        csv_files = [
            name for name in archive.namelist()
            if name.lower().endswith(".csv")
        ]

        for csv_file in csv_files:
            print("CSV:", csv_file)

            with archive.open(csv_file) as file:
                sample = pd.read_csv(file, nrows=5)

            print("Columns:", list(sample.columns))
            print(sample.head())
