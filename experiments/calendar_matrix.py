"""Create a city-by-date 2026 weekend and state-public-holiday matrix."""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
START = pd.Timestamp("2026-08-03")
END = pd.Timestamp("2026-12-21")  # exclusive, includes all forecast dates through Dec 20
HOLIDAYS = {
    "Bengaluru": {
        "2026-08-15": "Independence Day", "2026-08-26": "Eid-Milad",
        "2026-08-28": "Narayana Guru Jayanti / Raksha Bandhan", "2026-09-14": "Vinayaka Vrata",
        "2026-10-02": "Gandhi Jayanti", "2026-10-20": "Mahanavami / Ayudhapooja",
        "2026-10-21": "Vijayadasami", "2026-11-08": "Deepavali",
        "2026-11-10": "Balipadyami / Deepavali", "2026-11-27": "Kanakadasa Jayanti",
    },
    "Gurugram": {
        "2026-08-15": "Independence Day", "2026-08-28": "Raksha Bandhan",
        "2026-09-04": "Janmashtami", "2026-09-23": "Haryana War Heroes Martyrdom Day",
        "2026-10-02": "Gandhi Jayanti", "2026-10-20": "Dussehra",
        "2026-10-26": "Maharishi Valmiki Jayanti", "2026-11-08": "Diwali",
        "2026-11-24": "Guru Nanak Jayanti", "2026-12-25": "Christmas",
    },
    "Hyderabad": {
        "2026-08-10": "Bonalu", "2026-08-15": "Independence Day",
        "2026-08-21": "Varalakshmi Vratham", "2026-08-26": "Eid Milad-un-Nabi",
        "2026-08-28": "Rakhi Purnima", "2026-09-04": "Sri Krishnashtami",
        "2026-09-14": "Vinayaka Chavithi", "2026-09-23": "Yazdahum Shareef",
        "2026-10-02": "Gandhi Jayanti", "2026-10-18": "Saddula Bathukamma",
        "2026-10-19": "Mahanavami", "2026-10-20": "Vijaya Dasami",
        "2026-10-21": "Following day of Vijaya Dasami", "2026-10-26": "Juvanpuri Birthday",
        "2026-11-08": "Deepavali", "2026-11-24": "Karthika Pournami",
    },
    "Mumbai": {
        "2026-08-15": "Independence Day", "2026-08-26": "Id-E-Milad",
        "2026-09-14": "Ganesh Chaturthi", "2026-10-02": "Gandhi Jayanti",
        "2026-10-20": "Dasara", "2026-11-08": "Diwali Amavasya / Laxmi Pujan",
        "2026-11-09": "Mumbai local Diwali holiday", "2026-11-10": "Diwali / Bali Pratipada",
        "2026-11-24": "Guru Nanak Jayanti",
    },
}


def build() -> pd.DataFrame:
    dates = pd.date_range(START, END - pd.Timedelta(days=1), freq="D")
    rows = []
    for city, holidays in HOLIDAYS.items():
        for date in dates:
            day = date.strftime("%Y-%m-%d")
            rows.append({
                "date": day,
                "city": city,
                "weekday": date.day_name(),
                "is_weekend": int(date.weekday() >= 5),
                "is_public_holiday": int(day in holidays),
                "holiday_name": holidays.get(day, ""),
            })
    return pd.DataFrame(rows)


if __name__ == "__main__":
    path = ROOT / "experiments" / "calendar_matrix.csv"
    build().to_csv(path, index=False)
    print(f"Wrote {path}")
