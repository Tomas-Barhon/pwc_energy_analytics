from typing import Optional


class BaseDownloader:
    def __init__(self, url: str, output_path: Optional[str] = "./data"):
        self.url = url
        self.output_path = output_path
