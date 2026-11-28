import csv
import os
import random

DATASET_PATH = os.path.join(os.path.dirname(__file__), "device_fingerprint_dataset.csv")

VENDORS = {
    "NVMe Solid-State Storage": ["Samsung", "Western Digital", "Crucial", "Intel", "Seagate"],
    "SATA Solid-State Drive": ["Crucial", "Kingston", "Samsung", "SanDisk", "ADATA"],
    "Mechanical Hard Disk Drive": ["Seagate", "Western Digital", "Toshiba", "HGST"],
    "USB Removable Flash Storage": ["SanDisk", "Kingston", "Transcend", "Lexar", "PNY"],
    "Legacy / Unknown Storage Device": ["Unknown", "Generic", "LegacyDevice"],
}

FILESYSTEMS = {
    "NVMe Solid-State Storage": ["ext4", "ntfs", "apfs", "xfs", "btrfs"],
    "SATA Solid-State Drive": ["ext4", "ntfs", "exfat", "ext3"],
    "Mechanical Hard Disk Drive": ["ntfs", "ext4", "exfat"],
    "USB Removable Flash Storage": ["vfat", "exfat", "fat32"],
    "Legacy / Unknown Storage Device": ["unknown", "raw", "swap"],
}


def generate_samples(count_per_category: int = 300) -> list[dict]:
    """Generates synthetic labeled dataset for training the device fingerprinting model."""
    random.seed(42)
    dataset = []

    categories = [
        "NVMe Solid-State Storage",
        "SATA Solid-State Drive",
        "Mechanical Hard Disk Drive",
        "USB Removable Flash Storage",
        "Legacy / Unknown Storage Device",
    ]

    for category in categories:
        for i in range(count_per_category):
            if category == "NVMe Solid-State Storage":
                capacity_gb = random.choice([250.0, 500.0, 1000.0, 2000.0, 4000.0]) + round(random.uniform(-5, 5), 1)
                interface = "NVMe"
                device_type = "NVMe SSD"
                rota = 0
                read_only = 0
                health_status = random.choice(["PASSED (Health: 99%)", "PASSED (Health: 95%)", "GOOD"])
            elif category == "SATA Solid-State Drive":
                capacity_gb = random.choice([120.0, 240.0, 500.0, 1000.0, 2000.0]) + round(random.uniform(-3, 3), 1)
                interface = "SATA"
                device_type = "SATA SSD"
                rota = 0
                read_only = 0
                health_status = random.choice(["PASSED", "GOOD (Health: 92%)", "PASSED (Health: 98%)"])
            elif category == "Mechanical Hard Disk Drive":
                capacity_gb = random.choice([500.0, 1000.0, 2000.0, 4000.0, 8000.0, 12000.0]) + round(random.uniform(-10, 10), 1)
                interface = random.choice(["SATA", "SCSI"])
                device_type = "HDD"
                rota = 1
                read_only = 0
                health_status = random.choice(["PASSED", "GOOD", "WARNING (Reallocated Sectors)"])
            elif category == "USB Removable Flash Storage":
                capacity_gb = random.choice([8.0, 16.0, 32.0, 64.0, 128.0, 256.0])
                interface = "USB"
                device_type = "USB flash drive"
                rota = 0
                read_only = random.choice([0, 0, 0, 1])
                health_status = "Unknown"
            else:  # Legacy / Unknown
                capacity_gb = random.choice([0.0, 10.0, 40.0, 80.0])
                interface = "unknown"
                device_type = "unknown"
                rota = random.choice([0, 1])
                read_only = 0
                health_status = "Unknown"

            vendor = random.choice(VENDORS[category])
            filesystem = random.choice(FILESYSTEMS[category])

            dataset.append({
                "sample_id": f"SIM-{category[:3].upper()}-{i+1:04d}",
                "capacity_gb": max(0.0, float(capacity_gb)),
                "interface": interface,
                "device_type": device_type,
                "filesystem": filesystem,
                "read_only": read_only,
                "manufacturer_vendor": vendor,
                "rota": rota,
                "health_status": health_status,
                "target_category": category,
                "is_simulated": True,
            })

    random.shuffle(dataset)
    return dataset


def save_dataset_csv():
    """Generates and writes dataset CSV to file."""
    os.makedirs(os.path.dirname(DATASET_PATH), exist_ok=True)
    samples = generate_samples()

    headers = [
        "sample_id",
        "capacity_gb",
        "interface",
        "device_type",
        "filesystem",
        "read_only",
        "manufacturer_vendor",
        "rota",
        "health_status",
        "target_category",
        "is_simulated",
    ]

    with open(DATASET_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(samples)

    print(f"Dataset generated successfully at '{DATASET_PATH}' with {len(samples)} samples.")


if __name__ == "__main__":
    save_dataset_csv()
