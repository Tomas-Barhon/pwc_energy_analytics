from src.downloaders.ote_downloader import OteDownloader
import seaborn as sns


def main():
    downloader = OteDownloader()
    for_date = "2025-06-01"
    day_ahead_df = downloader.download_day_ahead(for_date)
    print(day_ahead_df.head())
    print(day_ahead_df.columns)

    sensor = sns.lineplot(data=day_ahead_df, x="delivery_start", y="price")
    sensor.set_title(f"Ote Day-Ahead Prices for {for_date}")
    sensor.set_xlabel("Interval Start")
    sensor.set_ylabel("Price (EUR/MWh)")
    sns.despine()
    sensor.get_figure().savefig("day_ahead_prices.png", dpi=300)


if __name__ == "__main__":
    main()
